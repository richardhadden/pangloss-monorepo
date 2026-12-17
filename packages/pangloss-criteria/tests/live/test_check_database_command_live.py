"""`pangloss check --database` run as it is run by hand: the real command, in a process of its own, for a project with
`pangloss_vectors` and `pangloss_criteria` installed, against the test database (implementation_docs/vectors.md,
"Rebuild and status"; `pangloss_cli.database_checks`). On an empty database the vectors have never been built, so
a rebuild is due; no description has criteria that do not fit"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import no_type_check

from pangloss_testing.backends import under_test

PANGLOSS = Path(sys.executable).parent / "pangloss"

SETTINGS = """
    from pangloss_core import BaseSettings
    from {package} import {settings_class}
    from pydantic import AnyHttpUrl


    class Settings(BaseSettings[{settings_class}]):
        PROJECT_NAME: str = "Checked"
        BACKEND_CORS_ORIGINS: list = []
        INSTALLED_APPS: list[str] = ["{package}", "pangloss_derived", "pangloss_vectors", "pangloss_criteria"]
        STORAGE: str | None = "{storage}"
        DATABASE: {settings_class} = {settings_class}(
            DB_URL={uri!r}, DB_USERNAME={username!r}, DB_PASSWORD={password!r}, DATABASE_NAME={database!r}
        )
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://example.org/")
        AUTHJWT_SECRET_KEY: str = "a secret for the tests, of a decent length"


    Settings()
"""

MODELS = """
    from pangloss_models import Document, Entity


    class Person(Entity):
        pass


    class Letter(Document):
        sender: Person
"""


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text))


def check(root: Path, *arguments: str) -> tuple[int, str]:
    done = subprocess.run(
        [str(PANGLOSS), "check", *arguments],
        cwd=root,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(root)},
        capture_output=True,
        text=True,
        timeout=300,
    )
    return done.returncode, done.stdout + done.stderr


@no_type_check
def test_the_command_says_a_rebuild_of_the_vectors_is_due_only_when_asked_to_read_the_database(
    tmp_path, clear_database
):
    backend = under_test()
    write(
        tmp_path,
        "checked_site/settings.py",
        SETTINGS.format(
            package=backend.storage.split(":")[0],
            settings_class=backend.settings_class,
            storage=backend.storage,
            uri=backend.uri,
            username=backend.username,
            password=backend.password,
            database=backend.database,
        ),
    )
    write(tmp_path, "checked_site/__init__.py", "")
    write(tmp_path, "letters/__init__.py", "")
    write(tmp_path, "letters/models.py", MODELS)
    write(
        tmp_path,
        "pyproject.toml",
        '[tool.pangloss]\nsettings = "checked_site.settings"\n',
    )
    # (the project's own app, after the framework's)
    settings = tmp_path / "checked_site/settings.py"
    settings.write_text(
        settings.read_text().replace(
            '"pangloss_criteria"]', '"pangloss_criteria", "letters"]'
        )
    )

    code, said = check(tmp_path)
    assert code == 0, said
    assert "vectors:" not in said and "criteria:" not in said

    code, said = check(tmp_path, "--database")
    assert code == 0, said
    assert (
        "warning: vectors: the profile default is due for a rebuild: it has never been built"
        in said
    )
    assert "(`pangloss vectors rebuild`)" in said
    assert "criteria:" not in said
    assert "The models are sound" in said
