"""Finds free call or showing slots in the business's own time zone."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from brain.business import Business

SEARCH_DAYS = 14
STEP = timedelta(minutes=30)  # slots start on the hour or half hour
_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

Interval = tuple[datetime, datetime]


def overlaps(a: Interval, b: Interval) -> bool:
    """True when two intervals share time. Touching edges (one ends as the other starts) do not."""
    return a[0] < b[1] and b[0] < a[1]


def free_slots(business: Business, busy: list[Interval], now: datetime, n: int = 3) -> list[datetime]:
    if now.tzinfo is None:
        raise ValueError("now must carry a time zone")
    tz = ZoneInfo(business.timezone)
    length = timedelta(minutes=business.slot_minutes)
    earliest = now.astimezone(tz) + timedelta(hours=business.min_notice_hours)
    found: list[datetime] = []
    for offset in range(SEARCH_DAYS + 1):
        day = (earliest + timedelta(days=offset)).date()
        hours = business.hours.get(_DAYS[day.weekday()])
        if not hours:
            continue
        opens = datetime.combine(day, time.fromisoformat(hours[0]), tz)
        closes = datetime.combine(day, time.fromisoformat(hours[1]), tz)
        start = opens
        while start + length <= closes:
            if start >= earliest and not any(overlaps((start, start + length), b) for b in busy):
                found.append(start)
                if len(found) == n:
                    return found
            start += STEP
    return found


def format_slot(dt: datetime, business: Business) -> str:
    local = dt.astimezone(ZoneInfo(business.timezone))
    city = business.timezone.split("/")[-1].replace("_", " ")
    hour = local.strftime("%I").lstrip("0")
    return f"{local:%a} {local.day} {local:%b}, {hour}:{local:%M %p} ({city} time)"
