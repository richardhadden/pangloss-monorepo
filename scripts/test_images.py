"""The Docker images the tests run their databases in, as `pangloss_testing.backends` names them, one `name=image` a
line (`memgraph=memgraph/memgraph-mage:3.15.0`): what CI pulls (`.github/workflows/tests.yml.disabled`, not turned on yet), so it cannot drift from
the tests. `--github-output` writes them as step outputs (`memgraph`, `neo4j`) to the file `$GITHUB_OUTPUT` names"""

import os
import sys

from pangloss_testing.backends import BACKENDS


def lines() -> list[str]:
    return [f"{name}={backend.image}" for name, backend in sorted(BACKENDS.items())]


if __name__ == "__main__":
    text = "\n".join(lines()) + "\n"
    if "--github-output" in sys.argv:
        with open(os.environ["GITHUB_OUTPUT"], "a") as file:
            file.write(text)
    sys.stdout.write(text)
