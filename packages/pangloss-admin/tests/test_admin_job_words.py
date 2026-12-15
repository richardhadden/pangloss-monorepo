"""Every admin job of the packages here has its words in its package's `ui.jsonc`, in each language the file has: its
title, each option's label and each value of a fixed choice (`kinds.py`: an app needs no interface code for a job,
only the words). The counts are what a run gives, so each package checks its own (pangloss-compare's
`test_compare_admin_words.py`)"""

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
            "jobs": [kind.describe() for kind in kinds.values()],
        }
print(json.dumps(found))
"""

# (a choice whose values are the names of what is installed, not words: the parts of similarity)
NAMED_VALUES = {("vectors_rebuild", "part")}


def described() -> dict:
    done = subprocess.run(
        [sys.executable, "-c", DESCRIBE], capture_output=True, text=True, check=True
    )
    return json.loads(done.stdout)


def test_every_admin_job_has_its_words_in_each_language_of_its_package():
    found = described()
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
                if option["type"] == "choice" and (name, option["name"]) not in (
                    NAMED_VALUES
                ):
                    keys += [f"{name}_{option['name']}_{v}" for v in option["values"]]
            for key in keys:
                lacking = [lang for lang in languages if lang not in ui.get(key, {})]
                if lacking:
                    missing.append(f"{app}: {key} ({', '.join(lacking)})")
    assert not missing, "\n".join(missing)
