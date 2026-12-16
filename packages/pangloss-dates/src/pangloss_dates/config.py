"""The settings of dates (declared in `pangloss_dates.settings`), read from the project's settings"""

from typing import Any

from pangloss_dates import settings as declared
from pangloss_dates.bounds import Padding
from pangloss_dates.calendar import Calendar, to_jdn


def default_calendar(settings: Any = None) -> Calendar:
    """`DATES_DEFAULT_CALENDAR`: the calendar of a date that does not say (Gregorian unless the project sets it)"""
    return Calendar(declared.DEFAULT_CALENDAR.get(settings))


def padding(settings: Any = None) -> Padding:
    """`DATES_PADDING_YEARS`, `DATES_PADDING_MONTHS`, `DATES_PADDING_DAYS`: what doubt adds either side"""
    return Padding(
        year=declared.PADDING_YEARS.get(settings),
        month=declared.PADDING_MONTHS.get(settings),
        day=declared.PADDING_DAYS.get(settings),
    )


def open_end_year(settings: Any = None) -> int:
    """`DATES_OPEN_END_YEAR` (default 1600)"""
    return declared.OPEN_END_YEAR.get(settings)


def open_end_horizon(calendar: Calendar, settings: Any = None) -> int:
    """`DATES_OPEN_END_YEAR`: a period or an order with no end is taken to stop by the end of this year"""
    return to_jdn(open_end_year(settings), 12, 31, calendar)


def earliest_year(settings: Any = None) -> int:
    """`DATES_EARLIEST_YEAR` (default 1)"""
    return declared.EARLIEST_YEAR.get(settings)


def earliest_day(calendar: Calendar, settings: Any = None) -> int:
    """`DATES_EARLIEST_YEAR`: a start that is not known is taken to be no earlier than the start of this year"""
    return to_jdn(earliest_year(settings), 1, 1, calendar)
