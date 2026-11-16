from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from brain.api import create_app
from brain.business import load_all
from brain.decide import Decision, DecisionError
from brain.flow import HOLDING_ERROR, OFFER_LEAD_IN, Inbound, UnknownBusiness, confirmation_text, handle_inbound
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


def _offer_then_pick(store, busy_at_pick=(), pick_after=timedelta(minutes=2)):
    handle_inbound(msg(), store, FakeDecider(decision(missing=[], reply="Thank you.")), BUSINESSES, NOW)
    pick = decision(intent="slot_choice", missing=[], chosen_slot=0, reply="Great.")
    return handle_inbound(msg(text="the first one", mid="m2", busy=busy_at_pick), store,
                          FakeDecider(pick), BUSINESSES, NOW + pick_after)


def test_offered_time_that_has_passed_is_not_booked(store):
    # Seen 15 Nov: a conversation from 13 Nov, reused within 7 days, booked its old Fri 13 Nov time.
    out = _offer_then_pick(store, pick_after=timedelta(days=3))
    assert out.action == "offer_slots"
    assert out.reply_text.startswith("That time is no longer available")
    assert "Wed 11 Nov" not in out.reply_text


def test_chosen_slot_books(store):
    out = _offer_then_pick(store)
    assert out.action == "book"
    assert out.slot_to_book == datetime(2026, 11, 11, 12, 30, tzinfo=NY)
    assert "12:30 PM (New York time)" in out.reply_text


def test_booking_reply_promises_nothing_that_is_not_sent(store):
    # Nothing else goes to the lead after booking (no invite, no email on WhatsApp), so the
    # confirmation must not say one is coming. Found in the live WhatsApp run, 15 Nov.
    out = _offer_then_pick(store)
    assert "confirmation shortly" not in out.reply_text
    assert "this message is your confirmation" in out.reply_text.lower()


def test_chosen_slot_now_busy_offers_new_slots(store):
    taken = (datetime(2026, 11, 11, 12, 30, tzinfo=NY), datetime(2026, 11, 11, 13, 0, tzinfo=NY))
    out = _offer_then_pick(store, busy_at_pick=[taken])
    assert out.action == "offer_slots"
    assert out.reply_text.startswith("That time was just taken")
    assert "12:30 PM" not in out.reply_text


HP_REDIRECT = ("Thanks for your message. This is Harbor Point Immigration Law, and we can only help with "
               "US immigration questions. What immigration help do you need?")


@pytest.mark.parametrize("intent", ["spam", "off_topic"])
def test_unrelated_message_gets_one_polite_redirect(store, intent):
    # His decision, 15 Nov: not ignored, not answered by the AI; a fixed line pointing back to the service.
    d = decision(intent=intent, reply="The weather in Boston is sunny today!")
    out = handle_inbound(msg(text="CHEAP SEO!!!"), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.action == "reply" and out.reply_text == HP_REDIRECT
    assert not out.alert_owner
    assert store.get_conversation(out.conversation_id).stage == "spam"


def test_second_unrelated_message_in_a_row_is_ignored(store):
    d = decision(intent="spam")
    handle_inbound(msg(text="CHEAP SEO!!!"), store, FakeDecider(d), BUSINESSES, NOW)
    out = handle_inbound(msg(text="BUY NOW", mid="m2"), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.action == "ignore" and out.reply_text is None


def test_real_question_after_a_redirect_is_handled_normally(store):
    handle_inbound(msg(text="hello?"), store, FakeDecider(decision(intent="off_topic")), BUSINESSES, NOW)
    d = decision(intent="enquiry", reply="Happy to help with your H-1B transfer. Which country are you from?")
    out = handle_inbound(msg(mid="m2"), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.reply_text == "Happy to help with your H-1B transfer. Which country are you from?"
    assert store.get_conversation(out.conversation_id).stage == "qualifying"


def test_unlisted_price_is_replaced(store):
    d = decision(reply="Sure, the whole case is $900.")
    out = handle_inbound(msg(), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.reply_text == HOLDING_PRICE


def test_property_rent_from_catalog_is_allowed(store):
    d = decision(reply="Oak Ave 2B is $1,850 a month.", missing=["move_in_date"])
    out = handle_inbound(msg(business="maple-street-pm",
                             catalog=[{"unit": "Oak Ave 2B", "rent": 1850}]), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.reply_text == "Oak Ave 2B is $1,850 a month."


def test_hot_lead_is_marked_but_does_not_email_the_owner_per_message(store):
    # His decision, 15 Nov: one email per lead (the booking, or the "did not book" follow-up),
    # not one per message. A hot lead is flagged in those emails instead.
    out = handle_inbound(msg(), store, FakeDecider(decision(hot=True)), BUSINESSES, NOW)
    assert out.hot and not out.alert_owner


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


# --- what n8n needs back (Task 8) ---

def test_first_message_is_new_and_later_is_not(store):
    first = handle_inbound(msg(), store, FakeDecider(decision()), BUSINESSES, NOW)
    second = handle_inbound(msg(text="I'm in Mexico", mid="m2"), store, FakeDecider(decision()), BUSINESSES, NOW)
    assert first.is_new and not second.is_new
    assert first.business_id == "harbor-point-law"


def test_book_gives_slot_end_from_business_slot_length(store):
    out = _offer_then_pick(store)
    assert out.slot_end == out.slot_to_book + timedelta(minutes=30)


def test_api_add_step_appends_to_run(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "t.db"), FakeDecider(decision()), BUSINESSES))
    run_id = client.post("/inbound", json=msg().model_dump(mode="json")).json()["run_id"]
    r = client.post(f"/runs/{run_id}/steps", json={"name": "Logs the enquiry in Buildium",
                                                   "detail": "task 5001", "ms": 120, "ok": True})
    assert r.status_code == 200
    assert client.get(f"/runs/{run_id}").json()[-1] == {"name": "Logs the enquiry in Buildium",
                                                       "detail": "task 5001", "ms": 120, "ok": True}


def test_api_links_saved_and_returned_on_next_message(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "t.db"), FakeDecider(decision(), decision()), BUSINESSES))
    cid = client.post("/inbound", json=msg().model_dump(mode="json")).json()["conversation_id"]
    assert client.post(f"/conversations/{cid}/links", json={"buildium_task_id": "5001"}).status_code == 200
    nxt = client.post("/inbound", json=msg(mid="m2").model_dump(mode="json")).json()
    assert nxt["links"] == {"buildium_task_id": "5001"}
    assert client.post("/conversations/999/links", json={"x": "1"}).status_code == 404


# --- fewer plumbing nodes on the n8n canvas: the brain logs these steps itself ---

def test_api_booked_logs_calendar_step(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, FakeDecider(decision()), BUSINESSES))
    out = client.post("/inbound", json=msg().model_dump(mode="json")).json()
    client.post("/booked", json={"conversation_id": out["conversation_id"], "slot": "2026-11-13T09:30:00-05:00",
                                 "event_id": "evt-9", "run_id": out["run_id"], "ms": 240})
    last = client.get(f"/runs/{out['run_id']}").json()[-1]
    assert last == {"name": "Adds it to Google Calendar", "detail": "event evt-9", "ms": 240, "ok": True}


def test_api_links_can_log_a_step(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "t.db"), FakeDecider(decision()), BUSINESSES))
    out = client.post("/inbound", json=msg().model_dump(mode="json")).json()
    r = client.post(f"/conversations/{out['conversation_id']}/links",
                    params={"run_id": out["run_id"], "step": "Logs the enquiry in Buildium", "ms": 90},
                    json={"buildium_task_id": "5001"})
    assert r.status_code == 200
    assert client.get(f"/runs/{out['run_id']}").json()[-1]["name"] == "Logs the enquiry in Buildium"


def test_api_booked_times_the_calendar_step_itself(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "t.db"), FakeDecider(decision()), BUSINESSES))
    out = client.post("/inbound", json=msg().model_dump(mode="json")).json()
    client.post("/booked", json={"conversation_id": out["conversation_id"], "slot": "2026-11-13T09:30:00-05:00",
                                 "event_id": "e1", "run_id": out["run_id"]})
    step = client.get(f"/runs/{out['run_id']}").json()[-1]
    assert step["name"] == "Adds it to Google Calendar" and 0 <= step["ms"] < 5000


def test_offer_drops_times_the_ai_made_up(store):
    # Seen live on 13 Nov: the model wrote its own times before the real ones.
    made_up = "A consult costs $150. Options: 1. Tuesday at 10:00 AM, 2. Wednesday at 2:00 PM."
    out = handle_inbound(msg(), store, FakeDecider(decision(missing=[], reply=made_up)), BUSINESSES, NOW)
    assert out.action == "offer_slots"
    assert "10:00 AM" not in out.reply_text and "2:00 PM" not in out.reply_text
    assert out.reply_text.startswith(OFFER_LEAD_IN)
    assert out.reply_text.count("(New York time)") == 3


def test_offer_drops_a_promise_that_someone_will_follow_up(store):
    # Seen live on 15 Nov (gemini-3.1-flash-lite): "someone will be in touch shortly to assist
    # with your booking", right above the times that are the booking.
    promise = ("Thank you for providing those details. I have shared your information with our team, "
               "and someone will be in touch shortly to assist with your booking.")
    out = handle_inbound(msg(), store, FakeDecider(decision(missing=[], reply=promise)), BUSINESSES, NOW)
    assert out.action == "offer_slots"
    assert "in touch" not in out.reply_text
    assert out.reply_text.startswith(OFFER_LEAD_IN)


def test_offer_keeps_ai_text_without_times(store):
    out = handle_inbound(msg(), store, FakeDecider(decision(missing=[], reply="Thank you, that helps.")), BUSINESSES, NOW)
    assert out.reply_text.startswith("Thank you, that helps.")


# --- confirmation with the video link (plan 2026-11-15, Task 1) ---

def test_confirmation_with_video_link():
    hp = BUSINESSES["harbor-point-law"]
    text = confirmation_text(hp, datetime(2026, 11, 16, 11, 0, tzinfo=NY), "https://meet.google.com/abc-defg-hij")
    assert text == ("You're booked: Mon 16 Nov, 11:00 AM (New York time).\n"
                    "Join by video: https://meet.google.com/abc-defg-hij\n"
                    "This message is your confirmation.")


def test_confirmation_without_link_when_calendar_gave_none():
    text = confirmation_text(BUSINESSES["harbor-point-law"], datetime(2026, 11, 16, 11, 0, tzinfo=NY), None)
    assert "Join by video" not in text and text.endswith("This message is your confirmation.")


def test_property_showing_never_gets_a_video_link():
    text = confirmation_text(BUSINESSES["maple-street-pm"], datetime(2026, 11, 16, 11, 0, tzinfo=NY),
                             "https://meet.google.com/x")
    assert "meet.google.com" not in text


def test_api_booked_returns_confirmation_and_stores_link(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, FakeDecider(decision()), BUSINESSES))
    cid = client.post("/inbound", json=msg().model_dump(mode="json")).json()["conversation_id"]
    r = client.post("/booked", json={"conversation_id": cid, "slot": "2026-11-16T11:00:00-05:00",
                                     "meet_link": "https://meet.google.com/abc-defg-hij"}).json()
    assert r["reply_text"].startswith("You're booked: Mon 16 Nov, 11:00 AM (New York time).")
    assert "Join by video: https://meet.google.com/abc-defg-hij" in r["reply_text"]
    conv = store.get_conversation(cid)
    assert conv.meeting_link == "https://meet.google.com/abc-defg-hij" and conv.booked_at


# --- a booked lead who writes again (plan 2026-11-15, Task 4) ---

def _booked_then(store, d, text):
    out = _offer_then_pick(store)
    store.update_conversation(out.conversation_id, stage="booked", booked_slot=out.slot_to_book.isoformat())
    return handle_inbound(msg(text=text, mid="m3"), store, FakeDecider(d), BUSINESSES, NOW + timedelta(minutes=5))


def test_booked_lead_writing_again_is_reminded_and_owner_alerted(store):
    d = decision(intent="question", missing=[], reply="The team will help with that.")
    out = _booked_then(store, d, "Can I move it to Tuesday?")
    assert out.action == "reply"
    assert "You're booked for Wed 11 Nov, 12:30 PM (New York time)." in out.reply_text
    assert out.alert_owner is True


def test_booked_lead_picking_a_number_again_is_not_booked_twice(store):
    d = decision(intent="slot_choice", missing=[], chosen_slot=1, reply="Great.")
    out = _booked_then(store, d, "2")
    assert out.action == "reply" and out.alert_owner is True
    assert "You're booked for Wed 11 Nov, 12:30 PM (New York time)." in out.reply_text


def test_lead_writing_after_the_meeting_is_not_told_it_is_still_booked(store):
    # Final review, 15 Nov: "You're booked for <yesterday>" would be false, written by code.
    out = _offer_then_pick(store)
    store.update_conversation(out.conversation_id, stage="booked", booked_slot=out.slot_to_book.isoformat())
    d = decision(intent="question", missing=[], reply="The team will help with that.")
    later = handle_inbound(msg(text="Can I book a follow-up?", mid="m3"), store, FakeDecider(d), BUSINESSES,
                           NOW + timedelta(days=2))
    assert "You're booked for" not in later.reply_text
    assert later.alert_owner is True


# --- the owner hears about every booking (15 Nov) ---

def test_api_booked_returns_owner_email_with_link_and_event(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, FakeDecider(decision()), BUSINESSES))
    cid = client.post("/inbound", json=msg().model_dump(mode="json")).json()["conversation_id"]
    store.update_conversation(cid, lead={"name": "Ana Reyes", "phone": "+15551230000", "country": "India"},
                              hot=True)
    r = client.post("/booked", json={"conversation_id": cid, "slot": "2026-11-16T11:00:00-05:00",
                                     "meet_link": "https://meet.google.com/abc-defg-hij",
                                     "event_link": "https://www.google.com/calendar/event?eid=abc"}).json()
    mail = r["owner_email"]
    assert mail["subject"] == "New consult booked: Ana Reyes, Mon 16 Nov, 11:00 AM (New York time)"
    body = mail["body"]
    assert "Join by video: https://meet.google.com/abc-defg-hij" in body
    assert "Calendar: https://www.google.com/calendar/event?eid=abc" in body
    assert "Phone: +15551230000" in body and "Country: India" in body
    assert "Urgent" in body


def test_owner_email_for_a_showing_has_no_video_line(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, FakeDecider(decision()), BUSINESSES))
    cid = client.post("/inbound", json=msg(business="maple-street-pm").model_dump(mode="json")).json()["conversation_id"]
    r = client.post("/booked", json={"conversation_id": cid, "slot": "2026-11-16T11:00:00-05:00",
                                     "meet_link": "https://meet.google.com/x"}).json()
    assert r["owner_email"]["subject"].startswith("New showing booked: ")
    assert "Join by video" not in r["owner_email"]["body"]


def test_unrelated_message_from_a_booked_lead_keeps_the_booking(store):
    out = _booked_then(store, decision(intent="off_topic", reply="Nice weather."), "lol wrong chat")
    conv = store.get_conversation(out.conversation_id)
    assert conv.stage == "booked"
    assert "You're booked for Wed 11 Nov, 12:30 PM (New York time)." in out.reply_text


# --- questions whose answers need a person (16 Nov) ---

HANDOFF = "Good question. I've passed it to the team, and someone from the firm will get back to you."


@pytest.mark.parametrize("reply", ["Yes, your wife is welcome.", "The fee is $999.", "Great."])
@pytest.mark.parametrize("needs_person", [False, True])
def test_booked_reply_is_written_only_by_code(store, reply, needs_person):
    d = decision(intent="question", missing=[], reply=reply, needs_person=needs_person)
    out = _booked_then(store, d, "Can I bring my wife?")
    assert out.reply_text == HANDOFF + "\nYou're booked for Wed 11 Nov, 12:30 PM (New York time)."
    assert reply not in out.reply_text
    assert out.alert_owner and out.summary == d.summary
    assert "Hands to a person" in [s["name"] for s in store.get_run(out.run_id)]


def test_after_meeting_reply_is_only_handoff(store):
    out = _offer_then_pick(store)
    store.update_conversation(out.conversation_id, stage="booked", booked_slot=out.slot_to_book.isoformat())
    d = decision(reply="Yes, your wife is welcome.")
    later = handle_inbound(msg(mid="m3"), store, FakeDecider(d), BUSINESSES, NOW + timedelta(days=2))
    assert later.reply_text == HANDOFF
    assert later.alert_owner and later.summary == d.summary


@pytest.mark.parametrize("stage", ["new", "qualifying", "slots_offered"])
def test_needs_person_drops_ai_reply_and_does_not_offer_or_book(store, stage):
    conv = store.get_or_create_conversation("harbor-point-law", "whatsapp", "+15550001", NOW)
    store.update_conversation(conv.id, stage=stage, offered_slots=[(NOW + timedelta(hours=4)).isoformat()] if stage == "slots_offered" else [])
    d = decision(intent="slot_choice", chosen_slot=0, missing=[], needs_person=True, reply="Yes, pay $999 tomorrow.")
    out = handle_inbound(msg(), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.action == "reply" and out.reply_text == HANDOFF
    assert out.alert_owner and out.summary == d.summary
    assert out.slot_to_book is None and out.ui is None
    assert store.get_conversation(conv.id).stage == stage
    assert "Hands to a person" in [s["name"] for s in store.get_run(out.run_id)]
    # The handoff does not close the conversation or prevent normal booking later.
    nxt = handle_inbound(msg(mid="m2"), store, FakeDecider(decision(missing=[], needs_person=False)), BUSINESSES, NOW)
    assert nxt.action == ("reply" if stage == "slots_offered" else "offer_slots")


def test_needs_person_false_keeps_normal_reply(store):
    d = decision(needs_person=False)
    out = handle_inbound(msg(), store, FakeDecider(d), BUSINESSES, NOW)
    assert out.reply_text == d.reply and not out.alert_owner


def test_decision_needs_person_defaults_false():
    assert decision().needs_person is False
    assert "needs_person" in Decision.model_json_schema()["properties"]
