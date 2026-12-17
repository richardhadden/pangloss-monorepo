import json
import sys
from pathlib import Path

import pytest
from cli_support import write
from pangloss_cli.main import build_app
from pangloss_models import ModelRegistry
from typer.testing import CliRunner

runner = CliRunner()

# (the line numbers below are of this text, after its first, empty line)
BROKEN = """
    from pangloss_models import Document, Entity


    class Person(Entity):
        name: str
        anything: dict[str, str]


    class Statement(Document):
        about: Person
        weight: complex

        def label_upper(self) -> str:
            return self.label.upper()
"""


@pytest.fixture(autouse=True)
def clean_registry():
    ModelRegistry._reset()
    yield
    ModelRegistry._reset()


def check(*args: str):
    app = build_app(argv=[], environment={})
    result = runner.invoke(app, ["check", *args])
    return result.exit_code, result.stdout, result.stderr


def report() -> dict:
    return json.loads(check("--json")[1].strip().rsplit("\n", 1)[-1])


def test_every_refused_field_is_reported_at_its_name(project: Path):
    write(project, "fakeapp/models.py", BROKEN)

    code, out, _ = check("--json")
    assert code == 1
    found = {
        (d["line"], d["column"], d["end_column"]): d
        for d in json.loads(out.strip().rsplit("\n", 1)[-1])["diagnostics"]
    }

    assert set(found) == {(7, 4, 12), (12, 4, 10)}
    assert "Person.anything" in found[(7, 4, 12)]["message"]
    assert "Statement.weight" in found[(12, 4, 10)]["message"]
    assert all(d["severity"] == "error" for d in found.values())
    assert all(d["file"] == str(project / "fakeapp/models.py") for d in found.values())


def test_the_text_form_is_file_line_column(project: Path):
    write(project, "fakeapp/models.py", BROKEN)

    code, _, err = check()
    assert code == 1
    assert "models.py:7:5: error:" in err.replace(chr(10), "")


def test_a_field_refused_on_a_parent_is_reported_once_at_the_parent(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Parent(Entity):
            anything: dict[str, str]


        class Child(Parent):
            pass
        """,
    )

    assert [d["line"] for d in report()["diagnostics"]] == [6]


def test_a_warning_is_at_the_member_it_is_about_and_does_not_fail(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pydantic import ConfigDict
        from pangloss_models import Entity


        class Person(Entity):
            model_config = ConfigDict(frozen=True)
        """,
    )

    code, out, _ = check("--json")
    assert code == 0
    (warning,) = json.loads(out.strip().rsplit("\n", 1)[-1])["diagnostics"]
    assert warning["severity"] == "warning"
    assert warning["line"] == 7
    assert (warning["column"], warning["end_column"]) == (4, 16)


def test_the_warning_about_a_model_config_can_be_fixed_by_removing_it(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pydantic import ConfigDict
        from pangloss_models import Entity


        class Person(Entity):
            name: str
            model_config = ConfigDict(frozen=True)
        """,
    )

    (warning,) = report()["diagnostics"]
    (fix,) = warning["fixes"]
    assert fix["title"] == "Remove `model_config`"
    (edit,) = fix["edits"]
    assert (edit["line"], edit["column"], edit["end_line"], edit["end_column"]) == (
        8,
        0,
        9,
        0,
    )
    assert edit["old_text"] == "    model_config = ConfigDict(frozen=True)\n"
    assert edit["new_text"] == ""


def test_an_optional_list_of_relations_can_be_fixed_by_dropping_the_none(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Place(Entity):
            pass


        class Person(Entity):
            visited: list[Place] | None
        """,
    )

    (error,) = report()["diagnostics"]
    (fix,) = error["fixes"]
    assert fix["title"] == "Change to `list[Place]`"
    (edit,) = fix["edits"]
    assert edit["old_text"] == "list[Place] | None"
    assert edit["new_text"] == "list[Place]"
    assert (edit["line"], edit["column"], edit["end_column"]) == (10, 13, 31)


def test_a_semantic_space_that_contradicts_itself_is_reported_at_its_meta_with_a_fix(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import SemanticSpace


        class Not[T](SemanticSpace[T]):
            _meta = SemanticSpace.Meta(logical="not", veridical=0)
        """,
    )

    (error,) = report()["diagnostics"]
    assert error["severity"] == "error"
    assert error["message"].startswith("Not: logical='not' with veridical=0")
    assert (error["line"], error["column"], error["end_column"]) == (6, 4, 9)
    (fix,) = error["fixes"]
    assert fix["title"] == "Leave out `veridical`"
    (edit,) = fix["edits"]
    assert (edit["old_text"], edit["new_text"]) == (", veridical=0", "")
    assert (edit["line"], edit["column"], edit["end_column"]) == (6, 44, 57)


def test_flavours_that_differ_only_in_case_are_a_warning_at_a_meta(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Modal, SemanticSpace


        class Ordered[T](SemanticSpace[T]):
            _meta = SemanticSpace.Meta(logical=Modal("necessity", "command"))


        class Commanded[T](SemanticSpace[T]):
            _meta = SemanticSpace.Meta(logical=Modal("necessity", "Command"))
        """,
    )

    code, out, _ = check("--json")
    assert code == 0
    (warning,) = json.loads(out.strip().rsplit("\n", 1)[-1])["diagnostics"]
    assert warning["severity"] == "warning"
    assert "'Command' and 'command'" in warning["message"]
    assert (warning["line"], warning["column"]) == (10, 4)


def test_a_list_that_holds_none_has_two_fixes(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Person(Entity):
            tags: list[str | None]
        """,
    )

    (error,) = report()["diagnostics"]
    fixes = {fix["title"]: fix["edits"][0] for fix in error["fixes"]}
    assert set(fixes) == {
        "Remove `None` from the items: `list[str]`",
        "Make the whole list optional: `list[str] | None`",
    }
    items = fixes["Remove `None` from the items: `list[str]`"]
    assert (items["old_text"], items["new_text"]) == ("str | None", "str")
    whole = fixes["Make the whole list optional: `list[str] | None`"]
    assert (whole["old_text"], whole["new_text"]) == (
        "list[str | None]",
        "list[str] | None",
    )


def test_a_fix_in_a_line_with_other_characters_before_it_has_character_columns(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Place(Entity):
            pass


        class Person(Entity):
            nömé_visited: list[Place] | None
        """,
    )

    (error,) = report()["diagnostics"]
    (edit,) = error["fixes"][0]["edits"]
    assert edit["column"] == len("    nömé_visited: ")


def test_the_report_has_the_options_of_the_metas_and_the_models(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Place(Entity):
            name: str
            _x = 1
        """,
    )

    schema = report()["schema"]
    options = {p["name"]: p for p in schema["calls"]["EntityMeta"]["parameters"]}
    assert {"abstract", "indexes", "create_with_id"} <= set(options)
    assert "Fields of this class to keep an index of" in options["indexes"]["doc"]
    assert schema["aliases"]["Entity.Meta"] == "EntityMeta"
    assert schema["aliases"]["Place.Meta"] == "EntityMeta"
    assert schema["models"]["Place"]["fields"] == {"name": "literal"}
    assert schema["models"]["Place"]["kind"] == "Entity"
    assert "RelationConfig" in schema["calls"] and "FieldBinding" in schema["calls"]


def test_a_syntax_error_is_at_its_line(project: Path):
    write(project, "fakeapp/models.py", "class Person(:\n    pass\n")

    (error,) = report()["diagnostics"]
    assert error["file"] == str(project / "fakeapp/models.py")
    assert error["line"] == 1


def test_what_fails_while_a_class_is_declared_is_at_the_line_in_the_project(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        raise ValueError("not at import, please")
        """,
    )

    (error,) = report()["diagnostics"]
    assert error["line"] == 5
    assert error["message"] == "ValueError: not at import, please"


def test_no_settings_is_a_diagnostic_with_no_place(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    code, out, _ = check("--json")
    assert code == 1
    (error,) = json.loads(out)["diagnostics"]
    assert error["file"] is None
    assert "No settings found" in error["message"]


def test_what_a_field_means_is_described(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Place(Entity):
            pass


        class Person(Entity):
            born_in: Place
            age: int = 3
        """,
    )

    fields = report()["fields"]
    assert "Relation to `Place` (exactly one)" in fields["Person.born_in"]
    assert "the reverse" in fields["Person.born_in"]
    assert "required" in fields["Person.born_in"]
    assert "A value stored on the node: `int`." in fields["Person.age"]
    assert "may be left out: `3`" in fields["Person.age"]


def test_stubs_are_written_only_if_the_models_are_sound(project: Path):
    write(project, "fakeapp/models.py", BROKEN)
    check("--json", "--write-stubs")
    assert not (project / "fakeapp/models.pyi").exists()

    ModelRegistry._reset()
    write(
        project,
        "fakeapp/models.py",
        "from pangloss_models import Entity\n\n\nclass Person(Entity):\n    pass\n",
    )
    del sys.modules["fakeapp.models"]
    code, _, _ = check("--json", "--write-stubs")
    assert code == 0
    assert (project / "fakeapp/models.pyi").exists()


def test_a_stub_that_has_not_changed_is_left_alone(project: Path):
    write(
        project,
        "fakeapp/models.py",
        "from pangloss_models import Entity\n\n\nclass Person(Entity):\n    pass\n",
    )
    check("--json", "--write-stubs")
    stub = project / "fakeapp/models.pyi"
    first = stub.stat().st_mtime_ns

    ModelRegistry._reset()
    check("--json", "--write-stubs")
    assert stub.stat().st_mtime_ns == first


def test_a_misspelt_index_is_underlined_and_the_closest_names_are_offered(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Person(Entity):
            _meta = Entity.Meta(indexes=['nmae'])
            name: str
            nickname: str
        """,
    )

    (error,) = report()["diagnostics"]
    assert error["line"] == 6
    assert (error["column"], error["end_column"]) == (
        len("    _meta = Entity.Meta(indexes=["),
        len("    _meta = Entity.Meta(indexes=['nmae'"),
    )
    assert "Did you mean 'name'?" in error["message"]
    fixes = {fix["title"]: fix["edits"][0] for fix in error["fixes"]}
    # (the quotes the author used)
    assert set(fixes) == {"Change to 'name'"}
    assert (
        fixes["Change to 'name'"]["old_text"],
        fixes["Change to 'name'"]["new_text"],
    ) == (
        "'nmae'",
        "'name'",
    )


def test_a_misspelt_name_in_a_binding_is_underlined_in_the_field(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from typing import Annotated

        from pangloss_models import Document, Entity, FieldBinding, RelationConfig


        class Place(Entity):
            pass


        class Statement(Document):
            when: str | None = None
            at: Annotated[
                list[Place],
                RelationConfig(
                    bind_to_child_field=[FieldBinding(bound_field="whn", child_fields=["when"])]
                ),
            ]
        """,
    )

    (error,) = report()["diagnostics"]
    assert error["line"] == 16
    assert "Statement.at" in error["message"]
    (fix,) = [f for f in error["fixes"] if f["title"] == 'Change to "when"']
    assert fix["edits"][0]["old_text"] == '"whn"'


def test_a_misspelt_name_in_a_companion_is_underlined_in_the_entity(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Companion, CompanionPart, Document, Entity


        class Person(Entity):
            _meta = Entity.Meta(
                companions=[
                    Companion(
                        name="naming",
                        document="Factoid",
                        field="statements",
                        parts=[CompanionPart(type="Naming", entity_field="nmed")],
                    )
                ]
            )


        class Naming(Document):
            named: Person


        class Factoid(Document):
            statements: list[Naming]
        """,
    )

    (error,) = report()["diagnostics"]
    assert error["line"] == 12
    assert "Companion(name='naming')" in error["message"]
    (fix,) = [f for f in error["fixes"] if f["title"] == 'Change to "named"']
    assert fix["edits"][0]["old_text"] == '"nmed"'


def test_a_misspelt_field_of_an_attribution_is_underlined_in_the_field(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from typing import Annotated

        from pangloss_models import Attribution, Document, Entity, SemanticSpace


        class Person(Entity):
            pass


        class Ordered[T](SemanticSpace[T]):
            pass


        class Order(Document):
            ordered_by: Person
            thing_ordered: Annotated[
                Ordered[Person], Attribution(by="orderd_by")
            ]
        """,
    )

    (error,) = report()["diagnostics"]
    assert error["line"] == 18
    assert "Order.thing_ordered: Attribution(by='orderd_by')" in error["message"]
    assert (error["column"], error["end_column"]) == (40, 51)
    (fix,) = [f for f in error["fixes"] if f["title"] == 'Change to "ordered_by"']
    assert fix["edits"][0]["old_text"] == '"orderd_by"'


def test_a_name_that_is_wrong_but_close_to_nothing_has_no_fix_but_is_still_underlined(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Person(Entity):
            _meta = Entity.Meta(indexes=["zzzzzz"])
            name: str
        """,
    )

    (error,) = report()["diagnostics"]
    assert error["fixes"] == []
    assert (error["line"], error["end_column"] - error["column"]) == (
        6,
        len('"zzzzzz"'),
    )


def test_a_relation_has_a_hint_with_the_name_of_its_edge_back(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from typing import Annotated

        from pangloss_models import Entity, RelationConfig


        class Place(Entity):
            pass


        class Person(Entity):
            name: str
            born_in: Place
            lived_in: Annotated[list[Place], RelationConfig(reverse_name="residents")]
        """,
    )

    hints = report()["hints"]
    assert set(hints) == {"Person.born_in", "Person.lived_in"}
    assert hints["Person.born_in"]["label"] == "⇄ born_in_reverse"
    assert hints["Person.lived_in"]["label"] == "⇄ residents"
    assert "`residents` runs back" in hints["Person.lived_in"]["tooltip"]


REFERENCES = """
    from pangloss_models import Document, Entity, ReifiedRelation


    class Place(Entity):
        pass


    class Agent(Entity):
        pass


    class Person(Agent):
        born_in: Place


    class Group(Agent):
        pass


    class InRole[T](ReifiedRelation[T]):
        target: list[T]


    class Statement(Document):
        about: Agent
        involves: list[InRole[Person]]
"""


def line_of(text: str) -> int:
    """The line of the first line of REFERENCES that has this text, counting the empty first line as 1"""
    return next(
        number for number, line in enumerate(REFERENCES.splitlines(), 1) if text in line
    )


def places(model: str) -> dict[str, tuple]:
    return {
        r["label"]: (r["via"], r["line"], r["column"], r["end_column"])
        for r in report()["references"].get(model, [])
    }


def test_the_fields_that_can_hold_a_model_are_listed_at_their_names(project: Path):
    write(project, "fakeapp/models.py", REFERENCES)

    assert places("Place") == {
        "Person.born_in": (None, line_of("born_in: Place"), 4, 11)
    }


def test_a_field_that_goes_to_a_parent_class_can_hold_the_children(project: Path):
    write(project, "fakeapp/models.py", REFERENCES)

    # (`about: Agent` holds a Person or a Group, and says so; `involves` goes to Person alone)
    assert set(places("Person")) == {"Statement.about", "Statement.involves"}
    assert places("Person")["Statement.about"][0] == "Agent"
    assert places("Person")["Statement.involves"][0] is None
    assert set(places("Group")) == {"Statement.about"}
    assert set(places("Agent")) == {"Statement.about"}


def test_a_model_nothing_points_at_has_no_entry(project: Path):
    write(project, "fakeapp/models.py", REFERENCES)

    assert "Statement" not in report()["references"]


def test_the_summary_of_a_model_has_its_docstring_indexes_and_the_classes_above_it(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Agent(Entity):
            pass


        class Person(Agent):
            \"\"\"Someone in the sources.

            More than the first paragraph.\"\"\"

            _meta = Entity.Meta(indexes=["name"])
            name: str
        """,
    )

    models = report()["schema"]["models"]
    assert models["Person"]["doc"] == "Someone in the sources."
    assert models["Person"]["indexes"] == ["name"]
    assert models["Person"]["above"] == ["Agent"]
    assert models["Agent"]["doc"] is None


def test_a_reverse_name_that_is_a_field_of_the_target_is_underlined_at_the_name(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from typing import Annotated

        from pangloss_models import Entity, RelationConfig


        class Place(Entity):
            name: str


        class Person(Entity):
            born_in: Annotated[Place, RelationConfig(reverse_name="name")]
        """,
    )

    (error,) = report()["diagnostics"]
    assert error["severity"] == "error"
    assert "Person.born_in" in error["message"]
    assert (error["line"], error["end_column"] - error["column"]) == (
        12,
        len('"name"'),
    )


def test_an_unknown_meta_option_is_underlined_at_its_keyword_with_the_nearest_as_a_fix(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Person(Entity):
            _meta = Entity.Meta(
                abstract=False, create_on_refrence=True
            )
        """,
    )

    (error,) = report()["diagnostics"]
    assert (
        "has no option 'create_on_refrence' (in the class Person)" in error["message"]
    )
    assert (error["line"], error["column"], error["end_column"]) == (7, 24, 42)
    (fix,) = error["fixes"]
    assert fix["title"] == "Change to `create_on_reference`"
    (edit,) = fix["edits"]
    assert (edit["old_text"], edit["new_text"]) == (
        "create_on_refrence",
        "create_on_reference",
    )


def test_a_renamed_meta_option_is_offered_its_new_name(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Person(Entity):
            _meta = Entity.Meta(create_inline=True)
        """,
    )

    (error,) = report()["diagnostics"]
    assert "It is now 'create_on_reference'" in error["message"]
    assert (error["line"], error["column"]) == (6, 24)
    (fix,) = error["fixes"]
    assert fix["edits"][0]["new_text"] == "create_on_reference"


def test_an_unknown_meta_option_close_to_nothing_is_underlined_with_no_fix(
    project: Path,
):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Person(Entity):
            _meta = Entity.Meta(zzzzqqq=True)
        """,
    )

    (error,) = report()["diagnostics"]
    assert (error["line"], error["column"], error["end_column"]) == (6, 24, 31)
    assert error["fixes"] == []


def test_a_second_class_of_a_name_is_reported_where_it_is_declared(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import EdgeModel, Entity


        class Likelihood(EdgeModel):
            weight: float


        class Likelihood(Entity):
            pass
        """,
    )

    (error,) = report()["diagnostics"]
    assert "Two classes are named Likelihood" in error["message"]
    assert error["line"] == 9
