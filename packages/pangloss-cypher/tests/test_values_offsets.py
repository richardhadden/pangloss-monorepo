"""What is written for an aware datetime (in UTC, with the offset it was written at beside it) and what is read back
from the driver, without a database. On both backends: `conformance/test_datetime_offsets.py`"""

import datetime

import neo4j.time
import pytz

from pangloss_cypher.from_database import convert_neo4j_datetimes, fixed_offset
from pangloss_cypher.values import convert_type_for_writing

PLUS_TWO = datetime.timezone(datetime.timedelta(hours=2))
AT = datetime.datetime(2024, 7, 1, 14, 0, tzinfo=PLUS_TWO)
IN_UTC = datetime.datetime(2024, 7, 1, 12, 0, tzinfo=datetime.UTC)


def test_a_map_is_written_with_its_offsets_beside_it():
    written = convert_type_for_writing(
        {"at": AT, "ats": (AT, IN_UTC), "when": IN_UTC, "label": "x"}
    )
    assert written == {
        "at": IN_UTC,
        "at#offset": 7200,
        "ats": [IN_UTC, IN_UTC],
        "ats#offset": [7200, 0],
        "when": IN_UTC,
        "label": "x",
    }
    assert written["at"].tzinfo is datetime.UTC


def test_a_map_inside_a_list_or_a_map_has_its_own_offsets():
    written = convert_type_for_writing({"notes": [{"value": AT}], "map": {"on": AT}})
    assert written == {
        "notes": [{"value": IN_UTC, "value#offset": 7200}],
        "map": {"on": IN_UTC, "on#offset": 7200},
    }


def test_a_map_written_again_gains_nothing():
    # (its datetimes are in UTC already, and its offsets are kept as they are)
    stored = {"at": IN_UTC, "at#offset": 7200}
    assert convert_type_for_writing(stored) == stored


def test_the_drivers_utc_is_read_as_pythons():
    read = convert_neo4j_datetimes(
        {"at": neo4j.time.DateTime(2024, 7, 1, 12, 0, tzinfo=pytz.UTC)}
    )
    assert read == {"at": IN_UTC}
    assert read["at"].tzinfo is datetime.UTC
    assert fixed_offset(AT.astimezone(pytz.FixedOffset(120))).tzinfo == PLUS_TWO
    naive = datetime.datetime(2024, 7, 1)
    assert fixed_offset(naive) is naive
