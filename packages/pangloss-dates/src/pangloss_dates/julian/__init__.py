"""The date types fixed to the julian calendar (`JulianDate` and its kinds): an app of its own, which a project turns on by
putting `"pangloss_dates.julian"` in `INSTALLED_APPS` after `"pangloss_dates"`. Its migrations make its classes; a project
that does not turn it on has none of them, and its date fields take none of them. See `implementation_docs/dates.md`."""

import importlib
import sys

# (reloaded, as tests do to declare the date models again after the registry is emptied: the classes are made again, as
# they were when they were in this module itself)
if f"{__name__}.models" in sys.modules:
    importlib.reload(sys.modules[f"{__name__}.models"])

from pangloss_dates.julian.models import (  # noqa: E402
    JulianDate as JulianDate,
    JulianDateRange as JulianDateRange,
    JulianEDTFDate as JulianEDTFDate,
    JulianExactDate as JulianExactDate,
    JulianOngoingDate as JulianOngoingDate,
    JulianPeriod as JulianPeriod,
    JulianRecurrence as JulianRecurrence,
    JulianUnknownDate as JulianUnknownDate,
)

__all__ = [
    "JulianDate",
    "JulianDateRange",
    "JulianEDTFDate",
    "JulianExactDate",
    "JulianOngoingDate",
    "JulianPeriod",
    "JulianRecurrence",
    "JulianUnknownDate",
]
