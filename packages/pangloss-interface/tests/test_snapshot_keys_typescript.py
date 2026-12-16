"""Every key the TypeScript types say a model, a field, a relation's option or an enum of the export can have is either
a key of the migrations' snapshot that is said to be data or not (`pangloss_models.migrations.snapshot.KEYS`), or one
that only the interface's export adds (`pangloss_interface.meta.export_definitions`), which `export_models()`, and so
a snapshot, never has. (`pangloss-models/tests/migrations/test_migration_snapshot_keys.py` holds the snapshot itself
to `KEYS`; this holds the keys the export may write only sometimes, `writtenByPeople?`, to it as well.)"""

import re
import sys
from pathlib import Path

import pangloss_interface
import pytest
from pangloss_core import ClientSettings
from pangloss_core import settings as core_settings
from pangloss_models import ModelRegistry, export_models, hooks, initialise
from pangloss_models.migrations.snapshot import KEYS
from pangloss_interface.meta import export_definitions

MODELS_TS = (
    Path(pangloss_interface.__file__).parent / "js/interface-core/src/types/models.ts"
)
SUPPORT = Path(__file__).parents[2] / "pangloss-models/tests/support"

# What `export_definitions` adds to `export_models()`, by place: for the interface only, never in a snapshot
INTERFACE_ONLY = {
    "snapshot": {"searchPatterns", "edgePatterns", "projectName", "nav", "disabled"},
    "model": {"interfaceMeta", "extras", "updatable", "standIn", "unconfirmed"},
    "field": {"readOnly"},
}
FIELDS = [
    "FieldBase",
    "LiteralField",
    "ListField",
    "TypeVarField",
    "AnnotatedValueField",
    "EmbeddedField",
    "RelationField",
    "UnknownField",
]


def interface_keys(source: str, name: str) -> set[str]:
    match = re.search(
        rf"export interface {name}(?: extends \w+)? \{{\n(.*?)\n\}}", source, re.DOTALL
    )
    assert match, name
    return set(re.findall(r"^  (\w+)\??:", match.group(1), re.MULTILINE))


def union_keys(source: str, name: str) -> set[str]:
    """The keys of the object types of `export type NAME = | {...} | {...};`"""
    match = re.search(rf"export type {name} =(.*?);\n\n", source, re.DOTALL)
    assert match, name
    return set(re.findall(r"(?:\{|;|^)\s*(\w+)\??:", match.group(1), re.MULTILINE))


@pytest.fixture(scope="module")
def source() -> str:
    return MODELS_TS.read_text()


def classified(place: str) -> set[str]:
    return set(KEYS[place]) | INTERFACE_ONLY.get(place, set())


def test_the_keys_only_the_interface_adds_are_not_in_the_snapshot():
    for place, keys in INTERFACE_ONLY.items():
        assert not keys & set(KEYS[place]), place


def test_every_key_of_a_model_in_typescript_is_classified(source):
    assert interface_keys(source, "ModelDefinition") <= classified("model")
    assert interface_keys(source, "ModelDefinitions") <= classified("snapshot")


def test_every_key_of_a_field_in_typescript_is_classified(source):
    for name in FIELDS:
        assert interface_keys(source, name) <= classified("field"), name


def test_every_key_of_a_relation_option_and_an_enum_in_typescript_is_classified(
    source,
):
    options = union_keys(source, "RelationOption")
    assert {"kind", "type", "edgeModel", "params", "standsInFor"} <= options
    assert options <= classified("option")
    assert interface_keys(source, "ParameterOptions") <= classified("parameter")
    assert interface_keys(source, "EnumDefinition") <= classified("enum")


@pytest.fixture(scope="module")
def exported():
    saved = core_settings.__dict__.get("SETTINGS")
    ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api")
    ModelRegistry._reset()
    sys.path.insert(0, str(SUPPORT))
    extra = lambda model: {"somethingOfAnApp": model.__name__}  # noqa: E731
    hooks.definition_extras.append(extra)
    try:
        import kitchen_sink

        kitchen_sink.declare()
        initialise()
        yield export_models(), export_definitions()
    finally:
        hooks.definition_extras.remove(extra)
        sys.path.remove(str(SUPPORT))
        sys.modules.pop("kitchen_sink", None)
        ModelRegistry._reset()
        if saved is None:
            core_settings.__dict__.pop("SETTINGS", None)
        else:
            core_settings.SETTINGS = saved


def test_what_the_interface_adds_is_only_in_its_export(exported):
    models, definitions = exported
    assert set(definitions) - set(models) <= INTERFACE_ONLY["snapshot"]
    for name, model in definitions["models"].items():
        plain = models["models"][name]
        assert set(model) - set(plain) <= INTERFACE_ONLY["model"], name
        assert not set(plain) & INTERFACE_ONLY["model"], name
        # (what an app adds, `hooks.definition_extras`, is under `extras`, and only there)
        assert model["extras"] == {"somethingOfAnApp": name}
        for field, plain_field in zip(model["fields"], plain["fields"], strict=True):
            assert set(field) - set(plain_field) <= INTERFACE_ONLY["field"]
            assert not set(plain_field) & INTERFACE_ONLY["field"]
