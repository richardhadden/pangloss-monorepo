"""An edge model put on, changed on or taken off what a wrapper holds (`Identification[ViaEdge[Person, Certainty]]`):
the planner gives an `AlterEdgeModel` of those edges (`held`), as for a relation's own, and asks for the values of
the fields the edges have none of. And no value is asked for where a wrap or unwrap carries the values"""

from typing import no_type_check

from migration_support import changes, snapshot_of
from pangloss_models import (
    Document,
    EdgeModel,
    Entity,
    ReifiedRelation,
    ViaEdge,
)
from pangloss_models.migrations import (
    AlterEdgeModel,
    AlterRelationTarget,
    change_from_dict,
    data_view,
    diff,
)
from pangloss_models.migrations.questions import collect_questions, with_answer


def versions(edge: str | None, held: str = "plain"):
    """`about` (single) and `others` (a list) to people through an `Identification`, what it holds on an edge of the
    edge model `edge` (or none): `Certainty` (`level`), `Likelihood` (`level` and a required `note`), `Optional`
    (`maybe`, may be empty). `held`: "plain" (`Identification[ViaEdge[Person, E]]`), "nested"
    (`Identification[Sure[ViaEdge[Person, E]]]`), "unwrapped" (`ViaEdge[Person, E]`, no wrapper), "declared" (the
    wrapper's field declares `Certainty`, the use gives `edge`)"""

    def declare():
        class Certainty(EdgeModel):
            level: int

        class Likelihood(EdgeModel):
            level: int
            note: str

        class Optional(EdgeModel):
            maybe: int | None

        class Person(Entity):
            pass

        if held == "declared":

            class Identification[T](ReifiedRelation[T]):
                target: list[ViaEdge[T, Certainty]]

        else:

            class Identification[T](ReifiedRelation[T]):
                pass

        class Sure[T](ReifiedRelation[T]):
            pass

        edge_model = {
            "Certainty": Certainty,
            "Likelihood": Likelihood,
            "Optional": Optional,
            None: None,
        }[edge]
        person = ViaEdge[Person, edge_model] if edge_model else Person

        if held == "nested":

            class Statement(Document):
                about: Identification[Sure[person]]
                others: list[Identification[Sure[person]]]

        elif held == "unwrapped":

            class Statement(Document):
                about: person
                others: list[person]

        else:

            class Statement(Document):
                about: Identification[person]
                others: list[Identification[person]]

    return declare


def edge_changes(result) -> list[tuple]:
    return [
        (ch.name, ch.held, ch.old, ch.new)
        for ch in result.changes
        if isinstance(ch, AlterEdgeModel)
    ]


def asked(before, after) -> list[tuple[str, str]]:
    old, new = snapshot_of(before), snapshot_of(after)
    found = diff(old, new).changes
    return [
        (found[i].kind, f"{found[i].name} {q.field}: {q.prompt}")
        for i, q in collect_questions(found, data_view(old))
    ]


TARGET = ["Identification.target"]


@no_type_check
def test_an_edge_model_put_on_what_a_wrapper_holds_is_an_alter_edge_model_of_those_edges():
    result = changes(versions(None), versions("Certainty"))
    assert edge_changes(result) == [
        ("about", TARGET, [], ["Certainty"]),
        ("others", TARGET, [], ["Certainty"]),
    ]
    put_on = next(ch for ch in result.changes if isinstance(ch, AlterEdgeModel))
    assert put_on.safety == "additive"
    assert put_on.describe() == (
        "Identification.target in Statement.about: properties on the edge [] -> ['Certainty']"
    )
    # (the relation's own edges are as they were; what it holds says its edge model anew, as before)
    assert {
        (ch.name, tuple(ch.added), tuple(ch.removed))
        for ch in result.changes
        if isinstance(ch, AlterRelationTarget)
    } == {("about", (), ()), ("others", (), ())}


@no_type_check
def test_the_values_of_an_edge_model_put_on_what_a_wrapper_holds_are_asked_for():
    assert asked(versions(None), versions("Certainty")) == [
        (
            "AlterEdgeModel",
            "about defaults.level: Certainty.level on the edges of Identification.target in Statement.about "
            "that exist",
        ),
        (
            "AlterEdgeModel",
            "others defaults.level: Certainty.level on the edges of Identification.target in Statement.others "
            "that exist",
        ),
    ]
    # (an edge model whose fields may be empty asks nothing)
    assert asked(versions(None), versions("Optional")) == []


@no_type_check
def test_an_edge_model_changed_on_what_a_wrapper_holds_asks_only_for_the_fields_the_edges_had_not():
    result = changes(versions("Certainty"), versions("Likelihood"))
    assert edge_changes(result) == [
        ("about", TARGET, ["Certainty"], ["Likelihood"]),
        ("others", TARGET, ["Certainty"], ["Likelihood"]),
    ]
    assert [
        prompt for _, prompt in asked(versions("Certainty"), versions("Likelihood"))
    ] == [
        "about defaults.note: Likelihood.note on the edges of Identification.target in Statement.about that exist",
        "others defaults.note: Likelihood.note on the edges of Identification.target in Statement.others that "
        "exist",
    ]


@no_type_check
def test_an_edge_model_taken_off_what_a_wrapper_holds_asks_nothing_and_loses_the_values():
    result = changes(versions("Certainty"), versions(None))
    assert edge_changes(result) == [
        ("about", TARGET, ["Certainty"], []),
        ("others", TARGET, ["Certainty"], []),
    ]
    assert {ch.safety for ch in result.changes if isinstance(ch, AlterEdgeModel)} == {
        "lossy"
    }
    assert asked(versions("Certainty"), versions(None)) == []


@no_type_check
def test_the_edges_of_a_wrapper_inside_a_wrapper_are_named_by_each_step():
    result = changes(versions(None, "nested"), versions("Certainty", "nested"))
    assert edge_changes(result) == [
        ("about", [*TARGET, "Sure.target"], [], ["Certainty"]),
        ("others", [*TARGET, "Sure.target"], [], ["Certainty"]),
    ]
    put_on = next(ch for ch in result.changes if isinstance(ch, AlterEdgeModel))
    assert put_on.where == "Sure.target in Identification.target in Statement.about"


@no_type_check
def test_an_edge_model_given_by_the_use_as_the_wrapper_declares_it_changes_nothing_on_the_edges():
    """`Identification[ViaEdge[Person, Certainty]]` where `target` declares `Certainty`, or `Identification[Person]`:
    the edges are of `Certainty` either way (a use cannot give another)"""
    result = changes(versions(None, "declared"), versions("Certainty", "declared"))
    assert edge_changes(result) == []
    result = changes(versions("Certainty", "declared"), versions(None, "declared"))
    assert edge_changes(result) == []


@no_type_check
def test_a_relation_wrapped_or_unwrapped_has_no_alter_edge_model_of_what_the_wrapper_holds():
    wrapped = changes(versions("Certainty", "unwrapped"), versions("Certainty"))
    assert all(not ch.held for ch in wrapped.changes if isinstance(ch, AlterEdgeModel))
    unwrapped = changes(versions("Certainty"), versions("Certainty", "unwrapped"))
    assert edge_changes(unwrapped) == [
        ("about", [], [], ["Certainty"]),
        ("others", [], [], ["Certainty"]),
    ]


@no_type_check
def test_no_value_is_asked_for_where_an_unwrap_brings_the_values():
    """`Identification[ViaEdge[Person, Certainty]]` to `ViaEdge[Person, Certainty]`: the values of the edges to the
    person go to the edges of the relation. To another edge model, only what the values brought do not give is asked"""
    assert asked(versions("Certainty"), versions("Certainty", "unwrapped")) == []
    assert [
        prompt
        for _, prompt in asked(
            versions("Certainty"), versions("Likelihood", "unwrapped")
        )
    ] == [
        "about defaults.note: Likelihood.note on the edges of Statement.about that exist",
        "others defaults.note: Likelihood.note on the edges of Statement.others that exist",
    ]
    # (from a wrapper that held no edge model, nothing is brought)
    assert [
        prompt
        for _, prompt in asked(versions(None), versions("Certainty", "unwrapped"))
    ] == [
        "about defaults.level: Certainty.level on the edges of Statement.about that exist",
        "others defaults.level: Certainty.level on the edges of Statement.others that exist",
    ]


@no_type_check
def test_an_edge_model_changed_on_a_relation_asks_only_for_the_fields_its_edges_had_not():
    """The same for a relation's own edges: `ViaEdge[Person, Certainty]` to `ViaEdge[Person, Likelihood]`"""
    found = asked(
        versions("Certainty", "unwrapped"), versions("Likelihood", "unwrapped")
    )
    assert [prompt for _, prompt in found] == [
        "about defaults.note: Likelihood.note on the edges of Statement.about that exist",
        "others defaults.note: Likelihood.note on the edges of Statement.others that exist",
    ]


@no_type_check
def test_where_an_alter_edge_model_is_goes_into_the_file_only_when_there_is_a_where():
    result = changes(versions(None), versions("Certainty"))
    put_on = next(ch for ch in result.changes if isinstance(ch, AlterEdgeModel))
    answered = with_answer(put_on, "defaults.level", 3)
    assert change_from_dict(answered.to_dict()) == answered
    assert answered.to_dict()["held"] == TARGET

    own = AlterEdgeModel(model="Statement", name="about", old=[], new=["Certainty"])
    # (a file written before `held` has the same checksum)
    assert "held" not in own.to_dict()
    assert change_from_dict(own.to_dict()) == own
