"""Website chat contracts: deterministic contact, booking and abuse checks."""
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from brain.api import create_app
from brain.flow import Inbound, handle_inbound
from brain.followups import due_followups
from tests.test_flow import NOW, BUSINESSES, FakeDecider, decision, store


def chat(**kw):
    return Inbound(**{**dict(channel='chat', sender='chat-test', message_id=str(uuid4()),
        business_id='harbor-point-law', text='What is the price?', received_at=NOW), **kw})


def run(store, d=None, now=NOW, **kw):
    return handle_inbound(chat(**kw), store, d or FakeDecider(), BUSINESSES, now)


def offer(store):
    return run(store, FakeDecider(decision(missing=[], reply='Thanks.')))


def test_chat_offer_has_buttons_without_numbered_text(store):
    out = offer(store)
    assert out.action == 'offer_slots'
    assert len(out.ui['slots']) == 3
    assert out.ui['slots'][0]['index'] == 0
    assert 'New York time' in out.ui['slots'][0]['label']
    assert '1. ' not in out.reply_text and 'Reply 1' not in out.reply_text


def test_email_ask_once_after_real_answer(store):
    out = run(store, FakeDecider(decision(intent='off_topic')))
    assert not out.ui
    out = run(store, FakeDecider(decision()))
    assert out.ui == {'ask_email': True}
    out = run(store, FakeDecider(decision()))
    assert not out.ui


def test_contact_saved_without_ai(store):
    d = FakeDecider()
    out = run(store, d, kind='contact', email='demo@example.com')
    assert out.action == 'ignore' and out.lead['email'] == 'demo@example.com'
    assert d.calls == 0
    out = run(store, FakeDecider(decision()))
    assert not out.ui


@pytest.mark.parametrize('fields', [dict(email='bad'), dict(name='Demo'), dict(name=' ', email='x@y.com'),
    dict(name='Demo', email='bad'), dict(name='Demo', email='x@y.com', phone='garbage'),
    dict(name='Demo', email='x@y.com', slot_index=5)])
def test_invalid_contact_or_booking_rejected_without_ai(store, fields):
    offer(store)
    d = FakeDecider()
    out = run(store, d, kind='book', **fields)
    assert out.action != 'book' and d.calls == 0
    assert 'check' in out.reply_text.lower()


def test_invalid_soft_email_not_saved(store):
    out = run(store, kind='contact', email='not-an-email')
    assert 'email' not in out.lead and out.action != 'book'


def test_book_no_ai_and_double_book_refused(store):
    initial = offer(store)
    d = FakeDecider()
    fields = dict(kind='book', slot_index=0, name='Demo Visitor', email='demo@example.com')
    out = run(store, d, **fields)
    assert out.action == 'book' and d.calls == 0
    # A second click while the calendar request is still running must also be safe.
    assert run(store, **fields).action != 'book'
    store.update_conversation(initial.conversation_id, stage='booked', booked_slot=out.slot_to_book.isoformat())
    assert run(store, **fields).action != 'book'


@pytest.mark.parametrize('past', [False, True])
def test_book_taken_or_past_reoffers(store, past):
    out = offer(store)
    from datetime import datetime
    slot = datetime.fromisoformat(store.get_conversation(out.conversation_id).offered_slots[0])
    out = run(store, kind='book', slot_index=0, name='Demo', email='x@y.com',
        busy=[] if past else [(slot, slot + timedelta(minutes=30))],
        now=NOW + timedelta(days=3) if past else NOW)
    assert out.action == 'offer_slots' and len(out.ui['slots']) == 3
    assert 'Reply 1' not in out.reply_text


def test_honeypot_and_long_message_no_ai(store):
    d = FakeDecider()
    assert run(store, d, honeypot='bot').action == 'ignore'
    out = run(store, d, text='x' * 1001)
    assert out.action == 'reply' and d.calls == 0


def test_rate_limits_without_ai(store):
    d = FakeDecider(*[decision() for _ in range(60)])
    for i in range(60):
        now = NOW + timedelta(minutes=i // 10)
        run(store, d, now=now, received_at=now)
        if i == 9:
            limited = run(store, d)
            assert 'limit' in limited.reply_text.lower() and d.calls == 10
    now = NOW + timedelta(minutes=7)
    limited = run(store, d, now=now, received_at=now)
    assert 'limit' in limited.reply_text.lower() and d.calls == 60


def test_no_contact_followup(store):
    run(store, FakeDecider(decision()))
    mail = due_followups(store, BUSINESSES, 'harbor-point-law', NOW + timedelta(hours=2))[0]
    assert 'They left no contact details' in mail.body
    assert 'They left no contact details' in mail.html
    assert 'mailto:' not in mail.html and 'tel:' not in mail.html
    assert 'Website chat' in mail.html and 'Website chat' in mail.body


def test_booked_chat_ui(store):
    out = offer(store)
    client = TestClient(create_app(store, FakeDecider(), BUSINESSES))
    body = client.post('/booked', json=dict(conversation_id=out.conversation_id,
        slot='2026-11-16T11:00:00-05:00', meet_link='https://meet.google.com/demo')).json()
    assert body['ui']['booked']['meet_link'] == 'https://meet.google.com/demo'
    assert 'New York time' in body['ui']['booked']['label']


def test_minute_limit_is_per_sender_across_businesses(store):
    d = FakeDecider(*[decision() for _ in range(11)])
    for _ in range(10):
        run(store, d)
    out = run(store, d, business_id='maple-street-pm')
    assert 'limit' in out.reply_text.lower() and d.calls == 10


def test_chat_typed_slot_choice_cannot_skip_booking_form(store):
    offer(store)
    out = run(store, FakeDecider(decision(intent='slot_choice', chosen_slot=0, missing=[])), text='1')
    assert out.action != 'book'


def test_contact_flag_survives_reopen(store):
    from brain.store import Store
    run(store, FakeDecider(decision()))
    reopened = Store(store.db.execute('PRAGMA database_list').fetchone()['file'])
    assert not run(reopened, FakeDecider(decision())).ui


def test_chat_reminders_use_saved_email(store):
    from brain.reminders import due_reminders
    out = offer(store)
    store.update_conversation(out.conversation_id, stage='booked', lead={'email':'demo@example.com'},
        booked_slot=(NOW + timedelta(days=2)).isoformat(), booked_at=NOW.isoformat())
    reminders = due_reminders(store, BUSINESSES, 'harbor-point-law', NOW + timedelta(days=1))
    assert reminders[0].to == 'demo@example.com' and reminders[0].channel == 'chat'


def test_pending_booking_returns_clear_handoff_without_ai(store):
    offer(store)
    fields = dict(kind='book', slot_index=0, name='Demo Visitor', email='demo@example.com')
    assert run(store, **fields).action == 'book'
    d = FakeDecider()
    out = run(store, d, **fields)
    assert out.action == 'reply' and d.calls == 0
    assert out.reply_text == "We couldn't confirm that time. Someone from the firm will email you shortly."
    assert out.ui == {'booking_failed': True}
    assert out.alert_owner and 'demo@example.com' in out.owner_alert_email['body']


def test_calendar_failure_hands_off_pending_booking_without_releasing_claim(store):
    offer(store)
    out = run(store, kind='book', slot_index=0, name='Demo Visitor', email='demo@example.com')
    client = TestClient(create_app(store, FakeDecider(), BUSINESSES))
    result = client.post('/booking-failed', json={'conversation_id': out.conversation_id,
                                                'run_id': out.run_id})
    assert result.status_code == 200
    body = result.json()
    assert body['reply_text'] == "We couldn't confirm that time. Someone from the firm will email you shortly."
    assert body['ui'] == {'booking_failed': True} and body['alert_owner']
    assert 'demo@example.com' in body['owner_alert_email']['body']
    assert store.get_conversation(out.conversation_id).booking_pending
    assert run(store, kind='book', slot_index=0, name='Demo Visitor', email='demo@example.com').action != 'book'


def test_generated_calendar_failure_path_notifies_owner_for_chat():
    from scripts.make_workflows import hp_nodes, hp_conn, ms_nodes, ms_conn
    for nodes, connections in [(hp_nodes, hp_conn), (ms_nodes, ms_conn)]:
        by_name = {n['name']: n for n in nodes}
        assert by_name['Add to calendar']['onError'] == 'continueErrorOutput'
        assert connections['Add to calendar']['main'][1][0]['node'] == 'Website chat booking?'
        assert by_name['Record booking failure']['parameters']['url'].endswith('/booking-failed')
        targets = {n['node'] for n in connections['Record booking failure']['main'][0]}
        assert targets == {'Explain booking problem', 'Booking failure needs owner?'}
        assert connections['Booking failure needs owner?']['main'][0][0]['node'] == 'Tell owner booking failed'
        assert 'throw new Error' in by_name['Raise calendar error']['parameters']['jsCode']


def test_late_failure_callback_cannot_replace_a_confirmed_booking(store):
    offer(store)
    out = run(store, kind='book', slot_index=0, name='Demo Visitor', email='demo@example.com')
    store.update_conversation(out.conversation_id, stage='booked', booked_slot=out.slot_to_book.isoformat(),
                              meeting_link='https://meet.google.com/demo')
    client = TestClient(create_app(store, FakeDecider(), BUSINESSES))
    body = client.post('/booking-failed', json={'conversation_id': out.conversation_id,
                                              'run_id': out.run_id}).json()
    assert body['ui']['booked']['meet_link'] == 'https://meet.google.com/demo'
    assert not body['alert_owner']
    assert 'couldn\'t confirm' not in body['reply_text']
    assert store.get_conversation(out.conversation_id).stage == 'booked'


def test_failure_callback_requires_a_pending_chat_booking(store):
    out = offer(store)
    client = TestClient(create_app(store, FakeDecider(), BUSINESSES))
    assert client.post('/booking-failed', json={'conversation_id': out.conversation_id,
                                              'run_id': out.run_id}).status_code == 409
    assert client.post('/booking-failed', json={'conversation_id': 999,
                                              'run_id': out.run_id}).status_code == 404
