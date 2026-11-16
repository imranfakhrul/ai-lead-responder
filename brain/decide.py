"""The AI decision: one Gemini call per inbound message, returning checked fields (not free text)."""

from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from google import genai
from google.genai import types
from pydantic import BaseModel

from brain.business import Business
from brain.slots import format_slot
from brain.store import Conversation

MODEL = "gemini-3.8-flash"  # checked on Google's model page, 12 Nov 2026
TIMEOUT_MS = 20_000  # two retries still fit inside the 60-second reply rule
# Free tier (Google's 429 message, 12 Nov): 5 requests a minute, 20 a day, per project and model.
# Every retry counts against that, so: one retry only, and never on 429 (retrying a quota error burns more quota).
RETRY = types.HttpRetryOptions(attempts=2, http_status_codes=[408, 500, 502, 503, 504])
_OK_FINISH = {"STOP"}
_PROMPT = (Path(__file__).parent / "prompt.md").read_text()


class LeadFact(BaseModel):
    field: str
    value: str


class Decision(BaseModel):
    intent: Literal["enquiry", "answer", "slot_choice", "question", "off_topic", "spam"]
    lead_updates: list[LeadFact]
    missing: list[str]
    hot: bool
    needs_person: bool = False
    chosen_slot: int | None
    reply: str
    summary: str


class DecisionError(Exception):
    """The AI gave no usable decision. The flow answers with a holding reply and alerts the owner."""


class Decider(Protocol):
    def decide(self, business: Business, conv: Conversation,
               catalog: list[dict] | None = None) -> Decision: ...


def _lines(items: list[str]) -> str:
    return "\n".join(f"- {i}" for i in items) or "- (none)"


def build_system(business: Business, conv: Conversation, catalog: list[dict] | None) -> str:
    offered = [f"{n}. {format_slot(datetime.fromisoformat(s), business)}"
               for n, s in enumerate(conv.offered_slots, start=1)]
    listings = ""
    if catalog is not None:
        rows = [", ".join(f"{k}: {v}" for k, v in item.items()) for item in catalog]
        listings = "Live listings (the only units and rents you may mention):\n" + _lines(rows) + "\n"
    return _PROMPT.format(
        name=business.name,
        qualifying=", ".join(business.qualifying),
        never=_lines(business.never),
        timezone=business.timezone,
        hours=", ".join(f"{d} {o}-{c}" for d, (o, c) in business.hours.items()),
        services=_lines([f"{s.name}: ${s.price_from}. {s.price_note}" for s in business.services]),
        faq=_lines([f"Q: {f.q} A: {f.a}" for f in business.faq]),
        catalog=listings,
        known=_lines([f"{k}: {v}" for k, v in conv.lead.items()]),
        offered="\n".join(offered) or "(none yet)",
        hot_rule=business.hot_rule,
    )


def build_contents(conv: Conversation) -> list[types.Content]:
    """Conversation as Gemini turns. Consecutive messages from the same side are merged into one turn."""
    contents: list[types.Content] = []
    for role, text, _at in conv.messages:
        g_role = "user" if role == "lead" else "model"
        if contents and contents[-1].role == g_role:
            contents[-1].parts[0].text += "\n" + text
        else:
            contents.append(types.Content(role=g_role, parts=[types.Part(text=text)]))
    return contents


class GeminiDecider:
    def __init__(self, client: genai.Client | None = None, model: str = MODEL):
        self.client = client or genai.Client(
            http_options=types.HttpOptions(timeout=TIMEOUT_MS, retry_options=RETRY))
        self.model = model

    def decide(self, business: Business, conv: Conversation,
               catalog: list[dict] | None = None) -> Decision:
        config = types.GenerateContentConfig(
            system_instruction=build_system(business, conv, catalog),
            response_mime_type="application/json",
            response_schema=Decision,
            max_output_tokens=2000,
        )
        try:
            response = self.client.models.generate_content(
                model=self.model, contents=build_contents(conv), config=config)
        except Exception as exc:  # network, quota, server: all mean "no decision"
            raise DecisionError(f"Gemini call failed: {short_error(exc)}") from exc
        if not response.candidates:
            block = getattr(response.prompt_feedback, "block_reason", None)
            raise DecisionError(f"no answer from Gemini (blocked: {block})")
        finish = str(getattr(response.candidates[0].finish_reason, "name", response.candidates[0].finish_reason))
        if finish not in _OK_FINISH:
            raise DecisionError(f"Gemini stopped early: {finish}")
        if not isinstance(response.parsed, Decision):
            raise DecisionError("Gemini's answer did not match the Decision schema")
        return response.parsed


def short_error(exc: Exception) -> str:
    """First sentence of an API error, for the run log the portfolio page shows (the full JSON is noise)."""
    return str(exc).split(". {")[0].split("\n")[0][:160]


class ScriptedDecider:
    """Test-only stand-in for Gemini, switched on with BRAIN_DECIDER=scripted.

    It lets the n8n plumbing (calendar, Buildium, booking, emails) be tested without using the
    free tier's 20 requests a day. Never used unless that variable is set; replies say so.
    A digit 1-3 after times were offered picks that time; anything else is a complete enquiry.
    """

    def decide(self, business, conv, catalog=None) -> Decision:
        text = conv.messages[-1][1].strip() if conv.messages else ""
        if conv.offered_slots and text in {"1", "2", "3"}:
            return Decision(intent="slot_choice", lead_updates=[], missing=[], hot=False,
                            chosen_slot=int(text) - 1, reply="[test reply] Great.", summary="Test lead picked a time")
        return Decision(intent="enquiry", lead_updates=[], missing=[], hot=False, chosen_slot=None,
                        reply="[test reply — no AI used] Thanks for your enquiry.", summary="Test lead (scripted, no AI)")
