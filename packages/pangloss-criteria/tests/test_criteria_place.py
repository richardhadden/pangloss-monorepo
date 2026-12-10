"""What the place of a description takes now, by the models of the code (`pangloss_criteria.migrating.place_takes`,
`check_place`): the check after `migrate` that criteria are of a class their field still takes. No database: the
paths are as a description stores them"""

import importlib
import json
from typing import Annotated, no_type_check

import pangloss_criteria.models
import pytest
from pangloss_criteria import CriteriaMeta, NoCriteria
from pangloss_criteria.migrating import check_place, place_takes
from pangloss_criteria.pattern import SearchPattern
from pangloss_models import (
    Document,
    Entity,
    PanglossSearchError,
    ReifiedRelation,
    initialise,
)


@no_type_check
def declare(with_group: bool = True) -> None:
    # (the registry was reset, and a module is only run once: its class is declared again)
    importlib.reload(pangloss_criteria.models)

    class Person(Entity):
        _criteria_meta = CriteriaMeta(allowed=True)

    class Group(Entity):
        _criteria_meta = CriteriaMeta(allowed=True)

    class InRole[T](ReifiedRelation[T]):
        role: str

    taken = Person | Group if with_group else Person

    class Activity(Document):
        by: list[taken]
        who: list[InRole[Person]]
        seen: Annotated[list[Person], NoCriteria()]

    initialise()


def at(field: str, *inner: tuple[str, str, str]) -> list[dict]:
    """A stored path: the head, an `Activity`, by `field`, then each `(kind, type, field)` it is nested in"""
    return [
        {"kind": "document", "type": "Activity", "id": "a", "field": field},
        *(
            {"kind": k, "type": t, "id": str(n), "field": f}
            for n, (k, t, f) in enumerate(inner)
        ),
    ]


def of(type_name: str) -> SearchPattern:
    return SearchPattern({"type": type_name, "where": {}})


def test_a_place_takes_what_its_field_takes_a_description_of():
    declare()
    assert place_takes(at("by")) == ["Group", "Person"]
    # (through a wrapper: what its own parameter stands for in this use)
    assert place_takes(at("who", ("reified", "InRole", "target"))) == ["Person"]
    # (the text a database that cannot hold a list keeps)
    assert place_takes(json.dumps(at("by"))) == ["Group", "Person"]


def test_a_field_that_takes_no_description_takes_none():
    declare()
    assert place_takes(at("seen")) == []
    with pytest.raises(
        PanglossSearchError, match=r"Activity\.seen takes no description now"
    ):
        check_place(of("Person"), at("seen"))


def test_a_path_the_models_do_not_have_says_nothing():
    declare()
    assert place_takes([]) is None
    assert place_takes(at("gone")) is None
    assert (
        place_takes([{"kind": "document", "type": "Gone", "id": "a", "field": "by"}])
        is None
    )
    assert check_place(of("Person"), at("gone")) is None


def test_criteria_of_a_class_the_place_no_longer_takes_are_refused():
    """As after a migration that took `Group` from the field: the criteria stored before are of a class it no longer
    takes"""
    declare(with_group=False)
    assert check_place(of("Person"), at("by")) == ["Person"]
    with pytest.raises(
        PanglossSearchError,
        match=r"the criteria are of Group, which is not taken here \(Person\)",
    ):
        check_place(of("Group"), at("by"))
    with pytest.raises(PanglossSearchError, match="not taken here"):
        check_place(of("Group"), at("who", ("reified", "InRole", "target")))
