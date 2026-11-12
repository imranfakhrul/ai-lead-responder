"""The brain's HTTP API. n8n calls POST /inbound once per message and does what the answer says."""

import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from brain.business import Business, load_all
from brain.decide import Decider
from brain.flow import Inbound, Outbound, UnknownBusiness, handle_inbound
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


def create_app(store: Store, decider: Decider, businesses: dict[str, Business]) -> FastAPI:
    app = FastAPI(title="Lead responder brain")

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/inbound", response_model=Outbound)
    def inbound(message: Inbound) -> Outbound:
        try:
            return handle_inbound(message, store, decider, businesses, datetime.now(timezone.utc))
        except UnknownBusiness:
            raise HTTPException(status_code=404, detail=f"unknown business_id {message.business_id!r}")

    @app.post("/booked")
    def booked(b: Booked) -> dict:
        try:
            store.get_conversation(b.conversation_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="unknown conversation")
        store.update_conversation(b.conversation_id, stage="booked", booked_slot=b.slot)
        return {"ok": True}

    @app.post("/conversations/{conversation_id}/links")
    def links(conversation_id: int, links: dict[str, str]) -> dict:
        try:
            store.set_links(conversation_id, links)
        except KeyError:
            raise HTTPException(status_code=404, detail="unknown conversation")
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
    decider = GeminiDecider()
    if os.environ.get("BRAIN_DECIDER") == "scripted":  # test-only: n8n plumbing without Gemini
        from brain.decide import ScriptedDecider
        decider = ScriptedDecider()
    return create_app(Store(db), decider, load_all(ROOT / "business"))
