from pathlib import Path

import pytest

from brain.business import load_business, load_all

LAW = Path("business/harbor-point-law.yaml")
PM = Path("business/maple-street-pm.yaml")


def test_load_law_business():
    b = load_business(LAW)
    assert (b.id, b.kind, b.connector) == ("harbor-point-law", "law", "clio")
    assert b.timezone == "America/New_York"
    assert b.hours["mon"] == ("09:00", "17:00")
    assert "sat" not in b.hours
    assert b.qualifying == ["goal_or_visa_type", "deadline", "country", "sponsor"]
    assert b.allowed_amounts() == {150}
    assert any("legal advice" in rule for rule in b.never)


def test_property_amounts_come_from_catalog():
    b = load_business(PM)
    assert (b.kind, b.connector) == ("property", "buildium")
    assert b.hours["sat"] == ("10:00", "18:00")
    assert b.slot_minutes == 20
    assert b.allowed_amounts() == set()
    assert b.allowed_amounts([{"unit": "Oak Ave 2B", "rent": 1850}]) == {1850}


def test_property_never_rules_cover_fair_housing():
    rules = " ".join(load_business(PM).never).lower()
    for word in ["race", "religion", "national origin", "familial status", "disability"]:
        assert word in rules


def test_bad_hours_are_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(LAW.read_text().replace('mon: ["09:00", "17:00"]', 'mon: ["17:00", "09:00"]'))
    with pytest.raises(ValueError):
        load_business(bad)


def test_load_all_keys_by_id():
    businesses = load_all(Path("business"))
    assert set(businesses) == {"harbor-point-law", "maple-street-pm"}


@pytest.mark.parametrize("path,team", [(LAW, "the firm"), (PM, "our leasing team")])
def test_handoff_reply_loaded(path, team):
    assert load_business(path).handoff_reply == (
        "Good question. I've passed it to the team, and someone from " + team + " will get back to you.")


def test_missing_handoff_reply_rejected():
    from brain.business import Business
    data = load_business(LAW).model_dump()
    data.pop("handoff_reply", None)
    with pytest.raises(ValueError, match="handoff_reply"):
        Business.model_validate(data)
