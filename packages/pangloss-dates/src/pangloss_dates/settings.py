"""The settings of dates, declared here (`pangloss_core.Setting`) and read from the project's settings with these
defaults (`config.py` reads them)"""

from pangloss_core import Setting

from pangloss_dates.calendar import Calendar

DEFAULT_CALENDAR = Setting(
    "DATES_DEFAULT_CALENDAR",
    Calendar,
    Calendar.GREGORIAN,
    'The calendar of a date that does not say: "gregorian" or "julian"',
)
PADDING_YEARS = Setting(
    "DATES_PADDING_YEARS",
    int,
    1,
    "The years doubt adds either side of an approximate year",
)
PADDING_MONTHS = Setting(
    "DATES_PADDING_MONTHS",
    int,
    1,
    "The months doubt adds either side of an approximate month",
)
PADDING_DAYS = Setting(
    "DATES_PADDING_DAYS",
    int,
    7,
    "The days doubt adds either side of an approximate day",
)
OPEN_END_YEAR = Setting(
    "DATES_OPEN_END_YEAR",
    int,
    1600,
    "A period or an order with no end, or an end not known, is taken to stop by the end of this year",
)
EARLIEST_YEAR = Setting(
    "DATES_EARLIEST_YEAR",
    int,
    1,
    "A start that is not known is taken to be no earlier than the start of this year",
)
