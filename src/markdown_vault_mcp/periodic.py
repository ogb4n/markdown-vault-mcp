"""Periodic notes (daily, weekly, ...) located the way Obsidian's plugins name them.

Pure functions: the repository reads the settings and the files. Obsidian names the notes with
Moment.js format strings; only the tokens a note name can reasonably use are understood, in the
English locale that Moment uses by default.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import Any


PERIODS = ("daily", "weekly", "monthly", "quarterly", "yearly")

# The defaults of the Periodic Notes plugin and of the core Daily notes plugin.
DEFAULT_FORMATS = {
    "daily": "YYYY-MM-DD",
    "weekly": "gggg-[W]ww",
    "monthly": "YYYY-MM",
    "quarterly": "YYYY-[Q]Q",
    "yearly": "YYYY",
}

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# Longest first: the tokenizer takes the first that matches.
TOKENS = ("YYYY", "gggg", "GGGG", "MMMM", "dddd", "MMM", "ddd", "YY", "gg", "GG", "MM", "DD", "ww",
          "WW", "Do", "Q", "M", "D", "w", "W", "d", "E", "e")
TOKEN_PATTERN = re.compile(r"\[([^\]]*)\]|" + "|".join(TOKENS))


class PeriodicError(ValueError):
    """A period or a periodic-note format cannot be used."""


@dataclass(frozen=True)
class PeriodSettings:
    folder: str
    format: str


def settings_for(period: str, plugin: dict[str, Any] | None, daily_core: dict[str, Any] | None) -> PeriodSettings:
    """Periodic Notes plugin first, then the core Daily notes plugin for days, then the defaults."""
    if period not in PERIODS:
        raise PeriodicError(f"period must be one of {', '.join(PERIODS)}")
    candidates = [plugin.get(period) if plugin else None]
    if period == "daily":
        candidates.append(daily_core)
    for candidate in candidates:
        if isinstance(candidate, dict) and (candidate.get("format") or candidate.get("folder")):
            return PeriodSettings(
                folder=str(candidate.get("folder") or "").strip("/"),
                format=str(candidate.get("format") or DEFAULT_FORMATS[period]),
            )
    return PeriodSettings(folder="", format=DEFAULT_FORMATS[period])


def period_start(period: str, day: date) -> date:
    if period == "daily":
        return day
    if period == "weekly":
        # Moment's English locale starts weeks on Sunday.
        return day - timedelta(days=(day.weekday() + 1) % 7)
    if period == "monthly":
        return day.replace(day=1)
    if period == "quarterly":
        return date(day.year, 3 * ((day.month - 1) // 3) + 1, 1)
    if period == "yearly":
        return date(day.year, 1, 1)
    raise PeriodicError(f"period must be one of {', '.join(PERIODS)}")


def note_path(settings: PeriodSettings, day: date) -> str:
    name = format_date(settings.format, day)
    return f"{settings.folder}/{name}.md" if settings.folder else f"{name}.md"


def format_date(pattern: str, day: date) -> str:
    return TOKEN_PATTERN.sub(lambda match: _render(match, day), pattern)


def parse_date(pattern: str, name: str) -> date | None:
    """The date a note name stands for, or None when the name does not follow the pattern."""
    groups: list[str] = []

    def regex(match: re.Match[str]) -> str:
        if match.group(1) is not None:
            return re.escape(match.group(1))
        groups.append(match.group(0))
        return f"({_TOKEN_REGEX[match.group(0)]})"

    parts, last = [], 0
    for match in TOKEN_PATTERN.finditer(pattern):
        parts.append(re.escape(pattern[last:match.start()]))
        parts.append(regex(match))
        last = match.end()
    parts.append(re.escape(pattern[last:]))
    found = re.fullmatch("".join(parts), name)
    if found is None:
        return None
    values = dict(zip(groups, found.groups()))
    try:
        return _build(values)
    except ValueError:
        return None


_TOKEN_REGEX = {
    "YYYY": r"\d{4}", "gggg": r"\d{4}", "GGGG": r"\d{4}", "YY": r"\d{2}", "gg": r"\d{2}", "GG": r"\d{2}",
    "MMMM": "|".join(MONTHS), "MMM": "|".join(month[:3] for month in MONTHS),
    "dddd": "|".join(WEEKDAYS), "ddd": "|".join(day[:3] for day in WEEKDAYS),
    "MM": r"\d{2}", "DD": r"\d{2}", "ww": r"\d{2}", "WW": r"\d{2}", "Do": r"\d{1,2}(?:st|nd|rd|th)",
    "Q": r"[1-4]", "M": r"\d{1,2}", "D": r"\d{1,2}", "w": r"\d{1,2}", "W": r"\d{1,2}",
    "d": r"[0-6]", "E": r"[1-7]", "e": r"[0-6]",
}


def _render(match: re.Match[str], day: date) -> str:
    if match.group(1) is not None:
        return match.group(1)
    token = match.group(0)
    iso_year, iso_week, _ = day.isocalendar()
    locale_year, locale_week = _locale_week(day)
    values = {
        "YYYY": f"{day.year:04}", "YY": f"{day.year % 100:02}",
        "gggg": f"{locale_year:04}", "gg": f"{locale_year % 100:02}",
        "GGGG": f"{iso_year:04}", "GG": f"{iso_year % 100:02}",
        "MMMM": MONTHS[day.month - 1], "MMM": MONTHS[day.month - 1][:3],
        "MM": f"{day.month:02}", "M": str(day.month),
        "DD": f"{day.day:02}", "D": str(day.day), "Do": _ordinal(day.day),
        "dddd": WEEKDAYS[day.weekday()], "ddd": WEEKDAYS[day.weekday()][:3],
        "d": str((day.weekday() + 1) % 7), "e": str((day.weekday() + 1) % 7), "E": str(day.weekday() + 1),
        "ww": f"{locale_week:02}", "w": str(locale_week),
        "WW": f"{iso_week:02}", "W": str(iso_week),
        "Q": str((day.month - 1) // 3 + 1),
    }
    return values[token]


def _locale_week(day: date) -> tuple[int, int]:
    # English locale: weeks start on Sunday and week 1 holds 1 January, so a week belongs to the
    # year of its Saturday.
    saturday = day + timedelta(days=(5 - day.weekday()) % 7)
    return saturday.year, (saturday.timetuple().tm_yday - 1) // 7 + 1


def _ordinal(number: int) -> str:
    suffix = "th" if 11 <= number % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _year(value: str) -> int:
    # Moment reads two-digit years as 1969-2068.
    number = int(value)
    if len(value) == 2:
        return number + (2000 if number < 69 else 1900)
    return number


def _build(values: dict[str, str]) -> date:
    year = next((_year(values[token]) for token in ("YYYY", "YY") if token in values), None)
    month = next((int(values[token]) for token in ("MM", "M") if token in values), None)
    if month is None:
        for token, names in (("MMMM", MONTHS), ("MMM", tuple(name[:3] for name in MONTHS))):
            if token in values:
                month = names.index(values[token]) + 1
    day = next((int(values[token]) for token in ("DD", "D") if token in values), None)
    if day is None and "Do" in values:
        day = int(re.sub(r"\D", "", values["Do"]))
    if year is not None and month is not None and day is not None:
        return date(year, month, day)
    for year_tokens, week_tokens, iso in ((("gggg", "gg"), ("ww", "w"), False), (("GGGG", "GG"), ("WW", "W"), True)):
        week_year = next((_year(values[token]) for token in year_tokens if token in values), None)
        week = next((int(values[token]) for token in week_tokens if token in values), None)
        if week is None:
            continue
        week_year = week_year if week_year is not None else year
        if week_year is None:
            break
        if iso:
            return date.fromisocalendar(week_year, week, 1)
        return _locale_week_start(week_year, week)
    if year is not None and "Q" in values:
        return date(year, 3 * (int(values["Q"]) - 1) + 1, 1)
    if year is not None:
        return date(year, month or 1, 1)
    raise ValueError("pattern carries no year")


def _locale_week_start(year: int, week: int) -> date:
    if not 1 <= week <= 53:
        raise ValueError("week out of range")
    first = date(year, 1, 1)
    start = first - timedelta(days=(first.weekday() + 1) % 7) + timedelta(weeks=week - 1)
    if _locale_week(start) != (year, week):
        raise ValueError("week out of range")
    return start
