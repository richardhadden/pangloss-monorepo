"""The table of every setting the framework's apps declare, in implementation_docs/settings.md, is made from their
declarations (`pangloss_core.app_settings`): it must say what they say. To write it again:

    uv run python packages/pangloss-testing/tests/test_settings_table.py

No database."""

import sys
from pathlib import Path

from pangloss_core.app_settings import app_rows, markdown

ROOT = Path(__file__).parents[3]
PAGE = ROOT / "implementation_docs" / "settings.md"
BEGIN = "<!-- every app's setting: made by packages/pangloss-testing/tests/test_settings_table.py -->\n"
END = "<!-- end of every app's setting -->\n"


def framework_apps() -> list[str]:
    """Every package of the framework with a `settings.py` (those that declare nothing are left out of the table)"""
    return sorted(
        path.parent.name
        for path in ROOT.glob("packages/*/src/*/settings.py")
        if path.parent.name not in {"pangloss_core", "pangloss_sdk"}
    )


def table() -> str:
    found = app_rows(framework_apps())
    # (one name, one declaration: a name two apps declare would be refused in a project with both)
    names = [row.name for row in found]
    assert len(names) == len(set(names)), sorted(n for n in names if names.count(n) > 1)
    return markdown(found)


def written() -> str:
    text = PAGE.read_text()
    assert BEGIN in text and END in text, f"{PAGE} has lost its markers"
    return text.split(BEGIN, 1)[1].split(END, 1)[0]


def test_the_docs_list_every_setting_the_framework_s_apps_declare():
    assert written() == table(), (
        "implementation_docs/settings.md does not list the settings the apps declare: run "
        "`uv run python packages/pangloss-testing/tests/test_settings_table.py`"
    )


def test_every_app_with_a_settings_module_declares_something():
    """(a `settings.py` of an app that declares nothing is a sign that its settings are read some other way)"""
    empty = [app for app in framework_apps() if not app_rows([app])]
    assert empty == []


if __name__ == "__main__":
    text = PAGE.read_text()
    before, rest = text.split(BEGIN, 1)
    after = rest.split(END, 1)[1]
    PAGE.write_text(before + BEGIN + table() + END + after)
    sys.exit(0)
