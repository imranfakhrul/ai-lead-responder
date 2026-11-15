"""One email per lead (his decision, 15 Nov): the booking email, or, when a lead has gone quiet for an
hour without booking, one "did not book" email so the owner can reach out."""

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from brain.api import create_app
from brain.business import load_all
from brain.followups import due_followups
from brain.store import Store

NY = ZoneInfo("America/New_York")
BUSINESSES = load_all(Path("business"))
T = datetime(2026, 11, 15, 10, 0, tzinfo=NY)  # the lead's last message


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def lead(store, stage="qualifying", hot=False, business="harbor-point-law"):
    conv = store.get_or_create_conversation(business, "whatsapp", "+15551230000", T - timedelta(minutes=5))
    store.add_message(conv.id, "lead", "Hi, my H-1B deadline is in three weeks", T - timedelta(minutes=5))
    store.add_message(conv.id, "agent", "Could you tell me your country?", T - timedelta(minutes=5))
    store.add_message(conv.id, "lead", "India", T)
    store.update_conversation(conv.id, stage=stage, hot=hot,
                              lead={"name": "Ana Reyes", "phone": "+15551230000", "country": "India"})
    return conv.id


def test_due_an_hour_after_the_last_message(store):
    cid = lead(store)
    assert due_followups(store, BUSINESSES, "harbor-point-law", T + timedelta(minutes=59)) == []
    [f] = due_followups(store, BUSINESSES, "harbor-point-law", T + timedelta(minutes=61))
    assert f.conversation_id == cid
    assert f.subject == "Lead did not book: Ana Reyes (Harbor Point Immigration Law)"


def test_body_has_contact_facts_and_what_was_said(store):
    lead(store, hot=True)
    [f] = due_followups(store, BUSINESSES, "harbor-point-law", T + timedelta(hours=2))
    assert "Ana Reyes wrote but did not book. Reach out to them yourself." in f.body
    assert "Urgent: this lead meets the hot-lead rule." in f.body
    assert "Phone: +15551230000" in f.body and "Country: India" in f.body
    assert "Lead: Hi, my H-1B deadline is in three weeks" in f.body and "Agent: Could you tell me your country?" in f.body


@pytest.mark.parametrize("stage", ["booked", "cancelled", "spam"])
def test_not_for_booked_cancelled_or_spam(store, stage):
    lead(store, stage=stage)
    assert due_followups(store, BUSINESSES, "harbor-point-law", T + timedelta(hours=2)) == []


def test_only_once(store):
    cid = lead(store)
    store.mark_owner_emailed(cid, T + timedelta(hours=1))
    assert due_followups(store, BUSINESSES, "harbor-point-law", T + timedelta(hours=3)) == []


def test_lead_writing_again_resets_the_hour(store):
    cid = lead(store)
    store.add_message(cid, "lead", "Still there?", T + timedelta(minutes=50))
    assert due_followups(store, BUSINESSES, "harbor-point-law", T + timedelta(minutes=70)) == []


def test_other_business_not_listed(store):
    lead(store)
    assert due_followups(store, BUSINESSES, "maple-street-pm", T + timedelta(hours=2)) == []


def test_owner_already_alerted_by_the_flow_gets_no_second_email(tmp_path):
    # The AI was down: the lead was promised a reply within the hour and the owner was emailed then.
    from brain.decide import DecisionError
    from brain.flow import Inbound, handle_inbound

    class Down:
        def decide(self, *a, **k):
            raise DecisionError("503")

    store = Store(tmp_path / "t.db")
    out = handle_inbound(Inbound(channel="whatsapp", message_id="m1", sender="+15551230000", phone="+15551230000",
                                 text="Hi", received_at=T, business_id="harbor-point-law"),
                         store, Down(), BUSINESSES, T)
    assert out.alert_owner
    assert due_followups(store, BUSINESSES, "harbor-point-law", T + timedelta(hours=2)) == []


def test_api_due_and_sent(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, None, BUSINESSES))
    cid = lead(store)
    now = (T + timedelta(hours=2)).isoformat()
    [f] = client.get("/followups/due", params={"business_id": "harbor-point-law", "now": now}).json()
    assert f["conversation_id"] == cid
    assert client.post("/followups/sent", json={"conversation_id": cid}).json() == {"ok": True}
    assert client.get("/followups/due", params={"business_id": "harbor-point-law", "now": now}).json() == []


def test_conversations_from_before_this_change_are_not_emailed(tmp_path):
    # Adding the column must not send a "did not book" email for every old conversation.
    import sqlite3
    db = tmp_path / "old.db"
    store = Store(db)
    cid = lead(store)
    store.db.execute("ALTER TABLE conversations DROP COLUMN owner_emailed_at")
    store.db.commit()
    store.db.close()
    reopened = Store(db)
    assert due_followups(reopened, BUSINESSES, "harbor-point-law", T + timedelta(hours=2)) == []
    assert reopened.get_conversation(cid).id == cid
