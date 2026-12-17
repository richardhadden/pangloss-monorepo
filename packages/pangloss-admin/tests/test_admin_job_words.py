"""Every admin job of the packages here has its words in its package's `ui.jsonc`, in each language the file has: its
title, each option's label, each value of a choice that is a word, and each count it declares (`kinds.py`: an app
needs no interface code for a job, only the words). That the counts a run gives are those declared is each package's
to check where they are made apart from the job (pangloss-compare's `test_compare_admin_words.py`).

(Until 2026-12-17 the counts were not checked here at all, as a run gives them, and the parts of `vectors_rebuild` were
let off whole, so its `all` and three counts of `reconcile_learn` had no words and nothing said so)"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

read_ui_file = pytest.importorskip("pangloss_interface.i18n.files").read_ui_file

# (in a process of its own: importing every package's `admin.py` imports what it needs, and nothing of that should
# stay behind in the process of the tests)
DESCRIBE = """
import importlib.util, json, pkgutil
from pathlib import Path
from pangloss_admin.kinds import job_kinds

found = {}
for module in sorted(pkgutil.iter_modules(), key=lambda module: module.name):
    if not module.name.startswith("pangloss_") or importlib.util.find_spec(module.name + ".admin") is None:
        continue
    kinds = job_kinds([module.name])
    if kinds:
        package = Path(importlib.util.find_spec(module.name).origin).parent
        found[module.name] = {
            "ui": str(package / "translations" / "ui.jsonc"),
            "jobs": [{**kind.describe(), "counts": list(kind.counts)} for kind in kinds.values()],
        }
try:
    from pangloss_vectors.parts import parts
except ImportError:
    parts = list
print(json.dumps({"apps": found, "parts": list(parts())}))
"""

# (a choice whose values are, but for `all`, the names of what is installed, not words: the parts of similarity, as
# vectors' section shows them)
NAMED_VALUES = {("vectors_rebuild", "part")}

# (jobs that give counts and do not declare them yet: in packages another builder had in hand on 2026-12-17. Each
# needs `counts=(...)` on its `JobKind`; their words are there)
UNDECLARED_COUNTS = {"reconcile_learn", "reconcile_suggest", "vectors_rebuild"}


def described() -> dict:
    done = subprocess.run(
        [sys.executable, "-c", DESCRIBE], capture_output=True, text=True, check=True
    )
    return json.loads(done.stdout)


def test_every_admin_job_has_its_words_in_each_language_of_its_package():
    described_now = described()
    found, named = described_now["apps"], set(described_now["parts"])
    assert {"pangloss_admin", "pangloss_compare"} <= set(found)

    missing = []
    for app, of_app in found.items():
        ui = read_ui_file(Path(of_app["ui"]))
        languages = sorted({language for texts in ui.values() for language in texts})
        assert languages, f"{app} has jobs and no words for them"
        for job in of_app["jobs"]:
            name = job["name"]
            keys = [f"{name}_title"]
            for option in job["options"]:
                keys.append(f"{name}_option_{option['name']}")
                if option["type"] == "choice":
                    keys += [
                        f"{name}_{option['name']}_{v}"
                        for v in option["values"]
                        if (name, option["name"]) not in NAMED_VALUES or v not in named
                    ]
            keys += [f"{name}_count_{key}" for key in job["counts"]]
            for key in keys:
                lacking = [lang for lang in languages if lang not in ui.get(key, {})]
                if lacking:
                    missing.append(f"{app}: {key} ({', '.join(lacking)})")
    assert not missing, "\n".join(missing)


def test_every_job_declares_its_counts():
    """(the counts of a job that declares none are not checked above: every job here gives counts)"""
    found = described()["apps"]
    undeclared = {
        job["name"]
        for of_app in found.values()
        for job in of_app["jobs"]
        if not job["counts"]
    }
    assert undeclared == UNDECLARED_COUNTS, (
        "declare the counts (`JobKind(counts=...)`) of: "
        + ", ".join(sorted(undeclared - UNDECLARED_COUNTS))
        + "; and take out of UNDECLARED_COUNTS: "
        + ", ".join(sorted(UNDECLARED_COUNTS - undeclared))
    )


def test_the_counts_of_reconcile_learn_have_their_words():
    """(while `reconcile_learn` declares no counts: they are the keys of `fits.Learnt.counts`, which three lacked)"""
    fits = pytest.importorskip("pangloss_reconcile.fits")
    ui = read_ui_file(Path(fits.__file__).parent / "translations" / "ui.jsonc")
    languages = sorted({language for texts in ui.values() for language in texts})
    missing = [
        f"reconcile_learn_count_{key} ({language})"
        for key in fits.Learnt(dry_run=False, swept=0).counts()
        for language in languages
        if language not in ui.get(f"reconcile_learn_count_{key}", {})
    ]
    assert not missing, "\n".join(missing)
