"""The demo's tour (`pangloss-demo/pages/10-Tour.tsx`) links to the lists of the types it names, and leaves out a name
that is no model: a model renamed or removed would lose its link without a word. These are its names held to the
classes of the demo's models, read from the source (nothing of the demo is imported: its settings are its own)"""

import ast
import re
from pathlib import Path

DEMO = Path(__file__).resolve().parents[3] / "pangloss-demo"
TOUR = DEMO / "pages" / "10-Tour.tsx"

# (`types: ["Factoid", "Source"]`, the one place in the page where a model is named)
TYPES = re.compile(r"\btypes:\s*\[([^\]]*)\]")
NAME = re.compile(r"""["']([A-Za-z_]\w*)["']""")


def tour_names() -> set[str]:
    text = TOUR.read_text(encoding="utf-8")
    return {name for listed in TYPES.findall(text) for name in NAME.findall(listed)}


def demo_models() -> set[str]:
    """The classes the demo declares, and the entities of its typologies (`TypologyMeta(name="OfficeType")`)"""
    found: set[str] = set()
    for path in sorted((DEMO / "demo_app").glob("models*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ClassDef):
                found.add(node.name)
            elif (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", getattr(node.func, "attr", None))
                == "TypologyMeta"
            ):
                for keyword in node.keywords:
                    if keyword.arg == "name" and isinstance(
                        keyword.value, ast.Constant
                    ):
                        found.add(keyword.value.value)
    return found


def test_the_tour_names_types():
    # (the pattern still finds the names: a change to how the page writes them would otherwise pass unseen)
    assert {"Factoid", "Person", "OfficeType"} <= tour_names()


def test_every_type_the_tour_names_is_a_model_of_the_demo():
    assert tour_names() - demo_models() == set()
