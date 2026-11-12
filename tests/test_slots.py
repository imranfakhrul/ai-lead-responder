from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from brain.business import load_business
from brain.slots import format_slot, free_slots, overlaps

NY = ZoneInfo("America/New_York")
LAW = load_business(Path("business/harbor-point-law.yaml"))
PM = load_business(Path("business/maple-street-pm.yaml"))


def ny(*args):
    return datetime(*args, tzinfo=NY)


def test_skips_busy_and_notice():
    now = ny(2026, 11, 11, 10, 5)  # Wednesday
    busy = [(ny(2026, 11, 11, 13, 0), ny(2026, 11, 11, 14, 0))]
    assert free_slots(LAW, busy, now) == [ny(2026, 11, 11, 12, 30), ny(2026, 11, 11, 14, 0),
                                          ny(2026, 11, 11, 14, 30)]


def test_skips_weekend_for_law():
    now = ny(2026, 11, 13, 16, 0)  # Friday, 2 h notice runs past closing
    assert free_slots(LAW, [], now)[0] == ny(2026, 11, 16, 9, 0)  # Monday


def test_property_shows_saturday_and_fits_last_slot():
    now = ny(2026, 11, 13, 16, 0)  # Friday
    slots = free_slots(PM, [], now)
    assert slots[0] == ny(2026, 11, 14, 10, 0)  # 18:00 Friday is closing time, so Saturday 10:00
    assert slots[1] == ny(2026, 11, 14, 10, 30)


def test_last_property_slot_ends_by_closing():
    now = ny(2026, 11, 14, 15, 0)  # Saturday; earliest 17:00
    assert free_slots(PM, [], now, n=2) == [ny(2026, 11, 14, 17, 0), ny(2026, 11, 14, 17, 30)]


def test_dst_change_keeps_local_time():
    now = ny(2026, 10, 30, 12, 0)  # Friday before US clocks go back on 1 Nov 2026
    first_monday = [s for s in free_slots(LAW, [], now, n=20) if s.day == 2][0]
    assert (first_monday.hour, first_monday.utcoffset()) == (9, ny(2026, 11, 2, 9, 0).utcoffset())


def test_busy_given_in_utc_is_respected():
    now = ny(2026, 11, 11, 6, 0)
    busy_utc = [(datetime(2026, 11, 11, 14, 0, tzinfo=timezone.utc),  # 09:00 New York
                 datetime(2026, 11, 11, 15, 0, tzinfo=timezone.utc))]  # 10:00 New York
    assert free_slots(LAW, busy_utc, now)[0] == ny(2026, 11, 11, 10, 0)


def test_naive_now_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        free_slots(LAW, [], datetime(2026, 11, 11, 10, 0))


def test_overlap_edges_touching_is_free():
    a = (ny(2026, 11, 11, 12, 30), ny(2026, 11, 11, 13, 0))
    b = (ny(2026, 11, 11, 13, 0), ny(2026, 11, 11, 14, 0))
    assert overlaps(a, b) is False


def test_format_names_time_zone():
    assert format_slot(ny(2026, 11, 13, 16, 0), LAW) == "Fri 13 Nov, 4:00 PM (New York time)"
