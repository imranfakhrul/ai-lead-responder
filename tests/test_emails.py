"""The HTML for the four emails: escaping, conditional buttons, urgent banner, brand colour."""

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from brain.api import create_app, owner_booking_email
from brain.business import Business, load_all
from brain.emails import safe_url
from brain.flow import handle_inbound, owner_alert_email
from brain.followups import due_followups
from brain.reminders import due_reminders
from brain.store import Store
from tests.test_flow import NOW, FakeDecider, RaisingDecider, decision, msg

NY = ZoneInfo("America/New_York")
BUSINESSES = load_all(Path("business"))
HP, MS = BUSINESSES["harbor-point-law"], BUSINESSES["maple-street-pm"]
SLOT = datetime(2026, 11, 16, 10, 0, tzinfo=NY)
XSS = "<script>alert(1)</script>"
MEET = "https://meet.google.com/abc-defg-hij"
CAL = "https://www.google.com/calendar/event?eid=abc"


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


class Conv:
    def __init__(self, lead, hot=False, channel="whatsapp"):
        self.lead, self.hot, self.channel = lead, hot, channel


def booking(business=HP, lead=None, hot=False, link=MEET, event=CAL, channel="whatsapp"):
    lead = lead if lead is not None else {"name": "Priya Sharma", "phone": "+15551230000", "country": "India"}
    return owner_booking_email(business, Conv(lead, hot, channel), SLOT, link, event)


def followup(store, lead, hot=False, business="harbor-point-law", messages=()):
    t = datetime(2026, 11, 15, 10, 0, tzinfo=NY)
    conv = store.get_or_create_conversation(business, "whatsapp", "+15551230000", t)
    for role, text in messages or [("lead", "Hello"), ("agent", "Which country?")]:
        store.add_message(conv.id, role, text, t)
    store.update_conversation(conv.id, stage="qualifying", hot=hot, lead=lead)
    [f] = due_followups(store, BUSINESSES, business, t + timedelta(hours=2))
    return f


def reminder(store, lead=None, link=MEET, business="harbor-point-law"):
    s = datetime(2026, 11, 16, 11, 0, tzinfo=NY)
    conv = store.get_or_create_conversation(business, "form", "priya@example.com", s - timedelta(days=2))
    store.add_message(conv.id, "lead", "Hi", s - timedelta(days=2))
    store.update_conversation(conv.id, stage="booked", booked_slot=s.isoformat(), meeting_link=link,
                              booked_at=(s - timedelta(days=2)).isoformat(), lead=lead or {"email": "priya@example.com"})
    [r] = due_reminders(store, BUSINESSES, business, s - timedelta(hours=23))
    return r


# --- html present for all four, plain text kept ---

def test_html_present_for_all_four(store):
    mail = booking()
    assert mail["html"].startswith("<!DOCTYPE html>") and mail["body"].startswith("Priya Sharma booked a consult.")
    f = followup(store, {"name": "Ana", "phone": "+15551230000"})
    assert "wrote but did not book" in f.html and f.body.startswith("Ana wrote but did not book")
    r = reminder(store)
    assert "Your consult is tomorrow" in r.html and r.text.startswith("Reminder: your consult")
    alert = owner_alert_email(HP, {"name": "Ana"}, "Summary here", "Last words", 7, False)
    assert alert["html"].startswith("<!DOCTYPE html>") and "Run log: http://localhost:8100/runs/7" in alert["body"]
    assert "Open run log" in alert["html"] and "A person needs to reply" in alert["html"]


def test_all_styles_inline_no_external_resources(store):
    for h in (booking()["html"], followup(store, {"name": "A"}).html):
        assert "<style" not in h and "<script" not in h and "<img" not in h and "<link" not in h
        assert 'max-width:600px' in h and "#F4F4F2" in h and "#E5E5E0" in h


# --- escaping ---

def test_booking_escapes_lead_text():
    h = booking(lead={"name": XSS, "email": "a@b.co", "sponsor": '"><img src=x onerror=1>'})["html"]
    assert XSS not in h and "&lt;script&gt;alert(1)&lt;/script&gt;" in h
    assert "<img" not in h


def test_followup_escapes_messages_and_keeps_line_breaks(store):
    f = followup(store, {"name": XSS}, messages=[("lead", f"{XSS}\nsecond line"), ("agent", "<b>bold</b>")])
    assert XSS not in f.html and "<b>" not in f.html
    assert "&lt;script&gt;" in f.html and "&lt;script&gt;alert(1)&lt;/script&gt;<br>second line" in f.html


def test_followup_shows_only_the_last_12_messages(store):
    f = followup(store, {"name": "A"}, messages=[("lead", f"message-{i:02d}") for i in range(15)])
    assert "message-02" not in f.html and "message-03" in f.html and "message-14" in f.html


def test_reminder_and_alert_escape():
    alert = owner_alert_email(HP, {"name": XSS}, XSS, XSS, 1, False)["html"]
    assert XSS not in alert and alert.count("&lt;script&gt;") >= 3


def test_business_name_is_escaped():
    biz = Business(**{**HP.model_dump(), "name": "Fish & <i>Chips</i>"})
    h = owner_booking_email(biz, Conv({"name": "A"}), SLOT, None, None)["html"]
    assert "<i>" not in h and "Fish &amp; &lt;i&gt;Chips&lt;/i&gt;" in h


# --- Meet / calendar buttons ---

def test_meet_button_only_with_a_link():
    assert "Join Google Meet" in booking()["html"] and MEET in booking()["html"]
    assert "Join Google Meet" not in booking(link=None)["html"]
    assert "Open in calendar" in booking()["html"] and "Open in calendar" not in booking(event=None)["html"]


def test_property_booking_says_showing_and_has_no_meet():
    mail = booking(MS, link=None)
    assert "booked a showing" in mail["html"] and "Join Google Meet" not in mail["html"]


def test_reminder_meet_button_with_a_link(store):
    assert "Join Google Meet" in reminder(store).html and MEET in reminder(store).html


def test_reminder_without_link(tmp_path):
    r = reminder(Store(tmp_path / "x.db"), link=None)
    assert "Join Google Meet" not in r.html and "11:00 AM" in r.html


# --- urgent ---

def test_urgent_banner_only_when_hot(store):
    hot, calm = booking(hot=True)["html"], booking()["html"]
    assert "Urgent" in hot and "meets the hot-lead rule" in hot and "#B42318" in hot
    assert "Urgent" not in calm and "#B42318" not in calm
    assert "meets the hot-lead rule" in followup(store, {"name": "A"}, hot=True).html


def test_alert_banner_is_red_and_urgent_only_when_hot():
    assert "#B42318" in owner_alert_email(HP, {}, "s", "r", 1, False)["html"]
    assert "hot-lead rule" not in owner_alert_email(HP, {}, "s", "r", 1, False)["html"]
    hot = owner_alert_email(HP, {}, "s", "r", 1, True)
    assert "hot-lead rule" in hot["html"] and hot["subject"].startswith("Urgent: lead needs a reply")


# --- reach-out buttons ---

def test_reach_out_buttons_with_phone_and_email(store):
    both = followup(store, {"name": "A", "phone": "+1 (555) 123-0000", "email": "a@b.co"}).html
    assert 'href="tel:+15551230000"' in both and 'href="https://wa.me/15551230000"' in both
    assert 'href="mailto:a@b.co"' in both


def test_no_contact_no_buttons_and_email_only(tmp_path):
    h = followup(Store(tmp_path / "e.db"), {"name": "A", "email": "a@b.co"}).html
    assert "mailto:a@b.co" in h and "tel:" not in h and "wa.me" not in h
    bare = followup(Store(tmp_path / "n.db"), {"name": "A"}).html
    assert "tel:" not in bare and "wa.me" not in bare and "mailto:" not in bare


def test_hostile_phone_and_email_make_no_buttons(tmp_path):
    h = followup(Store(tmp_path / "h.db"), {"name": "A", "phone": "abc", "email": 'x"><a href="javascript:1'}).html
    assert "tel:" not in h and "mailto:" not in h and 'href="javascript' not in h


# --- urls ---

@pytest.mark.parametrize("bad", ["javascript:alert(1)", "data:text/html,x", "ftp://x.com/a", "//evil.com",
                                 "https://a.com/x y", 'https://a.com/"onmouseover="x', "tel:+1555", "", None])
def test_non_http_urls_rejected(bad):
    assert safe_url(bad) is None


def test_booking_drops_unsafe_links():
    h = booking(link="javascript:alert(1)", event="data:text/html,hi")["html"]
    assert "javascript:" not in h and "data:text" not in h and "Join Google Meet" not in h


def test_http_urls_kept():
    assert safe_url("https://meet.google.com/a-b") == "https://meet.google.com/a-b"
    assert safe_url("http://localhost:8100/runs/3") == "http://localhost:8100/runs/3"


# --- brand colour ---

def test_brand_colour_from_the_yaml():
    assert HP.brand_color == "#1F3A5F" and MS.brand_color == "#2F6B4F"
    assert "#2F6B4F" in booking(MS, link=None)["html"] and "#1F3A5F" not in booking(MS, link=None)["html"]
    assert "#1F3A5F" in booking(HP)["html"] and "#2F6B4F" not in booking(HP)["html"]


def test_brand_colour_default_and_validation():
    base = HP.model_dump()
    base.pop("brand_color")
    assert Business(**base).brand_color == "#1F3A5F"
    for bad in ("red", "#12345", "#GGGGGG", "1F3A5F"):
        with pytest.raises(ValueError):
            Business(**{**base, "brand_color": bad})


def test_footer_names_the_business():
    assert "Sent by the Maple Street Property Management lead responder" in booking(MS)["html"]


# --- the owner alert comes from the brain ---

def test_inbound_carries_the_alert_email_only_when_alerting(store):
    ok = handle_inbound(msg(), store, FakeDecider(decision(hot=True)), BUSINESSES, NOW)
    assert ok.alert_owner is False and ok.owner_alert_email is None
    down = handle_inbound(msg(mid="m2", business="maple-street-pm"), store, RaisingDecider(), BUSINESSES, NOW)
    mail = down.owner_alert_email
    assert down.alert_owner and mail["subject"] == "Lead needs a reply — Maple Street Property Management"
    assert "AI unavailable" in mail["body"] and "we'll get back to you within the hour" in mail["body"]
    assert f"Run log: http://localhost:8100/runs/{down.run_id}" in mail["body"]
    assert "#2F6B4F" in mail["html"] and "Last reply sent" in mail["html"]
    assert "we&#x27;ll get back to you" in mail["html"]


def test_alert_for_a_booked_lead_has_the_reply_sent(store):
    c = TestClient(create_app(store, FakeDecider(decision(), decision(summary="Wants to move it")), BUSINESSES))
    cid = c.post("/inbound", json=msg().model_dump(mode="json")).json()["conversation_id"]
    c.post("/booked", json={"conversation_id": cid, "slot": "2030-01-07T11:00:00-05:00"})
    out = c.post("/inbound", json=msg(text="Can we move it?", mid="m2").model_dump(mode="json")).json()
    mail = out["owner_alert_email"]
    assert "Wants to move it" in mail["body"] and "You're booked for" in mail["body"]
    assert "You&#x27;re booked for" in mail["html"]


def test_booked_endpoint_returns_html(store):
    c = TestClient(create_app(store, FakeDecider(decision()), BUSINESSES))
    cid = c.post("/inbound", json=msg().model_dump(mode="json")).json()["conversation_id"]
    r = c.post("/booked", json={"conversation_id": cid, "slot": "2026-11-16T11:00:00-05:00", "meet_link": MEET}).json()
    assert MEET in r["owner_email"]["html"] and "Join Google Meet" in r["owner_email"]["html"]
