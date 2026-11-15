"""Renders the four emails for both demo businesses with invented data, as HTML files to open in a browser.

Usage: uv run python scripts/preview_emails.py [output-dir]
Sends nothing and touches no service.
"""

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain.api import owner_booking_email  # noqa: E402
from brain.business import load_all  # noqa: E402
from brain.emails import followup_html, reminder_html  # noqa: E402
from brain.flow import owner_alert_email  # noqa: E402
from brain.reminders import _headline  # noqa: E402
from brain.slots import format_slot  # noqa: E402

DEFAULT_OUT = Path("/private/tmp/claude-501/-Users-imran-projects-career-companion/"
                   "204e2148-d057-4228-b8d3-e3df98beadb2/scratchpad/email-previews")
NY = ZoneInfo("America/New_York")
SLOT = datetime(2026, 11, 16, 10, 0, tzinfo=NY)  # Mon 16 Nov, 10:00 AM New York
MEET = "https://meet.google.com/abc-defg-hij"
EVENT = "https://www.google.com/calendar/event?eid=abc123"


class Conv:
    def __init__(self, lead, channel, hot):
        self.lead, self.channel, self.hot = lead, channel, hot


CASES = {
    "harbor-point-law": dict(
        lead={"name": "Priya Sharma", "phone": "+919876543210", "email": "priya.sharma@example.com",
              "visa_matter": "H-1B transfer", "country": "India", "sponsor": "Brightline Software",
              "deadline": "Current H-1B ends in three weeks"},
        meet=MEET, hot=True,
        chat=[("lead", "Hi, I need to transfer my H-1B to a new employer. My current one ends in three weeks."),
              ("agent", "Thanks for reaching out. Which country are you in, and who is the new sponsor?"),
              ("lead", "I'm in India right now.\nNew employer is Brightline Software."),
              ("agent", "Thanks, that's everything the team needs before a call.")],
        summary="H-1B transfer to Brightline Software; current status ends in three weeks."),
    "maple-street-pm": dict(
        lead={"name": "Marcus Lee", "phone": "+12125550148", "email": "marcus.lee@example.com",
              "listing": "2-bedroom at 14 Elm Court", "move_in": "1 January", "pets": "One small dog"},
        meet=None, hot=False,
        chat=[("lead", "Is the 2 bedroom on Elm Court still available?"),
              ("agent", "Yes it is. When would you like to move in?"),
              ("lead", "Around 1 January. I have a small dog, is that okay?")],
        summary="Asking about the Elm Court 2-bedroom; has a dog; move-in 1 January."),
}


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    out.mkdir(parents=True, exist_ok=True)
    businesses = load_all(ROOT / "business")
    for bid, c in CASES.items():
        b = businesses[bid]
        word = "consult" if b.kind == "law" else "showing"
        when = format_slot(SLOT, b)
        pages = {
            "1-booking": owner_booking_email(b, Conv(c["lead"], "whatsapp", c["hot"]), SLOT, c["meet"], EVENT)["html"],
            "2-did-not-book": followup_html(b, c["lead"], "whatsapp", c["hot"], c["chat"]),
            "3-reminder": reminder_html(b, word, _headline(word, f"tomorrow, {when}"), when, c["meet"],
                                        f"Reminder: your {word} with {b.name} is tomorrow, {when}. "
                                        "If you need to change it, reply to this message."),
            "4-alert": owner_alert_email(b, c["lead"], c["summary"], "You're booked for " + when + ".", 42, c["hot"])["html"],
        }
        for name, page in pages.items():
            path = out / f"{bid}-{name}.html"
            path.write_text(page)
            print(path)


if __name__ == "__main__":
    main()
