"""Datetimes before 1970 through Memgraph's Bolt (`pangloss_memgraph.databases.memgraph.temporal`): what a query and
its parameters are sent as, and the driver's reading mended. The values through the models, on both backends, are
`conformance/test_temporal_values.py`"""

import datetime

from neo4j._codec.hydration.v1 import temporal as v1
from neo4j._codec.hydration.v2 import temporal as v2

from pangloss_memgraph.databases.memgraph import temporal

OLD = datetime.datetime(1956, 5, 7, 3, 48, 18)
NEW = datetime.datetime(2024, 7, 1, 3, 4, 5)


def test_a_query_without_an_old_naive_datetime_is_sent_as_it_is():
    parameters = {
        "rows": [{"at": NEW, "aware": OLD.replace(tzinfo=datetime.UTC)}],
        "n": 1,
    }
    query = "UNWIND $rows AS row CREATE (n) SET n = row"
    assert temporal.safe_query(query, parameters) == (query, parameters)


def test_an_old_naive_datetime_is_sent_as_text_and_made_again_in_the_query():
    query, sent = temporal.safe_query(
        "MATCH (n) WHERE n.at < $at AND n.at > $at_least RETURN n",
        {"at": OLD, "at_least": NEW},
    )
    assert sent == {"at": "1956-05-07T03:48:18", "at_least": NEW}
    # (`$at_least` is another parameter: not touched)
    assert (
        query
        == "MATCH (n) WHERE n.at < (localDateTime($at)) AND n.at > $at_least RETURN n"
    )


def test_only_the_places_of_a_row_that_hold_one_are_made_again():
    rows = [
        {"id": "a", "properties": {"at": NEW, "label": "x"}},
        {"id": "b", "properties": {"at": OLD, "ats": [NEW, OLD], "label": "y"}},
    ]
    query, sent = temporal.safe_query(
        "UNWIND $rows AS row SET n = row.properties", {"rows": rows}
    )
    assert sent["rows"][0] == rows[0]
    assert sent["rows"][1]["properties"] == {
        "at": "1956-05-07T03:48:18",
        "ats": [NEW, "1956-05-07T03:48:18"],
        "label": "y",
    }
    # (the list and each row are bound once, and only the second row is made again)
    assert query.startswith("UNWIND ([pg_l0 IN [$rows] | ")
    assert "CASE WHEN pg_t0 IN [1] THEN {`id`: pg_v0.`id`" in query
    assert "`at`: localDateTime(pg_v0.`properties`.`at`)" in query
    assert "CASE WHEN pg_t3 IN [1] THEN localDateTime(pg_v3) ELSE pg_v3 END" in query
    assert "`label`: pg_v0.`properties`.`label`" in query
    assert query.endswith("ELSE pg_v0 END][0]]][0]) AS row SET n = row.properties")


def test_the_driver_reads_what_memgraph_sends_of_an_old_datetime_with_a_fraction():
    # (installed when the backend's package is imported)
    assert getattr(v1.hydrate_datetime, "pangloss_normalised", False)
    assert getattr(v2.hydrate_datetime, "pangloss_normalised", False)
    # (`1800-01-01T00:00:00.000001` as Memgraph 3.14.0 sends it)
    read = v2.hydrate_datetime(-5364662399, -999999000)
    assert read.to_native() == datetime.datetime(1800, 1, 1, 0, 0, 0, 1)
    aware = v2.hydrate_datetime(0, -500000000, 0)
    assert aware.to_native() == datetime.datetime(
        1969, 12, 31, 23, 59, 59, 500000, tzinfo=datetime.UTC
    )
    # (what Bolt allows is read as before)
    assert v2.hydrate_datetime(1, 5).to_native() == datetime.datetime(
        1970, 1, 1, 0, 0, 1
    )
    # (and installed once)
    installed = v2.hydrate_datetime
    temporal.install()
    assert v2.hydrate_datetime is installed
