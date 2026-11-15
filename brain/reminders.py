"""Which booking reminders are due, and their text. Written by code, never by the AI.

WhatsApp allows free text only for 24 hours after the lead's last message, and we send no
templates (his decision, 15 Nov 2026). So on WhatsApp a reminder goes out only inside that
window; when the window would shut before any normal reminder, one "window" reminder goes
out just before it does. Email reminders have no window.
"""

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from brain.business import Business
from brain.slots import format_slot
from brain.store import Conversation, Store

WINDOW = timedelta(hours=24)
HOUR = timedelta(hours=1)


class Reminder(BaseModel):
    conversation_id: int
    kind: Literal["24h", "1h", "window"]
    slot: str
    channel: str
    to: str
    when_text: str
    business_name: str
    booking_word: str
    link: str | None
    text: str
    event_id: str | None = None  # n8n checks the event before sending


def _address(conv: Conversation) -> str | None:
    if conv.channel == "whatsapp":
        return conv.sender.lstrip("+")
    email = conv.lead.get("email") or (conv.sender if "@" in conv.sender else None)
    return email or None


def _when(kind: str, slot: datetime, now: datetime, business: Business) -> str:
    full = format_slot(slot, business)  # "Mon 16 Nov, 11:00 AM (New York time)"
    clock = full.split(", ", 1)[1]
    if kind == "1h":
        minutes = round((slot - now).total_seconds() / 60)
        return f"in one hour, at {clock}" if minutes >= 45 else f"in {minutes} minutes, at {clock}"
    if kind == "24h":
        tz = slot.tzinfo
        days = (slot.astimezone(tz).date() - now.astimezone(tz).date()).days
        return f"{'today' if days == 0 else 'tomorrow'}, {full}"
    return f"on {full}"


def _kind(conv: Conversation, slot: datetime, booked_at: datetime, last_in: datetime | None,
          sent: dict[str, datetime], now: datetime) -> str | None:
    if now >= slot:
        return None
    window_end = last_in + WINDOW if conv.channel == "whatsapp" and last_in else None
    open_ = conv.channel != "whatsapp" or bool(window_end and now < window_end)  # email has no window
    if slot - HOUR <= now and booked_at <= slot - 2 * HOUR and "1h" not in sent and open_:
        return "1h"
    if slot - WINDOW <= now < slot - HOUR and booked_at <= slot - WINDOW and "24h" not in sent and open_:
        return "24h"
    if (conv.channel == "whatsapp" and window_end and window_end - HOUR <= now < window_end
            and now < slot - HOUR and window_end <= slot - HOUR
            and not any(at > last_in for at in sent.values())):
        return "window"
    return None


def due_reminders(store: Store, businesses: dict[str, Business], business_id: str,
                  now: datetime) -> list[Reminder]:
    business = businesses[business_id]
    word = "consult" if business.kind == "law" else "showing"
    out = []
    for conv in store.booked_conversations(business_id):
        to = _address(conv)
        if not conv.booked_slot or not conv.booked_at or not to:
            continue
        slot = datetime.fromisoformat(conv.booked_slot)
        sent = store.reminders_sent(conv.id, conv.booked_slot)
        kind = _kind(conv, slot, datetime.fromisoformat(conv.booked_at), store.last_inbound_at(conv.id), sent, now)
        if not kind:
            continue
        when = _when(kind, slot, now, business)
        lines = [f"Reminder: your {word} with {business.name} is {when}."]
        if conv.meeting_link:
            lines.append(f"Join by video: {conv.meeting_link}")
        lines.append("If you need to change it, reply to this message.")
        out.append(Reminder(conversation_id=conv.id, kind=kind, slot=conv.booked_slot, channel=conv.channel, to=to,
                            when_text=when, business_name=business.name, booking_word=word,
                            link=conv.meeting_link, text="\n".join(lines), event_id=conv.event_id))
    return out
