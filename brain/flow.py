"""Handles one inbound message from start to finish and tells n8n what to do next."""

from datetime import datetime, timedelta
import re
from typing import Literal

from pydantic import BaseModel

from brain.business import Business
from brain.decide import Decider
from brain.emails import alert_html
from brain.guard import guard_prices, mentions_times, promises_follow_up
from brain.runlog import RunLog
from brain.slots import format_slot, free_slots, overlaps
from brain.store import Store

BOOKING_UNCONFIRMED = "We couldn't confirm that time. Someone from the firm will email you shortly."

CHAT_LIMIT = "This chat has reached its message limit. Please try again later or contact the team directly."

RUN_LOG_URL = "http://localhost:8100/runs/"  # the demo brain; n8n and the owner reach it here
HOLDING_ERROR = "Thanks for your message — we'll get back to you within the hour."
NO_SLOTS = "The team will contact you shortly with times that work."
SLOT_TAKEN = "That time was just taken — here are the next three."
SLOT_GONE = "That time is no longer available — here are the next three."
# Used instead of the AI's text when that text names its own times: only the
# calendar may offer times (seen live on 13 Nov 2026).
OFFER_LEAD_IN = "Thanks, that's everything the team needs before a call."


def confirmation_text(business: Business, slot: datetime, link: str | None = None) -> str:
    """The booking confirmation, written by code. Nothing else is sent after it, so it promises nothing more."""
    lines = [f"You're booked: {format_slot(slot, business)}."]
    if link and business.video_meeting:
        lines.append(f"Join by video: {link}")
    lines.append("This message is your confirmation.")
    return "\n".join(lines)


def owner_alert_email(business: Business, lead: dict, summary: str, last_reply: str | None, run_id: int,
                      hot: bool) -> dict:
    """Sent at once when code promised the lead a person. Built here so it is tested, not an n8n expression."""
    run_url = f"{RUN_LOG_URL}{run_id}"
    lines = [summary, "", f"Name: {lead.get('name') or '-'}", f"Email: {lead.get('email') or '-'}",
             f"Phone: {lead.get('phone') or '-'}", f"Last reply sent: {last_reply or '-'}", f"Run log: {run_url}"]
    subject = ("Urgent: lead needs a reply" if hot else "Lead needs a reply") + f" — {business.name}"
    return {"subject": subject, "body": "\n".join(lines),
            "html": alert_html(business, summary, lead, last_reply or "", run_url, hot)}


class Inbound(BaseModel):
    channel: Literal["form", "email", "whatsapp", "chat"]
    kind: Literal["message", "contact", "book"] = "message"
    slot_index: int | None = None
    honeypot: str = ""
    message_id: str
    sender: str  # email address or E.164 phone
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    text: str
    received_at: datetime
    business_id: str
    busy: list[tuple[datetime, datetime]] = []  # from the calendar's free/busy, next 14 days
    catalog: list[dict] = []  # live listings, property businesses only


class Outbound(BaseModel):
    ui: dict | None = None
    action: Literal["reply", "offer_slots", "book", "ignore", "holding_reply"]
    reply_text: str | None = None
    slot_to_book: datetime | None = None
    slot_end: datetime | None = None
    hot: bool = False
    alert_owner: bool = False
    lead: dict = {}
    summary: str = ""
    conversation_id: int | None = None
    run_id: int
    business_id: str = ""
    is_new: bool = False  # first message of this conversation: connectors create the lead record
    links: dict = {}  # record ids already created in the business's software
    owner_alert_email: dict | None = None  # subject, body, html: set when alert_owner is true


class UnknownBusiness(KeyError):
    pass


def _contact_facts(inbound: Inbound) -> dict:
    facts = {"name": inbound.name, "email": inbound.email, "phone": inbound.phone}
    if inbound.channel == "whatsapp" and not inbound.phone:
        facts["phone"] = inbound.sender
    if inbound.channel == "email" and not inbound.email:
        facts["email"] = inbound.sender
    return {k: v for k, v in facts.items() if v}


def _slot_list(slots: list[datetime], business: Business) -> str:
    numbered = "\n".join(f"{n}. {format_slot(s, business)}" for n, s in enumerate(slots, start=1))
    return f"{numbered}\nReply 1, 2 or 3."


def handle_inbound(inbound: Inbound, store: Store, decider: Decider,
                   businesses: dict[str, Business], now: datetime) -> Outbound:
    business = businesses.get(inbound.business_id)
    if business is None:
        raise UnknownBusiness(inbound.business_id)
    booking_word = "consult" if business.kind == "law" else "showing"
    log = RunLog(store)
    run = log.start()

    with log.step(run, "Message received", inbound.channel):
        duplicate = store.seen_message(inbound.channel, inbound.message_id)
    if duplicate:
        return Outbound(action="ignore", run_id=run, business_id=business.id)

    if inbound.channel == "chat" and inbound.honeypot:
        return Outbound(action="ignore", run_id=run, business_id=business.id)

    conv = store.get_or_create_conversation(business.id, inbound.channel, inbound.sender, inbound.received_at)
    store.set_run_conversation(run, conv.id)
    if inbound.channel == "chat":
        if len(inbound.text) > 1000 or not store.accept_chat_request(conv.id, inbound.sender, now):
            return Outbound(action="reply", reply_text=CHAT_LIMIT, conversation_id=conv.id,
                            run_id=run, business_id=business.id)
    if inbound.kind == "message" or inbound.channel != "chat":
        store.add_message(conv.id, "lead", inbound.text, inbound.received_at)
    lead = {**conv.lead, **(_contact_facts(inbound) if inbound.channel != "chat" else {})}
    store.update_conversation(conv.id, lead=lead)
    conv = store.get_conversation(conv.id)
    is_new = sum(1 for role, _, _ in conv.messages if role == "lead") == 1

    def finish(action, reply_text=None, *, hot=False, alert=False, summary="", slot=None, ui=None) -> Outbound:
        if reply_text:
            store.add_message(conv.id, "agent", reply_text, now)
        if alert:  # n8n emails the owner now; that is this lead's one email, so no follow-up later
            store.mark_owner_emailed(conv.id, now)
        latest = store.get_conversation(conv.id)
        # What the lead is sent is this run's reply: an alert never comes with a booking (that path has its own email).
        alert_email = owner_alert_email(business, latest.lead, summary, reply_text, run, hot) if alert else None
        return Outbound(action=action, reply_text=reply_text, slot_to_book=slot, ui=ui if inbound.channel == "chat" else None,
                        slot_end=slot + timedelta(minutes=business.slot_minutes) if slot else None,
                        hot=hot, alert_owner=alert, lead=latest.lead, summary=summary,
                        conversation_id=conv.id, run_id=run, business_id=business.id,
                        is_new=is_new, links=latest.links, owner_alert_email=alert_email)

    def email_ui(ui=None):
        ui = dict(ui or {})
        latest = store.get_conversation(conv.id)
        if inbound.channel == "chat" and not latest.email_asked and not latest.lead.get("email"):
            store.update_conversation(conv.id, email_asked="yes")
            ui["ask_email"] = True
        return ui or None

    def offered(slots, text, *, hot=False, summary=""):
        if inbound.channel == "chat":
            return finish("offer_slots", text, hot=hot, summary=summary,
                          ui=email_ui({"slots": [{"index": i, "label": format_slot(s, business)} for i, s in enumerate(slots)]}))
        return finish("offer_slots", f"{text}\n{_slot_list(slots, business)}", hot=hot, summary=summary)

    if inbound.channel == "chat" and inbound.kind in ("contact", "book"):
        valid_email = bool(inbound.email and re.fullmatch(r"[^\s<>\"'@,;]+@[^\s<>\"'@,;]+\.[^\s<>\"'@,;]+", inbound.email))
        if inbound.kind == "contact":
            if not valid_email:
                return finish("reply", "Please check your email address.")
            store.update_conversation(conv.id, lead={**lead, "email": inbound.email}, email_asked="yes")
            return finish("ignore")
        if conv.stage == "booked":
            return finish("reply", "Your booking is already confirmed.")
        if conv.booking_pending:
            return finish("reply", BOOKING_UNCONFIRMED, alert=True,
                          summary="Calendar booking is unconfirmed — check the calendar before contacting this lead",
                          ui={"booking_failed": True})
        valid_phone = not inbound.phone or bool(re.fullmatch(r"[+()\d .-]{7,30}", inbound.phone) and 7 <= len(re.sub(r"\D", "", inbound.phone)) <= 15)
        if not valid_email or not inbound.name or not inbound.name.strip() or not valid_phone or inbound.slot_index is None or not 0 <= inbound.slot_index < len(conv.offered_slots):
            return finish("reply", "Please check your name, email, phone and selected time.")
        lead.update(_contact_facts(inbound))
        store.update_conversation(conv.id, lead=lead)
        chosen = datetime.fromisoformat(conv.offered_slots[inbound.slot_index])
        end = chosen + timedelta(minutes=business.slot_minutes)
        gone = chosen < now + timedelta(hours=business.min_notice_hours)
        taken = any(overlaps((chosen, end), b) for b in inbound.busy)
        if not gone and not taken:
            # An atomic claim also prevents two concurrent Book clicks from creating events.
            if not store.claim_chat_booking(conv.id):
                return finish("reply", BOOKING_UNCONFIRMED, alert=True,
                              summary="Calendar booking is unconfirmed — check the calendar before contacting this lead",
                              ui={"booking_failed": True})
            return finish("book", hot=conv.hot, slot=chosen, summary="Website visitor booked a " + booking_word)
        slots = free_slots(business, inbound.busy, now)
        store.update_conversation(conv.id, offered_slots=[s.isoformat() for s in slots], stage="slots_offered")
        if not slots:
            return finish("reply", NO_SLOTS, alert=True)
        return offered(slots, SLOT_GONE if gone else SLOT_TAKEN, hot=conv.hot)

    try:
        with log.step(run, "Reads intent", "Gemini"):
            d = decider.decide(business, conv, inbound.catalog or None)
    except Exception:
        return finish("holding_reply", HOLDING_ERROR, alert=True, summary="AI unavailable — reply needed")

    lead.update({f.field: f.value for f in d.lead_updates})
    hot = d.hot or conv.hot
    store.update_conversation(conv.id, lead=lead, hot=hot)
    # Spam or an unrelated message: one fixed, polite line pointing back to the service (his decision,
    # 15 Nov). Never the AI's own answer to it. A second one in a row gets nothing, so a bot cannot loop.
    if d.intent in ("spam", "off_topic") and conv.stage != "booked":  # a booking is never undone by a stray message
        last_agent = next((t for role, t, _ in reversed(conv.messages) if role == "agent"), None)
        if conv.stage == "spam" and last_agent == business.off_topic_reply:
            return finish("ignore", summary="unrelated again")
        store.update_conversation(conv.id, stage="spam")
        return finish("reply", business.off_topic_reply, summary="unrelated message; pointed back to the service")

    # These replies belong to the business, never the model. Route before price checking:
    # the AI text is discarded here; ordinary replies still pass through the price guard.
    if conv.stage == "booked":
        with log.step(run, "Hands to a person", "booked conversation"):
            reply = business.handoff_reply
            if conv.booked_slot:
                slot = datetime.fromisoformat(conv.booked_slot)
                if slot > now:  # after the meeting, "you're booked" would be false
                    reply += f"\nYou're booked for {format_slot(slot, business)}."
        return finish("reply", reply, hot=hot, alert=True, summary=d.summary)

    if d.needs_person:
        with log.step(run, "Hands to a person", "question not answered by business facts"):
            reply = business.handoff_reply
        return finish("reply", reply, hot=hot, alert=True, summary=d.summary)

    with log.step(run, "Checks price", "price list and live listings"):
        reply, _changed = guard_prices(d.reply, business.allowed_amounts(inbound.catalog))

    # The lead picked one of the times already offered
    if inbound.channel != "chat" and d.intent == "slot_choice" and d.chosen_slot is not None and 0 <= d.chosen_slot < len(conv.offered_slots):
        chosen = datetime.fromisoformat(conv.offered_slots[d.chosen_slot])
        with log.step(run, f"Books the {booking_word}", format_slot(chosen, business)):
            end = chosen + timedelta(minutes=business.slot_minutes)
            taken = any(overlaps((chosen, end), b) for b in inbound.busy)
            # Offered times go stale: a conversation lives 7 days (seen 15 Nov: a past time got booked).
            gone = chosen < now + timedelta(hours=business.min_notice_hours)
        if not taken and not gone:
            return finish("book", confirmation_text(business, chosen), hot=hot, summary=d.summary, slot=chosen)
        slots = free_slots(business, inbound.busy, now)
        store.update_conversation(conv.id, offered_slots=[s.isoformat() for s in slots], stage="slots_offered")
        if not slots:
            return finish("reply", NO_SLOTS, hot=hot, alert=True, summary=d.summary)
        lead_in = SLOT_GONE if gone else SLOT_TAKEN
        return offered(slots, lead_in, hot=hot, summary=d.summary)

    # Everything needed is known and no times are out yet
    if not d.missing and conv.stage not in ("slots_offered", "booked"):
        with log.step(run, "Offers times", f"{booking_word}, {business.timezone}"):
            slots = free_slots(business, inbound.busy, now)
        if not slots:
            return finish("reply", f"{reply}\n{NO_SLOTS}", hot=hot, alert=True, summary=d.summary)
        store.update_conversation(conv.id, offered_slots=[s.isoformat() for s in slots], stage="slots_offered")
        if mentions_times(reply):
            with log.step(run, "Checks times", "AI wrote its own times; replaced"):
                reply = OFFER_LEAD_IN
        elif promises_follow_up(reply):  # the times below are the booking; nobody follows up
            with log.step(run, "Checks promises", "AI promised a follow-up; replaced"):
                reply = OFFER_LEAD_IN
        return offered(slots, f"{reply}\nHere are three times for a {booking_word}:", hot=hot, summary=d.summary)

    if conv.stage in ("new", "spam"):  # a real question after a redirect is a lead again
        store.update_conversation(conv.id, stage="qualifying")
    return finish("reply", reply, hot=hot, summary=d.summary, ui=email_ui() if inbound.channel == "chat" else None)
