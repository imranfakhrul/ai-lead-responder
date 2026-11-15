"""Which reminders are due (plan 2026-11-15, Task 3). WhatsApp only inside the 24-hour window."""

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from brain.api import create_app
from brain.business import load_all
from brain.reminders import due_reminders
from brain.store import Store

NY = ZoneInfo("America/New_York")
BUSINESSES = load_all(Path("business"))
S = datetime(2026, 11, 16, 11, 0, tzinfo=NY)  # the booked consult, Monday 11:00 AM New York
B = datetime(2026, 11, 14, 9, 0, tzinfo=NY)  # when it was booked
LINK = "https://meet.google.com/abc-defg-hij"


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def booked(store, *, channel="whatsapp", sender="+15551230000", slot=S, booked_at=B,
           last_inbound=S - timedelta(hours=24, minutes=30), lead=None, business="harbor-point-law"):
    conv = store.get_or_create_conversation(business, channel, sender, last_inbound)
    store.add_message(conv.id, "lead", "Hi", last_inbound)
    store.update_conversation(conv.id, stage="booked", booked_slot=slot.isoformat(), booked_at=booked_at.isoformat(),
                              meeting_link=LINK, lead=lead or {})
    return conv.id


def due(store, now, business="harbor-point-law"):
    return due_reminders(store, BUSINESSES, business, now)


def test_24h_due_inside_window(store):
    booked(store)
    [r] = due(store, S - timedelta(hours=23))
    assert r.kind == "24h" and r.when_text.startswith("tomorrow, Mon 16 Nov, 11:00 AM")


def test_nothing_due_before_window(store):
    booked(store)
    assert due(store, S - timedelta(hours=25)) == []


def test_1h_due_and_24h_not_repeated(store):
    cid = booked(store)
    store.mark_reminder_sent(cid, "24h", S.isoformat(), S - timedelta(hours=23))
    [r] = due(store, S - timedelta(minutes=50))
    assert r.kind == "1h" and r.when_text == "in one hour, at 11:00 AM (New York time)"


def test_none_after_start(store):
    booked(store)
    assert due(store, S + timedelta(minutes=1)) == []


def test_late_booking_skips_24h(store):
    booked(store, booked_at=S - timedelta(hours=5), last_inbound=S - timedelta(hours=5))
    assert due(store, S - timedelta(hours=4)) == []
    [r] = due(store, S - timedelta(minutes=30))
    assert r.kind == "1h"


def test_rebooked_slot_reminds_again(store):
    cid = booked(store)
    store.mark_reminder_sent(cid, "24h", S.isoformat(), S - timedelta(hours=23))
    s2 = S + timedelta(days=1)
    store.update_conversation(cid, booked_slot=s2.isoformat())
    store.add_message(cid, "lead", "Can we do Tuesday?", s2 - timedelta(hours=24, minutes=30))
    [r] = due(store, s2 - timedelta(hours=23))
    assert r.kind == "24h" and r.slot == s2.isoformat()


def test_form_lead_without_email_skipped(store):
    booked(store, channel="form", sender="+15550001111", lead={"phone": "+15550001111"})
    assert due(store, S - timedelta(hours=23)) == []


def test_whatsapp_to_has_no_plus(store):
    booked(store)
    [r] = due(store, S - timedelta(hours=23))
    assert r.to == "15551230000"


def test_whatsapp_24h_skipped_when_window_closed(store):
    booked(store, last_inbound=S - timedelta(hours=50))
    assert [r.kind for r in due(store, S - timedelta(hours=23))] == []


def test_window_reminder_before_window_shuts(store):
    last = S - timedelta(hours=48)
    booked(store, last_inbound=last, booked_at=last)
    [r] = due(store, last + timedelta(hours=23, minutes=10))
    assert r.kind == "window"
    assert "Mon 16 Nov, 11:00 AM (New York time)" in r.text and LINK in r.text


def test_window_reminder_only_once(store):
    last = S - timedelta(hours=48)
    cid = booked(store, last_inbound=last, booked_at=last)
    store.mark_reminder_sent(cid, "window", S.isoformat(), last + timedelta(hours=23, minutes=10))
    assert due(store, last + timedelta(hours=23, minutes=40)) == []


def test_reply_reopens_window_for_1h(store):
    last = S - timedelta(hours=48)
    cid = booked(store, last_inbound=last, booked_at=last)
    store.mark_reminder_sent(cid, "window", S.isoformat(), last + timedelta(hours=23, minutes=10))
    store.add_message(cid, "lead", "Thanks, see you then", S - timedelta(hours=3))
    [r] = due(store, S - timedelta(minutes=50))
    assert r.kind == "1h"


def test_email_lead_ignores_window(store):
    booked(store, channel="form", sender="ana@example.com", lead={"email": "ana@example.com"},
           last_inbound=S - timedelta(hours=50))
    [r] = due(store, S - timedelta(hours=23))
    assert r.kind == "24h" and r.to == "ana@example.com"


def test_reminder_text(store):
    booked(store)
    [r] = due(store, S - timedelta(minutes=50))
    assert r.text == ("Reminder: your consult with Harbor Point Immigration Law is in one hour, at 11:00 AM (New York time).\n"
                      "Join by video: https://meet.google.com/abc-defg-hij\n"
                      "If you need to change it, reply to this message.")


def test_api_due_and_sent(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, None, BUSINESSES))
    cid = booked(store)
    now = (S - timedelta(hours=23)).isoformat()
    [r] = client.get("/reminders/due", params={"business_id": "harbor-point-law", "now": now}).json()
    assert r["conversation_id"] == cid and r["kind"] == "24h"
    assert client.post("/reminders/sent", json={"conversation_id": cid, "kind": "24h", "slot": r["slot"]}).json() == {"ok": True}
    assert client.get("/reminders/due", params={"business_id": "harbor-point-law", "now": now}).json() == []


# --- moved or cancelled in Google Calendar (final review, 15 Nov) ---

def test_reminder_carries_the_calendar_event_id(store):
    cid = booked(store)
    store.update_conversation(cid, event_id="evt-123")
    [r] = due(store, S - timedelta(hours=23))
    assert r.event_id == "evt-123"


def test_api_booked_stores_event_id(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, None, BUSINESSES))
    cid = booked(store)
    client.post("/booked", json={"conversation_id": cid, "slot": S.isoformat(), "event_id": "evt-9"})
    assert store.get_conversation(cid).event_id == "evt-9"


def test_api_booking_moved_reminds_for_new_time(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, None, BUSINESSES))
    cid = booked(store)
    s2 = S + timedelta(hours=2)
    assert client.post(f"/conversations/{cid}/booking", json={"slot": s2.isoformat()}).json() == {"ok": True}
    store.add_message(cid, "lead", "Thanks", s2 - timedelta(hours=3))  # keeps the WhatsApp window open
    [r] = due_reminders(store, BUSINESSES, "harbor-point-law", s2 - timedelta(minutes=50))
    assert r.kind == "1h" and r.slot == s2.isoformat()


def test_api_booking_cancelled_stops_reminders(tmp_path):
    store = Store(tmp_path / "t.db")
    client = TestClient(create_app(store, None, BUSINESSES))
    cid = booked(store)
    client.post(f"/conversations/{cid}/booking", json={"cancelled": True})
    assert store.get_conversation(cid).stage == "cancelled"
    assert due_reminders(store, BUSINESSES, "harbor-point-law", S - timedelta(hours=23)) == []
