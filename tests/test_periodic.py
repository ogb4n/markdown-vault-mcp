from datetime import date

import pytest

from markdown_vault_mcp.periodic import (
    DEFAULT_FORMATS,
    PeriodicError,
    PeriodSettings,
    format_date,
    note_path,
    parse_date,
    period_start,
    settings_for,
)


@pytest.mark.parametrize(
    ("pattern", "day", "expected"),
    [
        ("YYYY-MM-DD", date(2026, 3, 7), "2026-03-07"),
        ("gggg-[W]ww", date(2026, 12, 6), "2026-W50"),
        # 2027-01-01 is a Friday: its week, started Sunday 27 December, is week 1 of 2027.
        ("gggg-[W]ww", date(2026, 12, 27), "2027-W01"),
        ("GGGG-[W]WW", date(2027, 1, 1), "2026-W53"),
        ("YYYY-[Q]Q", date(2026, 8, 31), "2026-Q3"),
        ("dddd, MMMM Do YYYY", date(2026, 12, 6), "Sunday, December 6th 2026"),
        ("YYYY/MM/YYYY-MM-DD ddd", date(2026, 1, 2), "2026/01/2026-01-02 Fri"),
        ("D/M/YY", date(2026, 1, 2), "2/1/26"),
    ],
)
def test_format_date_follows_moment_tokens(pattern, day, expected):
    assert format_date(pattern, day) == expected


@pytest.mark.parametrize(
    ("period", "day"),
    [
        ("daily", date(2026, 2, 28)),
        ("weekly", date(2026, 12, 6)),
        ("weekly", date(2027, 1, 2)),
        ("monthly", date(2026, 11, 1)),
        ("quarterly", date(2026, 10, 1)),
        ("yearly", date(2026, 1, 1)),
    ],
)
def test_parse_reverses_format_to_the_period_start(period, day):
    pattern = DEFAULT_FORMATS[period]
    assert parse_date(pattern, format_date(pattern, day)) == period_start(period, day)


def test_parse_iso_weeks_and_names():
    assert parse_date("GGGG-[W]WW", "2026-W53") == date(2026, 12, 28)
    assert parse_date("dddd, MMMM Do YYYY", "Sunday, December 6th 2026") == date(2026, 12, 6)
    assert parse_date("YYYY/MM/YYYY-MM-DD", "2026/01/2026-01-02") == date(2026, 1, 2)


@pytest.mark.parametrize("name", ["2026-02-30", "notes", "2026-W54", "2026-13", "x2026-01-01"])
def test_parse_rejects_names_that_are_not_periodic_notes(name):
    pattern = {"2026-W54": "gggg-[W]ww", "2026-13": "YYYY-MM"}.get(name, "YYYY-MM-DD")
    assert parse_date(pattern, name) is None


def test_period_start():
    assert period_start("weekly", date(2026, 12, 9)) == date(2026, 12, 6)
    assert period_start("weekly", date(2026, 12, 6)) == date(2026, 12, 6)
    assert period_start("quarterly", date(2026, 12, 9)) == date(2026, 10, 1)


def test_settings_prefer_the_plugin_then_core_daily_notes_then_defaults():
    plugin = {"daily": {"enabled": True, "folder": "Journal/", "format": "DD-MM-YYYY"}, "weekly": {"enabled": False}}
    assert settings_for("daily", plugin, {"folder": "Other"}) == PeriodSettings("Journal", "DD-MM-YYYY")
    assert settings_for("daily", None, {"folder": "Daily"}) == PeriodSettings("Daily", "YYYY-MM-DD")
    assert settings_for("weekly", plugin, None) == PeriodSettings("", "gggg-[W]ww")
    with pytest.raises(PeriodicError):
        settings_for("hourly", None, None)


def test_note_path_puts_the_note_in_its_folder():
    assert note_path(PeriodSettings("Daily", "YYYY-MM-DD"), date(2026, 12, 6)) == "Daily/2026-12-06.md"
    assert note_path(PeriodSettings("", "YYYY"), date(2026, 12, 6)) == "2026.md"
