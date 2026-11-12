from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from brain.api import create_app
from brain.business import load_all
from brain.decide import Decision, DecisionError
from brain.flow import HOLDING_ERROR, Inbound, UnknownBusiness, handle_inbound
from brain.guard import HOLDING_PRICE
from brain.store import Store

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 11, 10, 5, tzinfo=NY)  # Wednesday morning
BUSINESSES = load_all(Path("business"))


def decision(**kw):
    base = dict(intent="enquiry", lead_updates=[], missing=["country"], hot=False, chosen_slot=None,
                reply="Thanks! Which country are you in?", summary="H-1B transfer enquiry")
    base.update(kw)
    return Decision(**base)


class FakeDecider:
    def __init__(self, *decisions):
        self.decisions = list(decisions)
        self.calls = 0

    def decide(self, business, conv, catalog=None):
        self.calls += 1
        return self.decisions.pop(0)


class RaisingDecider:
    def decide(self, business, conv, catalog=None):
        raise DecisionError("gemini down")


def msg(text="Hi, H-1B transfer deadline in 3 weeks", mid="m1", business="harbor-point-law", busy=(), **kw):
    return Inbound(channel="whatsapp", message_id=mid, sender="+15550001", text=text,
                   received_at=NOW, business_id=business, busy=list(busy), **kw)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def test_inbound_duplicate_returns_ignore(store):
    d = FakeDecider(decision())
    handle_inbound(msg(), store, d, BUSINESSES, NOW)
    out = handle_inbound(msg(), store, d, BUSINESSES, NOW)
    assert out.action == "ignore" and d.calls == 1


def test_unknown_business_raises(store):
    with pytest.raises(UnknownBusiness):
        handle_inbound(msg(business="nope"), store, FakeDecider(decision()), BUSINESSES, NOW)


def test_llm_failure_gives_holding_reply(store):
    out = handle_inbound(msg(), store, RaisingDecider(), BUSINESSES, NOW)
    assert out.action == "holding_reply" and out.alert_owner
    assert out.reply_text == HOLDING_ERROR
    steps = store.get_run(out.run_id)
    assert steps[1]["name"] == "Reads intent" and steps[1]["ok"] is False


def test_question_gets_reply_and_lead_facts_saved(store):
    d = decision(lead_updates=[{"field": "deadline", "value": "3 weeks"}])
    out = handle_inbound(msg(name="Ana Reyes"), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.action == "reply" and out.reply_text == d.reply
    assert out.lead == {"name": "Ana Reyes", "phone": "+15550001", "deadline": "3 weeks"}


def test_all_fields_known_offers_three_slots(store):
    out = handle_inbound(msg(), store, FakeDecider(decision(missing=[], reply="Thank you.")), BUSINESSES, NOW)
    assert out.action == "offer_slots"
    for mark in ["1. ", "2. ", "3. ", "(New York time)", "Reply 1, 2 or 3"]:
        assert mark in out.reply_text
    assert len(store.get_conversation(out.conversation_id).offered_slots) == 3


def _offer_then_pick(store, busy_at_pick=()):
    handle_inbound(msg(), store, FakeDecider(decision(missing=[], reply="Thank you.")), BUSINESSES, NOW)
    pick = decision(intent="slot_choice", missing=[], chosen_slot=0, reply="Great.")
    return handle_inbound(msg(text="the first one", mid="m2", busy=busy_at_pick), store,
                          FakeDecider(pick), BUSINESSES, NOW + timedelta(minutes=2))


def test_chosen_slot_books(store):
    out = _offer_then_pick(store)
    assert out.action == "book"
    assert out.slot_to_book == datetime(2026, 11, 11, 12, 30, tzinfo=NY)
    assert "12:30 PM (New York time)" in out.reply_text


def test_chosen_slot_now_busy_offers_new_slots(store):
    taken = (datetime(2026, 11, 11, 12, 30, tzinfo=NY), datetime(2026, 11, 11, 13, 0, tzinfo=NY))
    out = _offer_then_pick(store, busy_at_pick=[taken])
    assert out.action == "offer_slots"
    assert out.reply_text.startswith("That time was just taken")
    assert "12:30 PM" not in out.reply_text


def test_spam_is_ignored_and_marked(store):
    out = handle_inbound(msg(text="CHEAP SEO!!!"), store, FakeDecider(decision(intent="spam")), BUSINESSES, NOW)
    assert out.action == "ignore"
    assert store.get_conversation(out.conversation_id).stage == "spam"


def test_unlisted_price_is_replaced(store):
    d = decision(reply="Sure, the whole case is $900.")
    out = handle_inbound(msg(), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.reply_text == HOLDING_PRICE


def test_property_rent_from_catalog_is_allowed(store):
    d = decision(reply="Oak Ave 2B is $1,850 a month.", missing=["move_in_date"])
    out = handle_inbound(msg(business="maple-street-pm",
                             catalog=[{"unit": "Oak Ave 2B", "rent": 1850}]), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.reply_text == "Oak Ave 2B is $1,850 a month."


def test_hot_lead_alerts_owner(store):
    out = handle_inbound(msg(), store, FakeDecider(decision(hot=True)), BUSINESSES, NOW)
    assert out.hot and out.alert_owner


def test_run_log_has_named_steps_in_order(store):
    out = handle_inbound(msg(), store, FakeDecider(decision(missing=[], reply="Thank you.")), BUSINESSES, NOW)
    names = [s["name"] for s in store.get_run(out.run_id)]
    assert names[:2] == ["Message received", "Reads intent"]
    assert "Offers times" in names


def test_api_inbound_roundtrip(tmp_path):
    app = create_app(Store(tmp_path / "t.db"), FakeDecider(decision()), BUSINESSES)
    client = TestClient(app)
    assert client.get("/health").json() == {"ok": True}
    body = msg().model_dump(mode="json")
    r = client.post("/inbound", json=body)
    assert r.status_code == 200 and r.json()["action"] == "reply"
    run = client.get(f"/runs/{r.json()['run_id']}").json()
    assert run[0]["name"] == "Message received"
    assert client.post("/inbound", json={**body, "business_id": "nope", "message_id": "x"}).status_code == 404


def test_api_booked_marks_conversation(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, FakeDecider(decision()), BUSINESSES))
    cid = client.post("/inbound", json=msg().model_dump(mode="json")).json()["conversation_id"]
    r = client.post("/booked", json={"conversation_id": cid, "slot": "2026-11-11T12:30:00-05:00",
                                     "event_id": "evt-1"})
    assert r.status_code == 200
    conv = store.get_conversation(cid)
    assert conv.stage == "booked" and conv.booked_slot == "2026-11-11T12:30:00-05:00"
