"""The brain's HTTP API. n8n calls POST /inbound once per message and does what the answer says."""

import os
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from brain.business import Business, load_all
from brain.decide import Decider
from brain.flow import (BOOKING_UNCONFIRMED, Inbound, Outbound, UnknownBusiness,
                        confirmation_text, handle_inbound, owner_alert_email)
from brain.emails import booking_html
from brain.followups import Followup, due_followups
from brain.reminders import Reminder, due_reminders
from brain.slots import format_slot
from brain.store import Store

ROOT = Path(__file__).resolve().parent.parent


class Step(BaseModel):
    name: str
    detail: str = ""
    ms: int = 0
    ok: bool = True


class Booked(BaseModel):
    conversation_id: int
    slot: str  # ISO time of the booked slot
    event_id: str = ""
    run_id: int | None = None  # when given, the run log gets "Adds it to Google Calendar"
    ms: int = 0
    meet_link: str | None = None  # Google Calendar's hangoutLink, when the event has a Meet
    event_link: str | None = None  # Google Calendar's htmlLink: opens the event for the owner


class BookingFailed(BaseModel):
    conversation_id: int
    run_id: int


class BookingChange(BaseModel):
    slot: str | None = None  # the event's new start, when someone moved it in Google Calendar
    cancelled: bool = False


class FollowupSent(BaseModel):
    conversation_id: int


class ReminderSent(BaseModel):
    conversation_id: int
    kind: str
    slot: str


def owner_booking_email(business: Business, conv, slot: datetime, link: str | None,
                        event_link: str | None) -> dict:
    """Sent to the owner on every booking, so nobody has to open the calendar to find it (15 Nov)."""
    word = "consult" if business.kind == "law" else "showing"
    lead = conv.lead
    name = lead.get("name") or "New lead"
    when = format_slot(slot, business)
    lines = [f"{name} booked a {word}.", f"When: {when}"]
    if link:
        lines.append(f"Join by video: {link}")
    if event_link:
        lines.append(f"Calendar: {event_link}")
    if conv.hot:
        lines.append("Urgent: this lead meets the hot-lead rule.")
    lines += ["", f"Phone: {lead.get('phone') or '-'}", f"Email: {lead.get('email') or '-'}"]
    lines += [f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in lead.items()
              if k not in ("name", "phone", "email") and v]
    lines.append(f"Channel: {conv.channel}")
    return {"subject": f"New {word} booked: {name}, {when}", "body": "\n".join(lines),
            "html": booking_html(business, word, lead, conv.channel, when, link, event_link, conv.hot)}


def create_app(store: Store, decider: Decider, businesses: dict[str, Business]) -> FastAPI:
    app = FastAPI(title="Lead responder brain")
    answered_at: dict[int, float] = {}  # run id -> when /inbound answered; times n8n's calendar step

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/inbound", response_model=Outbound)
    def inbound(message: Inbound) -> Outbound:
        try:
            out = handle_inbound(message, store, decider, businesses, datetime.now(timezone.utc))
        except UnknownBusiness:
            raise HTTPException(status_code=404, detail=f"unknown business_id {message.business_id!r}")
        if out.action == "book":
            answered_at[out.run_id] = time.monotonic()
        return out

    @app.post("/booking-failed")
    def booking_failed(f: BookingFailed) -> dict:
        """A calendar error is uncertain: keep the claim and give the owner the lead.

        n8n calls this only on its chat calendar error output. Releasing the claim
        could duplicate an event that Google created before a network timeout.
        """
        try:
            conv = store.get_conversation(f.conversation_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="unknown conversation")
        if conv.channel != "chat" or not conv.booking_pending:
            raise HTTPException(status_code=409, detail="no pending chat booking")
        business = businesses[conv.business_id]
        if conv.stage == "booked" and conv.booked_slot:
            slot = datetime.fromisoformat(conv.booked_slot)
            return {"reply_text": confirmation_text(business, slot, conv.meeting_link),
                    "ui": {"booked": {"label": format_slot(slot, business), "meet_link": conv.meeting_link}},
                    "alert_owner": False, "run_id": f.run_id}
        now = datetime.now(timezone.utc)
        store.add_message(conv.id, "agent", BOOKING_UNCONFIRMED, now)
        store.add_step(f.run_id, "Calendar booking unconfirmed", "Owner must check the calendar before retrying", 0, False)
        store.mark_owner_emailed(conv.id, now)
        return {"reply_text": BOOKING_UNCONFIRMED, "ui": {"booking_failed": True},
                "alert_owner": True, "run_id": f.run_id,
                "owner_alert_email": owner_alert_email(
                    business, conv.lead,
                    "Calendar booking is unconfirmed — check the calendar before contacting this lead",
                    BOOKING_UNCONFIRMED, f.run_id, conv.hot)}

    @app.post("/booked")
    def booked(b: Booked) -> dict:
        try:
            conv = store.get_conversation(b.conversation_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="unknown conversation")
        business = businesses[conv.business_id]
        link = b.meet_link if business.video_meeting else None
        store.update_conversation(b.conversation_id, stage="booked", booked_slot=b.slot, meeting_link=link,
                                  event_id=b.event_id or None,
                                  booked_at=datetime.now(timezone.utc).isoformat())
        if b.run_id is not None:
            started = answered_at.pop(b.run_id, None)
            ms = b.ms or (round((time.monotonic() - started) * 1000) if started else 0)
            store.add_step(b.run_id, "Adds it to Google Calendar", f"event {b.event_id}", ms, True)
        # Written here, after the event exists, so it can carry the Meet link. n8n sends this text.
        slot = datetime.fromisoformat(b.slot)
        return {"ok": True, "reply_text": confirmation_text(business, slot, link),
                "ui": {"booked": {"label": format_slot(slot, business), "meet_link": link}} if conv.channel == "chat" else None,
                "owner_email": owner_booking_email(business, store.get_conversation(b.conversation_id), slot, link,
                                                   b.event_link)}

    @app.get("/reminders/due")
    def reminders_due(business_id: str, now: datetime | None = None) -> list[Reminder]:
        """n8n polls this every 15 minutes. `now` is for tests and manual checks only."""
        if business_id not in businesses:
            raise HTTPException(status_code=404, detail="unknown business")
        return due_reminders(store, businesses, business_id, now or datetime.now(timezone.utc))

    @app.post("/conversations/{conversation_id}/booking")
    def booking_changed(conversation_id: int, c: BookingChange) -> dict:
        """n8n found the calendar event moved or cancelled; reminders follow the calendar, not the old time."""
        try:
            store.get_conversation(conversation_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="unknown conversation")
        if c.cancelled:
            store.update_conversation(conversation_id, stage="cancelled")
        elif c.slot:
            store.update_conversation(conversation_id, booked_slot=c.slot)
        return {"ok": True}

    @app.post("/reminders/sent")
    def reminders_sent(r: ReminderSent) -> dict:
        store.mark_reminder_sent(r.conversation_id, r.kind, r.slot, datetime.now(timezone.utc))
        return {"ok": True}

    @app.get("/followups/due")
    def followups_due(business_id: str, now: datetime | None = None) -> list[Followup]:
        """n8n polls this every 15 minutes: leads quiet for an hour, not booked, owner not yet emailed."""
        if business_id not in businesses:
            raise HTTPException(status_code=404, detail="unknown business")
        return due_followups(store, businesses, business_id, now or datetime.now(timezone.utc))

    @app.post("/followups/sent")
    def followups_sent(f: FollowupSent) -> dict:
        store.mark_owner_emailed(f.conversation_id, datetime.now(timezone.utc))
        return {"ok": True}

    @app.post("/conversations/{conversation_id}/links")
    def links(conversation_id: int, links: dict[str, str], run_id: int | None = None,
              step: str | None = None, ms: int = 0) -> dict:
        """Saves record ids from Clio or Buildium; with run_id and step, also logs that step."""
        try:
            store.set_links(conversation_id, links)
        except KeyError:
            raise HTTPException(status_code=404, detail="unknown conversation")
        if run_id is not None and step:
            store.add_step(run_id, step, ", ".join(f"{k} {v}" for k, v in links.items()), ms, True)
        return {"ok": True}

    @app.post("/runs/{run_id}/steps")
    def add_step(run_id: int, step: Step) -> dict:
        """n8n adds its own steps (calendar, Clio, Buildium) to the run log the portfolio page shows."""
        store.add_step(run_id, step.name, step.detail, step.ms, step.ok)
        return {"ok": True}

    @app.get("/runs/{run_id}")
    def run(run_id: int) -> list[dict]:
        return store.get_run(run_id)

    return app


def app_from_env() -> FastAPI:
    """Used by uvicorn in Docker: `uvicorn brain.api:app_from_env --factory`."""
    from brain.decide import GeminiDecider

    db = Path(os.environ.get("BRAIN_DB", ROOT / "data" / "brain.db"))
    db.parent.mkdir(parents=True, exist_ok=True)
    model = os.environ.get("GEMINI_MODEL")  # optional; free-tier quota is per model
    decider = GeminiDecider(model=model) if model else GeminiDecider()
    if os.environ.get("BRAIN_DECIDER") == "scripted":  # test-only: n8n plumbing without Gemini
        from brain.decide import ScriptedDecider
        decider = ScriptedDecider()
    return create_app(Store(db), decider, load_all(ROOT / "business"))
