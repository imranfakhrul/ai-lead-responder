"""SQLite store: which messages were seen, each conversation's state, and the timed run log."""

import json
import sqlite3
from threading import RLock
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

Stage = Literal["new", "qualifying", "slots_offered", "booked", "cancelled", "spam"]
NEW_CONVERSATION_AFTER = timedelta(days=7)
_UPDATABLE = {"stage", "lead", "offered_slots", "booked_slot", "hot", "meeting_link", "booked_at", "event_id", "email_asked", "booking_pending"}
_JSON_FIELDS = {"lead", "offered_slots"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_requests (conversation_id INTEGER NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chat_requests_conversation ON chat_requests (conversation_id);
CREATE TABLE IF NOT EXISTS seen (
    channel TEXT NOT NULL, message_id TEXT NOT NULL, PRIMARY KEY (channel, message_id));
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY, business_id TEXT NOT NULL, channel TEXT NOT NULL, sender TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'new', lead TEXT NOT NULL DEFAULT '{}',
    offered_slots TEXT NOT NULL DEFAULT '[]', booked_slot TEXT, hot INTEGER NOT NULL DEFAULT 0,
    last_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL, role TEXT NOT NULL,
    text TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, conversation_id INTEGER);
CREATE TABLE IF NOT EXISTS reminders_sent (
    conversation_id INTEGER NOT NULL, kind TEXT NOT NULL, slot TEXT NOT NULL, sent_at TEXT NOT NULL,
    PRIMARY KEY (conversation_id, kind, slot));
CREATE TABLE IF NOT EXISTS steps (
    id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, name TEXT NOT NULL, detail TEXT NOT NULL,
    ms INTEGER NOT NULL, ok INTEGER NOT NULL);
"""


@dataclass
class Conversation:
    id: int
    business_id: str
    channel: str
    sender: str
    stage: Stage = "new"
    lead: dict = field(default_factory=dict)
    offered_slots: list[str] = field(default_factory=list)
    booked_slot: str | None = None
    hot: bool = False
    links: dict = field(default_factory=dict)  # record ids in the business's software, e.g. buildium_task_id
    meeting_link: str | None = None  # the Meet link n8n got from Google Calendar
    booked_at: str | None = None  # when /booked ran (ISO); decides which reminders still make sense
    event_id: str | None = None  # the Google Calendar event; reminders check it was not moved or cancelled
    email_asked: bool = False
    booking_pending: bool = False
    messages: list[tuple[str, str, str]] = field(default_factory=list)  # (role, text, at ISO)


class Store:
    def __init__(self, db_path: Path):
        self._chat_lock = RLock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(conversations)")}
        if "links" not in cols:  # added in Task 8; older databases get the column here
            self.db.execute("ALTER TABLE conversations ADD COLUMN links TEXT NOT NULL DEFAULT '{}'")
            self.db.commit()
        for col in ("meeting_link", "booked_at", "event_id", "owner_emailed_at", "email_asked", "booking_pending"):  # additive migrations; chat flags added 16 Nov
            if col not in cols:
                self.db.execute(f"ALTER TABLE conversations ADD COLUMN {col} TEXT")
                if col == "owner_emailed_at":  # older leads count as handled: no flood of "did not book" emails
                    self.db.execute("UPDATE conversations SET owner_emailed_at = last_at")
                self.db.commit()

    def accept_chat_request(self, conversation_id: int, sender: str, now: datetime) -> bool:
        """The 60-request budget follows a conversation; the minute budget follows its sender.

        Contact/book requests count too. The lock keeps simultaneous browser requests
        from both passing the last available place in the minute budget.
        """
        with self._chat_lock:
            total = self.db.execute("SELECT COUNT(*) FROM chat_requests WHERE conversation_id=?",
                                    (conversation_id,)).fetchone()[0]
            rows = self.db.execute(
                "SELECT r.at FROM chat_requests r JOIN conversations c ON c.id=r.conversation_id "
                "WHERE c.channel='chat' AND c.sender=?", (sender,)).fetchall()
            recent = sum(datetime.fromisoformat(r["at"]) > now - timedelta(minutes=1) for r in rows)
            if total >= 60 or recent >= 10:
                return False
            self.db.execute("INSERT INTO chat_requests (conversation_id, at) VALUES (?, ?)",
                            (conversation_id, now.isoformat()))
            self.db.commit()
            return True

    def claim_chat_booking(self, conversation_id: int) -> bool:
        """Reserve the calendar request once, including while n8n is creating its event.

        A failed/uncertain calendar request stays pending for manual review: retrying
        blindly could create a second real event after a network timeout.
        """
        with self._chat_lock:
            claimed = self.db.execute(
                "UPDATE conversations SET booking_pending='yes' "
                "WHERE id=? AND booking_pending IS NULL AND stage != 'booked'", (conversation_id,)).rowcount
            self.db.commit()
            return claimed == 1

    def seen_message(self, channel: str, message_id: str) -> bool:
        """Records the message id. True if it had been recorded before (a duplicate delivery)."""
        cur = self.db.execute(
            "INSERT OR IGNORE INTO seen (channel, message_id) VALUES (?, ?)", (channel, message_id))
        self.db.commit()
        return cur.rowcount == 0

    def get_or_create_conversation(self, business_id: str, channel: str, sender: str,
                                   now: datetime) -> Conversation:
        row = self.db.execute(
            "SELECT id, last_at FROM conversations WHERE business_id=? AND channel=? AND sender=? "
            "ORDER BY id DESC LIMIT 1", (business_id, channel, sender)).fetchone()
        if row and now - datetime.fromisoformat(row["last_at"]) <= NEW_CONVERSATION_AFTER:
            return self.get_conversation(row["id"])
        cur = self.db.execute(
            "INSERT INTO conversations (business_id, channel, sender, last_at) VALUES (?, ?, ?, ?)",
            (business_id, channel, sender, now.isoformat()))
        self.db.commit()
        return self.get_conversation(cur.lastrowid)

    def get_conversation(self, conversation_id: int) -> Conversation:
        r = self.db.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        if r is None:
            raise KeyError(conversation_id)
        msgs = self.db.execute(
            "SELECT role, text, at FROM messages WHERE conversation_id=? ORDER BY id",
            (conversation_id,)).fetchall()
        return Conversation(
            id=r["id"], business_id=r["business_id"], channel=r["channel"], sender=r["sender"],
            stage=r["stage"], lead=json.loads(r["lead"]), offered_slots=json.loads(r["offered_slots"]),
            booked_slot=r["booked_slot"], hot=bool(r["hot"]), links=json.loads(r["links"]),
            meeting_link=r["meeting_link"], booked_at=r["booked_at"], event_id=r["event_id"],
            email_asked=bool(r["email_asked"]), booking_pending=bool(r["booking_pending"]),
            messages=[(m["role"], m["text"], m["at"]) for m in msgs])

    def booked_conversations(self, business_id: str) -> list[Conversation]:
        rows = self.db.execute("SELECT id FROM conversations WHERE business_id=? AND stage='booked'",
                               (business_id,)).fetchall()
        return [self.get_conversation(r["id"]) for r in rows]

    def unemailed_open_conversations(self, business_id: str) -> list[Conversation]:
        """Not booked, cancelled or spam, and the owner has had no email about this lead yet."""
        rows = self.db.execute(
            "SELECT id FROM conversations WHERE business_id=? AND stage NOT IN ('booked', 'cancelled', 'spam') "
            "AND owner_emailed_at IS NULL", (business_id,)).fetchall()
        return [self.get_conversation(r["id"]) for r in rows]

    def mark_owner_emailed(self, conversation_id: int, at: datetime) -> None:
        """One email per lead (15 Nov): set when the flow alerts the owner or the follow-up goes out."""
        self.db.execute("UPDATE conversations SET owner_emailed_at=? WHERE id=? AND owner_emailed_at IS NULL",
                        (at.isoformat(), conversation_id))
        self.db.commit()

    def last_inbound_at(self, conversation_id: int) -> datetime | None:
        """When the lead last wrote. WhatsApp allows free text for 24 hours after this."""
        r = self.db.execute("SELECT MAX(at) AS at FROM messages WHERE conversation_id=? AND role='lead'",
                            (conversation_id,)).fetchone()
        return datetime.fromisoformat(r["at"]) if r["at"] else None

    def mark_reminder_sent(self, conversation_id: int, kind: str, slot: str, at: datetime) -> None:
        self.db.execute("INSERT OR IGNORE INTO reminders_sent (conversation_id, kind, slot, sent_at) VALUES (?, ?, ?, ?)",
                        (conversation_id, kind, slot, at.isoformat()))
        self.db.commit()

    def reminders_sent(self, conversation_id: int, slot: str) -> dict[str, datetime]:
        """kind -> when it was sent, for this booked time."""
        rows = self.db.execute("SELECT kind, sent_at FROM reminders_sent WHERE conversation_id=? AND slot=?",
                               (conversation_id, slot)).fetchall()
        return {r["kind"]: datetime.fromisoformat(r["sent_at"]) for r in rows}

    def add_message(self, conversation_id: int, role: Literal["lead", "agent"], text: str,
                    at: datetime) -> None:
        self.db.execute("INSERT INTO messages (conversation_id, role, text, at) VALUES (?, ?, ?, ?)",
                        (conversation_id, role, text, at.isoformat()))
        self.db.execute("UPDATE conversations SET last_at=? WHERE id=?", (at.isoformat(), conversation_id))
        self.db.commit()

    def update_conversation(self, conversation_id: int, **fields) -> None:
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise ValueError(f"cannot update {sorted(unknown)}")
        for name, value in fields.items():
            if name in _JSON_FIELDS:
                value = json.dumps(value)
            elif name == "hot":
                value = int(value)
            self.db.execute(f"UPDATE conversations SET {name}=? WHERE id=?", (value, conversation_id))
        self.db.commit()

    def set_links(self, conversation_id: int, links: dict) -> None:
        """Merges record ids from the business's software into the conversation."""
        merged = {**self.get_conversation(conversation_id).links, **links}
        self.db.execute("UPDATE conversations SET links=? WHERE id=?", (json.dumps(merged), conversation_id))
        self.db.commit()

    # --- run log storage (used by brain.runlog) ---
    def new_run(self, conversation_id: int | None) -> int:
        cur = self.db.execute("INSERT INTO runs (conversation_id) VALUES (?)", (conversation_id,))
        self.db.commit()
        return cur.lastrowid

    def set_run_conversation(self, run_id: int, conversation_id: int) -> None:
        self.db.execute("UPDATE runs SET conversation_id=? WHERE id=?", (conversation_id, run_id))
        self.db.commit()

    def add_step(self, run_id: int, name: str, detail: str, ms: int, ok: bool) -> None:
        self.db.execute("INSERT INTO steps (run_id, name, detail, ms, ok) VALUES (?, ?, ?, ?, ?)",
                        (run_id, name, detail, ms, int(ok)))
        self.db.commit()

    def get_run(self, run_id: int) -> list[dict]:
        rows = self.db.execute(
            "SELECT name, detail, ms, ok FROM steps WHERE run_id=? ORDER BY id", (run_id,)).fetchall()
        return [{"name": r["name"], "detail": r["detail"], "ms": r["ms"], "ok": bool(r["ok"])} for r in rows]

    def runs_for(self, conversation_id: int) -> list[int]:
        rows = self.db.execute("SELECT id FROM runs WHERE conversation_id=? ORDER BY id",
                               (conversation_id,)).fetchall()
        return [r["id"] for r in rows]
