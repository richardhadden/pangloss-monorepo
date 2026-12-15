"""The date types fixed to the gregorian calendar (`GregorianDate` and its kinds): an app of its own, which a project turns on by
putting `"pangloss_dates.gregorian"` in `INSTALLED_APPS` after `"pangloss_dates"`. Its migrations make its classes; a project
that does not turn it on has none of them, and its date fields take none of them. See `implementation_docs/dates.md`."""

import importlib
import sys

# (reloaded, as tests do to declare the date models again after the registry is emptied: the classes are made again, as
# they were when they were in this module itself)
if f"{__name__}.models" in sys.modules:
    importlib.reload(sys.modules[f"{__name__}.models"])

from pangloss_dates.gregorian.models import (  # noqa: E402
    GregorianDate as GregorianDate,
    GregorianDateRange as GregorianDateRange,
    GregorianEDTFDate as GregorianEDTFDate,
    GregorianExactDate as GregorianExactDate,
    GregorianOngoingDate as GregorianOngoingDate,
    GregorianPeriod as GregorianPeriod,
    GregorianRecurrence as GregorianRecurrence,
    GregorianUnknownDate as GregorianUnknownDate,
)

__all__ = [
    "GregorianDate",
    "GregorianDateRange",
    "GregorianEDTFDate",
    "GregorianExactDate",
    "GregorianOngoingDate",
    "GregorianPeriod",
    "GregorianRecurrence",
    "GregorianUnknownDate",
]
