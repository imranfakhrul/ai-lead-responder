from datetime import datetime, timedelta, timezone

import pytest

from brain.runlog import RunLog
from brain.store import Store

T0 = datetime(2026, 11, 12, 21, 40, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def test_duplicate_message_id_is_ignored(store):
    assert store.seen_message("whatsapp", "wamid.1") is False
    assert store.seen_message("whatsapp", "wamid.1") is True
    assert store.seen_message("email", "wamid.1") is False


def test_same_sender_same_conversation(store):
    a = store.get_or_create_conversation("harbor-point-law", "whatsapp", "+15550001", T0)
    store.add_message(a.id, "lead", "hi", T0)
    b = store.get_or_create_conversation("harbor-point-law", "whatsapp", "+15550001", T0 + timedelta(hours=2))
    assert a.id == b.id
    assert b.messages[0][:2] == ("lead", "hi")


def test_conversation_restarts_after_7_days(store):
    a = store.get_or_create_conversation("harbor-point-law", "whatsapp", "+15550001", T0)
    store.add_message(a.id, "lead", "hi", T0)
    b = store.get_or_create_conversation("harbor-point-law", "whatsapp", "+15550001", T0 + timedelta(days=8))
    assert b.id != a.id
    assert b.messages == []


def test_update_round_trips_json_fields(store):
    c = store.get_or_create_conversation("maple-street-pm", "form", "renter@example.com", T0)
    store.update_conversation(c.id, stage="slots_offered", lead={"unit": "Oak Ave 2B"},
                              offered_slots=["2026-11-14T15:00:00-05:00"], hot=True)
    again = store.get_conversation(c.id)
    assert again.stage == "slots_offered"
    assert again.lead == {"unit": "Oak Ave 2B"}
    assert again.offered_slots == ["2026-11-14T15:00:00-05:00"]
    assert again.hot is True


def test_update_rejects_unknown_field(store):
    c = store.get_or_create_conversation("maple-street-pm", "form", "x@example.com", T0)
    with pytest.raises(ValueError):
        store.update_conversation(c.id, password="nope")


def test_step_records_time_and_order(store):
    log = RunLog(store)
    run = log.start(conversation_id=1)
    with log.step(run, "Message received", "WhatsApp"):
        pass
    with log.step(run, "Reads intent", "visa question"):
        pass
    steps = store.get_run(run)
    assert [s["name"] for s in steps] == ["Message received", "Reads intent"]
    assert all(s["ok"] and s["ms"] >= 0 for s in steps)


def test_step_failure_is_recorded_and_reraised(store):
    log = RunLog(store)
    run = log.start(conversation_id=1)
    with pytest.raises(RuntimeError):
        with log.step(run, "Reads intent", ""):
            raise RuntimeError("gemini down")
    (step,) = store.get_run(run)
    assert step["ok"] is False
    assert "gemini down" in step["detail"]


def test_links_merge(tmp_path):
    s = Store(tmp_path / "s.db")
    c = s.get_or_create_conversation("b", "form", "a@x.com", datetime(2026, 11, 11, tzinfo=timezone.utc))
    s.set_links(c.id, {"clio_lead": "1"})
    s.set_links(c.id, {"buildium_task_id": "5001"})
    assert s.get_conversation(c.id).links == {"clio_lead": "1", "buildium_task_id": "5001"}
