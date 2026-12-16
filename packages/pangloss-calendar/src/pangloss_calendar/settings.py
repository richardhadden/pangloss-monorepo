"""The settings of the calendar, declared here (`pangloss_core.Setting`) and read from the project's settings with
these defaults (the calendar's own default is that of `pangloss_dates`)"""

from typing import Any

from pangloss_core import Setting
from pangloss_dates import Calendar, to_jdn
from pangloss_dates.config import default_calendar

from pangloss_calendar.views import DEFAULT_NARROW_DAYS

DEFAULT: Setting[Calendar | None] = Setting(
    "CALENDAR_DEFAULT",
    Calendar | None,
    None,
    "The calendar a view is read in; None: DATES_DEFAULT_CALENDAR",
)
FIRST_YEAR: Setting[int | None] = Setting(
    "CALENDAR_FIRST_YEAR",
    int | None,
    None,
    "The first year of the span days are made for; no default (`seed` refuses to run without it)",
)
LAST_YEAR: Setting[int | None] = Setting(
    "CALENDAR_LAST_YEAR",
    int | None,
    None,
    "The last year of the span days are made for; no default",
)
AUTO_EXTEND = Setting(
    "CALENDAR_AUTO_EXTEND",
    bool,
    False,
    "Whether the views make the days outside the span when one is asked for",
)
NARROW_DAYS = Setting(
    "CALENDAR_NARROW_DAYS",
    int,
    DEFAULT_NARROW_DAYS,
    "How many days a date may state to be drawn on each of them in a month",
)
LONG_DAYS = Setting(
    "CALENDAR_LONG_DAYS",
    int,
    366,
    "A period of this many days or more that covers all of what a view shows is counted there and read apart, "
    "not listed with the dates of the days",
)
EXTEND_MARGIN_YEARS = Setting(
    "CALENDAR_EXTEND_MARGIN_YEARS",
    int,
    10,
    "How far beyond the span the calendar makes days when something is attached or linked there (0: none)",
)
FIELDS: Setting[list[str] | None] = Setting(
    "CALENDAR_FIELDS",
    list[str] | None,
    None,
    'The date fields the days list, as "Class.field" (a class\'s subclasses too); None: every date field',
)


def calendar_default(settings: Any = None) -> Calendar:
    """`CALENDAR_DEFAULT`, else `DATES_DEFAULT_CALENDAR`"""
    chosen = DEFAULT.get(settings)
    return Calendar(chosen) if chosen else default_calendar(settings)


def first_year(settings: Any = None) -> int | None:
    """`CALENDAR_FIRST_YEAR`: no default; `seed` refuses to run without it"""
    return FIRST_YEAR.get(settings)


def last_year(settings: Any = None) -> int | None:
    """`CALENDAR_LAST_YEAR`: no default"""
    return LAST_YEAR.get(settings)


def auto_extend(settings: Any = None) -> bool:
    """`CALENDAR_AUTO_EXTEND`: make days outside the span when one is asked for (off unless set)"""
    return bool(AUTO_EXTEND.get(settings))


def narrow_days(settings: Any = None) -> int:
    """`CALENDAR_NARROW_DAYS`: see `pangloss_calendar.views`"""
    return NARROW_DAYS.get(settings)


def long_days(settings: Any = None) -> int:
    """`CALENDAR_LONG_DAYS`: a period of this many days or more that covers all of what a view shows (it begins
    before and ends after) is counted there and read apart, not listed with the dates of the days (default 366)"""
    return LONG_DAYS.get(settings)


def extend_margin_years(settings: Any = None) -> int:
    """`CALENDAR_EXTEND_MARGIN_YEARS`: how far beyond the span (`CALENDAR_FIRST_YEAR` to `CALENDAR_LAST_YEAR`) the
    calendar makes days when something is attached or linked there (default 10; 0 for none)"""
    return EXTEND_MARGIN_YEARS.get(settings)


def calendar_fields_wanted(settings: Any = None) -> list[str] | None:
    """`CALENDAR_FIELDS`: the date fields the days list, or None for every one"""
    return FIELDS.get(settings)


class NoSpan(ValueError):
    """`CALENDAR_FIRST_YEAR` and `CALENDAR_LAST_YEAR` are not set"""


def span_days(settings: Any = None) -> tuple[int, int]:
    """The first and last day number of the span the project has set (in `CALENDAR_DEFAULT`)"""
    first, last = first_year(settings), last_year(settings)
    if first is None or last is None:
        raise NoSpan(
            "Set CALENDAR_FIRST_YEAR and CALENDAR_LAST_YEAR (there is no default span)"
        )
    calendar = calendar_default(settings)
    return to_jdn(first, 1, 1, calendar), to_jdn(last, 12, 31, calendar)


def reach_days(settings: Any = None) -> tuple[int, int]:
    """The span with the margin on each side: days inside it are made when needed, days outside it never are"""
    first, last = span_days(settings)
    margin = extend_margin_years(settings)
    return first - round(margin * 365.2425), last + round(margin * 365.2425)
