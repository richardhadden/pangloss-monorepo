"""When the models are not what the migrations come to and no change is found (a key of the export that the diff does
not compare and is not said to be not data: a fault of Pangloss, as `writtenByPeople` was), `makemigrations` and
`pangloss check` say what differs, by model and key, rather than nothing."""

import json
from pathlib import Path

import pytest
from pangloss_models.migrations import snapshot as snapshot_module
from test_migrations_cli import (  # noqa: F401  (fixtures)
    clean_registry,
    data_is_readable,
    invoke,
    models_project,
    set_models,
    V1,
)


@pytest.fixture
def project_dir(models_project: Path) -> Path:  # noqa: F811
    return models_project


def add_a_key_not_compared(monkeypatch) -> None:
    """The export gains a key that nothing classifies and the diff does not compare (after the migrations were made)"""
    exported = snapshot_module.export_models

    def with_a_new_key():
        result = exported()
        for model in result["models"].values():
            model["somethingNew"] = True
        return result

    monkeypatch.setattr(snapshot_module, "export_models", with_a_new_key)


def test_makemigrations_names_what_differs_when_it_finds_no_change(
    project_dir: Path, monkeypatch
):
    assert invoke("makemigrations")[0] == 0
    set_models(project_dir, V1)
    add_a_key_not_compared(monkeypatch)
    exit_code, output = invoke("makemigrations")
    assert exit_code == 0, output
    assert "No changes" in output
    assert "the server will not start" in output
    assert "The model Person: 'somethingNew' is true in the models" in output
    # (CI's check fails on it, as the server would)
    set_models(project_dir, V1)
    exit_code, output = invoke("makemigrations", "--check")
    assert exit_code == 1, output


def test_check_names_what_differs_when_no_change_is_found(
    project_dir: Path, monkeypatch
):
    assert invoke("makemigrations")[0] == 0
    set_models(project_dir, V1)
    add_a_key_not_compared(monkeypatch)
    exit_code, output = invoke("check", "--json")
    assert exit_code == 0, output
    (warning,) = json.loads(output.strip().rsplit("\n", 1)[-1])["diagnostics"]
    assert warning["severity"] == "warning"
    assert "The model Person: 'somethingNew'" in warning["message"]


def test_the_start_up_check_names_the_model_and_the_key():
    from pangloss_models.migrations.startup import not_what_migrations_come_to

    state = {"models": {"Person": {"name": "Person", "kind": "Entity"}}, "enums": {}}
    models = {
        "models": {
            "Person": {"name": "Person", "kind": "Entity", "somethingNew": True}
        },
        "enums": {},
    }
    sentence = not_what_migrations_come_to(state, models)
    assert sentence.startswith("The models are not what the migrations come to")
    assert (
        "The model Person: 'somethingNew' is true in the models, and not in the migrations"
        in sentence
    )
