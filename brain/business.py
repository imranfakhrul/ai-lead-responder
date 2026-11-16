"""One business = one YAML file. The brain reads everything it knows about a firm from here."""

from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import re

import yaml
from pydantic import BaseModel, field_validator

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class Service(BaseModel):
    name: str
    price_from: int  # USD
    price_note: str = ""


class FaqItem(BaseModel):
    q: str
    a: str


class Business(BaseModel):
    id: str
    kind: Literal["law", "property"]
    connector: Literal["clio", "buildium"]
    name: str
    timezone: str
    hours: dict[Weekday, tuple[str, str]]  # a missing day means closed
    slot_minutes: int
    min_notice_hours: int
    services: list[Service] = []
    faq: list[FaqItem] = []
    qualifying: list[str]
    never: list[str]
    hot_rule: str
    off_topic_reply: str  # sent, word for word, to spam or an unrelated message (once in a row)
    handoff_reply: str  # code-written acknowledgement when a person must answer
    video_meeting: bool = False  # True: n8n adds a Meet link and the confirmation carries it

    brand_color: str = "#1F3A5F"  # accent colour of this business's emails, #RRGGBB

    @field_validator("brand_color")
    @classmethod
    def _hex_colour(cls, v: str) -> str:
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
            raise ValueError(f"brand_color {v!r} is not #RRGGBB")
        return v

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, v: str) -> str:
        ZoneInfo(v)  # raises for an unknown zone
        return v

    @field_validator("hours")
    @classmethod
    def _open_before_close(cls, v: dict) -> dict:
        for day, (start, end) in v.items():
            if time.fromisoformat(start) >= time.fromisoformat(end):
                raise ValueError(f"{day}: opening {start} is not before closing {end}")
        return v

    def allowed_amounts(self, catalog: list[dict] | None = None) -> set[int]:
        """Every money amount the agent may say: fixed service prices plus live listing rents."""
        amounts = {s.price_from for s in self.services}
        amounts |= {int(item["rent"]) for item in (catalog or []) if "rent" in item}
        return amounts


def load_business(path: Path) -> Business:
    return Business.model_validate(yaml.safe_load(Path(path).read_text()))


def load_all(directory: Path) -> dict[str, Business]:
    businesses = [load_business(p) for p in sorted(Path(directory).glob("*.yaml"))]
    return {b.id: b for b in businesses}
