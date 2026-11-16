"""The one email about a lead who did not book (his decision, 15 Nov 2026).

Every lead gets at most one owner email: the booking email, an immediate alert when code promised
the lead a person (AI down, no free times, a booked lead writing again), or this follow-up, sent
an hour after the lead's last message when none of the others happened.
"""

from datetime import datetime, timedelta

from pydantic import BaseModel

from brain.business import Business
from brain.emails import followup_html
from brain.store import Store

QUIET = timedelta(hours=1)
SHOW_MESSAGES = 12  # the end of the conversation, enough to call back without opening anything


class Followup(BaseModel):
    conversation_id: int
    subject: str
    body: str
    html: str = ""


def due_followups(store: Store, businesses: dict[str, Business], business_id: str,
                  now: datetime) -> list[Followup]:
    business = businesses[business_id]
    out = []
    for conv in store.unemailed_open_conversations(business_id):
        last = store.last_inbound_at(conv.id)
        if last is None or now < last + QUIET:
            continue
        lead = conv.lead
        name = lead.get("name") or "A lead"
        contact = "Reach out to them yourself." if lead.get("email") or lead.get("phone") else "They left no contact details"
        lines = [f"{name} wrote but did not book. {contact}"]
        if conv.hot:
            lines.append("Urgent: this lead meets the hot-lead rule.")
        lines += ["", f"Phone: {lead.get('phone') or '-'}", f"Email: {lead.get('email') or '-'}"]
        lines += [f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in lead.items()
                  if k not in ("name", "phone", "email") and v]
        lines += [f"Channel: {'Website chat' if conv.channel == 'chat' else conv.channel}", "", "What was said:"]
        lines += [f"{'Lead' if role == 'lead' else 'Agent'}: {text}" for role, text, _ in conv.messages[-SHOW_MESSAGES:]]
        out.append(Followup(conversation_id=conv.id, subject=f"Lead did not book: {name} ({business.name})",
                            body="\n".join(lines),
                            html=followup_html(business, lead, conv.channel, conv.hot,
                                               [(role, text) for role, text, _ in conv.messages[-SHOW_MESSAGES:]])))
    return out
