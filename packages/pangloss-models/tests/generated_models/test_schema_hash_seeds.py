"""The generated models are the same in every process, whatever the hash seed.

The options of a relation are a set, whose order differs from one process to the next (hash randomisation). Where a
union is built by going through one without sorting it, the order of its members differs too, and with it the JSON
schema (the order of `oneOf`, and the numbers pydantic gives two classes of the same name, `..._Update__1`,
`..._Update__2`, by which it meets first). The SDK's build compares the schemas a client makes with the server's, in
two processes: so they must not depend on the seed. Here the same models are made in subprocesses under several
seeds, and their schemas, exactly as pydantic gives them, compared."""

import json
import os
import subprocess
import sys
import textwrap

SCRIPT = textwrap.dedent(
    """
    import hashlib, json, sys, typing

    from pangloss_core import ClientSettings
    from pangloss_models import Document, Entity, ModelRegistry, ReifiedRelation, initialise

    ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api")


    class Person(Entity):
        _meta = Entity.Meta(create_on_reference=True, create_with_id=True)


    class Group(Entity):
        pass


    class Monastery(Entity):
        pass


    class Animal(Entity):
        pass


    class Ship(Entity):
        pass


    class Angel(Entity):
        pass


    class InRole[T](ReifiedRelation[T]):
        role: str


    class Event(Document):
        participants: list[InRole[Person | Group | Monastery | Animal | Ship | Angel]]
        led_by: InRole[Person | Group | Monastery | Animal | Ship | Angel] | None = None


    initialise()
    found = {}
    for model in sorted(ModelRegistry._models, key=lambda m: m.__qualname__):
        for kind in ("Create", "Update", "HeadView", "EditView", "ReferenceView", "ReferenceSet"):
            made = getattr(model, kind, None)
            if made is not None and "<locals>" not in model.__qualname__:
                found[f"{model.__qualname__}.{kind}"] = made.model_json_schema(by_alias=True)
    print("SCHEMAS:" + json.dumps(found, default=str))
    """
)


def schemas_under(seed: int) -> dict:
    environment = {**os.environ, "PYTHONHASHSEED": str(seed)}
    environment = {
        k: v for k, v in environment.items() if not k.startswith("PANGLOSS_")
    }
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        capture_output=True,
        text=True,
        env=environment,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    line = next(l for l in result.stdout.splitlines() if l.startswith("SCHEMAS:"))
    return json.loads(line.removeprefix("SCHEMAS:"))


def test_the_schemas_do_not_depend_on_the_hash_seed():
    first = schemas_under(0)
    assert "Event.Update" in first
    for seed in (1, 2, 3, 4):
        other = schemas_under(seed)
        different = sorted(k for k in first if first[k] != other.get(k))
        assert not different, f"under PYTHONHASHSEED={seed}: {different}"
