"""An aware datetime stored in UTC with the offset it was written at beside it (`pangloss_models.literals`): what is
stored beside a value, what a read gives back, and the offsets refused, without a database. On both backends:
`conformance/test_datetime_offsets.py`"""

import datetime
from typing import TypedDict
from zoneinfo import ZoneInfo

import pydantic
import pytest

from pangloss_models import hooks, literals

FIVE_AND_A_HALF = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
MINUS_THREE = datetime.timezone(datetime.timedelta(hours=-3))
AT = datetime.datetime(2024, 7, 1, 12, 0, tzinfo=FIVE_AND_A_HALF)
IN_UTC = datetime.datetime(2024, 7, 1, 6, 30, tzinfo=datetime.UTC)
NAIVE = datetime.datetime(2024, 7, 1, 12, 0)
SECONDS_OFFSET = datetime.timezone(datetime.timedelta(minutes=19, seconds=32))


def test_the_property_beside_has_one_name_rule():
    assert literals.offset_name("at") == "at#offset"
    assert literals.is_offset_name("at#offset")
    assert not literals.is_offset_name("at")
    assert not literals.is_offset_name(None)


def test_what_is_stored_beside_a_value():
    assert literals.offsets_beside(AT) == 19800
    # (nothing for one in UTC, a naive one, or another value)
    assert literals.offsets_beside(IN_UTC) is None
    assert literals.offsets_beside(NAIVE) is None
    assert literals.offsets_beside("text") is None
    # (a list: the offset of each item, 0 for one in UTC and None for any other, when one is not 0)
    assert literals.offsets_beside([AT, IN_UTC, NAIVE]) == [19800, 0, None]
    assert literals.offsets_beside([IN_UTC, NAIVE]) is None
    assert literals.offsets_beside([]) is None
    # (a named zone keeps the fixed offset of that moment)
    winter = datetime.datetime(2024, 1, 1, 12, tzinfo=ZoneInfo("Europe/Berlin"))
    summer = datetime.datetime(2024, 7, 1, 12, tzinfo=ZoneInfo("Europe/Berlin"))
    assert literals.offsets_beside([winter, summer]) == [3600, 7200]


def test_the_value_itself_is_stored_in_utc():
    assert literals.to_storage(AT) == IN_UTC
    assert literals.to_storage(AT).tzinfo is datetime.UTC
    assert literals.to_storage(NAIVE) == NAIVE


def test_the_properties_beside_a_map_of_properties():
    properties = {"at": AT, "ats": [IN_UTC, AT], "when": IN_UTC, "label": "x"}
    assert literals.stored_properties(properties) == {
        "at#offset": 19800,
        "ats#offset": [0, 19800],
    }
    # (a property beside is not looked at as data)
    assert literals.stored_properties({"at#offset": 19800}) == {}


def test_a_read_gives_each_value_back_at_its_offset():
    stored = {
        "at": IN_UTC,
        "at#offset": 19800,
        "ats": [IN_UTC, IN_UTC, NAIVE],
        "ats#offset": [-10800, 0, None],
        "when": IN_UTC,
        "label": "x",
    }
    read = literals.written_at_offsets(stored)
    assert read == {
        "at": IN_UTC,
        "ats": [IN_UTC, IN_UTC, NAIVE],
        "when": IN_UTC,
        "label": "x",
    }
    assert read["at"].utcoffset() == datetime.timedelta(hours=5, minutes=30)
    assert [item.utcoffset() for item in read["ats"]] == [
        datetime.timedelta(hours=-3),
        datetime.timedelta(0),
        None,
    ]
    assert read["when"].tzinfo is datetime.UTC
    # (properties with nothing beside them are given back as they are)
    plain = {"at": IN_UTC}
    assert literals.written_at_offsets(plain) is plain


def test_a_stored_text_is_read_at_its_offset_too():
    # (Neo4j keeps a list of maps as JSON text)
    assert literals.at_offset("2024-07-01T06:30:00+00:00", 19800) == AT
    assert literals.at_offset("not a date", 19800) == "not a date"
    assert literals.at_offset(IN_UTC, None) is IN_UTC
    # (a naive value has no offset to be put at)
    assert literals.at_offset(NAIVE, 19800) is NAIVE


def test_the_read_rebuild_reaches_every_map_the_database_gives(monkeypatch):
    # (a backend registers its converter; the rebuild is done with whichever is registered)
    monkeypatch.setattr(hooks, "from_database", [lambda value: value])
    read = hooks.convert_from_database(
        {
            "at": IN_UTC,
            "at#offset": 19800,
            "note": {"value": IN_UTC, "value#offset": -10800},
            "edges": [{"on": IN_UTC, "on#offset": 19800}],
        }
    )
    assert read == {
        "at": AT,
        "note": {"value": IN_UTC},
        "edges": [{"on": IN_UTC}],
    }
    assert read["note"]["value"].utcoffset() == datetime.timedelta(hours=-3)
    assert read["edges"][0]["on"].utcoffset() == datetime.timedelta(hours=5, minutes=30)


def test_written_and_read_again_it_is_the_same_value_at_the_same_offset():
    written = {"at": AT, "ats": [AT, IN_UTC, NAIVE]}
    stored = {
        **{name: literals.to_storage(value) for name, value in written.items()},
        **literals.stored_properties(written),
    }
    read = literals.written_at_offsets(stored)
    assert read == written
    assert [item.utcoffset() for item in read["ats"]] == [
        item.utcoffset() for item in written["ats"]
    ]
    assert read["at"].isoformat() == AT.isoformat()


class Moments(TypedDict):
    at: datetime.datetime


class Held(pydantic.BaseModel):
    at: datetime.datetime | None = None
    ats: list[datetime.datetime] = []
    moments: Moments | None = None


@pytest.mark.parametrize(
    "given",
    [
        {"at": datetime.datetime(2024, 7, 1, tzinfo=SECONDS_OFFSET)},
        {"ats": [IN_UTC, datetime.datetime(2024, 7, 1, tzinfo=SECONDS_OFFSET)]},
        # (Dublin's mean time, before 1916)
        {"at": datetime.datetime(1900, 1, 1, tzinfo=ZoneInfo("Europe/Dublin"))},
    ],
)
def test_an_offset_with_seconds_is_refused(given):
    # (Dublin's offset then has seconds: -00:25:21)
    dublin = datetime.datetime(1900, 1, 1, tzinfo=ZoneInfo("Europe/Dublin"))
    assert dublin.utcoffset() == -datetime.timedelta(minutes=25, seconds=21)
    for name, value in given.items():
        with pytest.raises(literals.OffsetInSecondsError):
            literals.refuse_unstorable_times(value, Held, name)
        with pytest.raises(literals.OffsetInSecondsError):
            literals.offsets_beside(value)


def test_the_fields_with_times_include_datetimes():
    assert literals.fields_with_times(Held) == ("at", "ats", "moments")
    # (an offset of whole minutes is let through, at any place)
    literals.refuse_unstorable_times({"at": AT}, Held, "moments")
    literals.refuse_unstorable_times([AT, IN_UTC], Held, "ats")
    literals.refuse_unstorable_times([NAIVE, NAIVE], Held, "ats")


def test_a_list_with_datetimes_with_and_without_a_zone_is_refused():
    assert literals.mixes_zones([AT, NAIVE])
    assert literals.mixes_zones((NAIVE, IN_UTC, "text"))
    assert not literals.mixes_zones([AT, IN_UTC])
    assert not literals.mixes_zones([NAIVE, "text", 1])
    assert not literals.mixes_zones(AT)
    with pytest.raises(literals.MixedZonesError, match="Held.ats"):
        literals.refuse_unstorable_times([AT, NAIVE], Held, "ats")
    # (inside a map too: a `TypedDict`'s list)
    with pytest.raises(literals.MixedZonesError, match="Held.moments"):
        literals.refuse_unstorable_times({"at": [NAIVE, AT]}, Held, "moments")
