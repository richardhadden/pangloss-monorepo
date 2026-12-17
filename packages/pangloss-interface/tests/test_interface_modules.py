"""Interface modules: found, made, copied into the working directory, and checked against the models"""

import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pangloss_interface import cli as interface_cli
from pangloss_interface.modules import (
    InterfaceModule,
    Manifest,
    declared_names,
    discover,
    problems,
)
from pangloss_interface.runtime import find_runtime
from pangloss_interface.scaffold import module_files
from pangloss_interface.workspace import prepare, working_directory
from typer.testing import CliRunner

runner = CliRunner()


@pytest.fixture
def apps(tmp_path, monkeypatch):
    """Two apps in a temporary directory: `withmod` has an interface module, `plain` does not"""
    for name in ("withmod", "plain"):
        package = tmp_path / "src" / name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path / "src"))
    yield tmp_path / "src"
    for name in [n for n in sys.modules if n.split(".")[0] in ("withmod", "plain")]:
        del sys.modules[name]


def make_module(app_directory, app="withmod"):
    for name, text in module_files(app).items():
        path = app_directory / app / "interface" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def test_scaffold_files_are_for_the_app_and_have_the_peer_versions():
    files = module_files("my_app")
    assert set(files) >= {
        "package.json",
        "tsconfig.json",
        "README.md",
        "src/index.ts",
        "src/components/ExampleCard.tsx",
        "src/components/ExampleCard.test.tsx",
    }
    package = json.loads(files["package.json"])
    assert package["name"] == "@pangloss-module/my_app"
    assert {
        "solid-js",
        "@solidjs/web",
        "@solidjs/router",
        "@pangloss/interface-core",
    } <= set(package["peerDependencies"])
    assert 'name: "my_app"' in files["src/index.ts"]
    assert "{{app}}" not in "".join(files.values())


def test_without_the_example_the_manifest_names_nothing_that_is_not_there():
    files = module_files("my_app", with_example=False)
    assert not any("ExampleCard" in name for name in files)
    assert "ExampleCard" not in files["src/index.ts"]


def test_an_app_is_found_if_it_has_the_folder_with_a_package_json(apps):
    make_module(apps)
    found = discover(["plain", "withmod", "not_installed_at_all"])
    assert [m.app for m in found] == ["withmod"]
    assert found[0].package_name == "@pangloss-module/withmod"


def manifests(**given):
    return {"withmod": Manifest(name="withmod", components=("Page", "Card"), **given)}


def exported(label_template=None, **meta):
    return {
        "models": {
            "Manuscript": {
                **({"labelTemplate": label_template} if label_template else {}),
                "interfaceMeta": {
                    "colour": None,
                    "listPage": None,
                    "itemPage": None,
                    "viewCard": None,
                    "editCard": None,
                    "collapse": None,
                    **meta,
                },
            }
        }
    }


@pytest.fixture
def module(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"peerDependencies": {"@pangloss/interface-core": "*"}})
    )
    return InterfaceModule("withmod", tmp_path)


def test_a_reference_to_a_component_that_exists_is_fine(module):
    ref = {"module": "withmod", "name": "Page"}
    assert problems([module], manifests(), exported(itemPage=ref)) == []


def test_a_reference_to_an_app_without_a_module_or_a_missing_key_says_so(module):
    wrong_app = problems(
        [module], manifests(), exported(itemPage={"module": "plain", "name": "Page"})
    )
    assert "Manuscript.item_page 'plain:Page'" in wrong_app[0]
    assert "pangloss interface new-module plain" in wrong_app[0]
    wrong_key = problems(
        [module], manifests(), exported(viewCard={"module": "withmod", "name": "Cardd"})
    )
    assert "'Cardd' is not in the components of withmod (Page, Card)" in wrong_key[0]


def test_a_named_collapse_rule_must_be_in_the_collapse_rules_of_the_module(module):
    rule = {"module": "withmod", "name": "oneLikely"}
    given = manifests(collapse_rules=("oneLikely",))
    assert problems([module], given, exported(collapse=rule)) == []
    assert problems([module], given, exported(collapse=True)) == []
    conditions = {"blocking": [], "hidden": ["note"], "when": {}}
    assert problems([module], manifests(), exported(collapse=conditions)) == []
    missing = problems([module], manifests(), exported(collapse=rule))
    assert "Manuscript.collapse 'withmod:oneLikely'" in missing[0]
    assert "not in the collapseRules of withmod (none)" in missing[0]
    no_app = problems(
        [module], manifests(), exported(collapse={"module": "plain", "name": "x"})
    )
    assert "no installed app 'plain'" in no_app[0]


def test_a_label_formatter_must_be_in_the_label_formatters_of_its_apps_module(module):
    formatter = {"formatter": "withmod:seal"}
    given = manifests(label_formatters=("seal",))
    assert problems([module], given, exported(label_template=formatter)) == []
    # (a template is no formatter: nothing to look up)
    templates = {"alternatives": ["{name}"]}
    assert problems([module], manifests(), exported(label_template=templates)) == []
    missing = problems([module], manifests(), exported(label_template=formatter))
    assert missing == [
        "Manuscript.label_template Formatter('withmod:seal'): 'seal' is not in the labelFormatters of withmod (none)"
    ]
    no_app = problems(
        [module], given, exported(label_template={"formatter": "plain:seal"})
    )
    assert len(no_app) == 1
    assert "Formatter('plain:seal')" in no_app[0]
    assert "no installed app 'plain' has an interface module" in no_app[0]


def test_a_manifest_keeps_the_names_of_its_label_formatters_and_they_cannot_be_disabled():
    read = Manifest.from_data({"name": "m", "labelFormatters": ["date"]})
    assert read.label_formatters == ("date",)
    assert read.contributions == ()


def test_a_manifest_must_carry_its_apps_name_and_be_readable(module):
    bad = {"withmod": Manifest(name="other")}
    assert "has to be the app's" in problems([module], bad, exported())[0]
    assert "could not be read" in problems([module], {}, exported())[0]


def test_routes_name_components_and_do_not_take_the_address_of_a_type(module):
    wrong = manifests(routes=({"path": "/Manuscript/chart", "component": "Nope"},))
    found = problems([module], wrong, exported())
    assert any("names component 'Nope'" in f for f in found)
    assert any("read as the type 'Manuscript'" in f for f in found)
    fine = manifests(routes=({"path": "/withmod/chart", "component": "Page"},))
    assert problems([module], fine, exported()) == []


def test_requirements_must_be_installed_and_must_not_circle(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"peerDependencies": {"@pangloss/interface-core": "*"}})
    )
    a, b = InterfaceModule("a", tmp_path), InterfaceModule("b", tmp_path)
    data = {
        "a": Manifest("a", requires=("b",)),
        "b": Manifest("b", requires=("a",)),
    }
    assert any("in a circle" in f for f in problems([a, b], data, exported()))
    assert any(
        "requires 'zzz'" in f
        for f in problems([a], {"a": Manifest("a", requires=("zzz",))}, exported())
    )


def test_prepare_copies_the_modules_and_lists_them_and_forgets_those_that_go(
    apps, tmp_path
):
    make_module(apps)
    (apps / "withmod" / "interface" / "node_modules").mkdir()
    (apps / "withmod" / "interface" / "node_modules" / "x.js").write_text("")
    project_root = tmp_path / "project"
    modules = discover(["withmod"])
    prepare(project_root, {"models": {}, "enums": {}}, modules)
    directory = working_directory(project_root)
    assert (directory / "modules/withmod/src/index.ts").is_file()
    assert not (directory / "modules/withmod/node_modules").exists()
    package = json.loads((directory / "package.json").read_text())
    assert package["workspaces"][-1] == "modules/*"
    generated = (directory / "interface-app/src/generated/modules.ts").read_text()
    assert 'import module0 from "../../../modules/withmod/src/index";' in generated
    assert "modules: ModuleManifest[] = [module0]" in generated
    assert (
        '@source "../../../modules";'
        in (directory / "interface-app/src/generated/sources.css").read_text()
    )

    # (no longer installed: its files go, and the workspace is the package's again)
    prepare(project_root, {"models": {}, "enums": {}}, [])
    assert not (directory / "modules/withmod/src/index.ts").exists()
    assert (
        "modules/*"
        not in json.loads((directory / "package.json").read_text())["workspaces"]
    )
    assert "= [];" in (directory / "interface-app/src/generated/modules.ts").read_text()


def test_nothing_is_rewritten_when_nothing_has_changed(apps, tmp_path):
    make_module(apps)
    modules = discover(["withmod"])
    prepare(tmp_path, {"models": {}, "enums": {}}, modules)
    again = prepare(tmp_path, {"models": {}, "enums": {}}, modules)
    assert again.written == [] and again.removed == []


@pytest.fixture
def project(tmp_path, apps):
    settings = SimpleNamespace(INSTALLED_APPS=["withmod", "plain"])
    return SimpleNamespace(
        location=SimpleNamespace(root=tmp_path),
        require_settings=lambda: settings,
        settings_error=None,
    )


def test_new_module_makes_the_folder_and_will_not_overwrite_it(project, apps):
    first = runner.invoke(interface_cli.cli, ["new-module", "withmod"], obj=project)
    assert first.exit_code == 0, first.output
    assert (apps / "withmod/interface/src/index.ts").is_file()
    assert 'InterfaceMeta(view_card="withmod:ExampleCard")' in first.output
    again = runner.invoke(interface_cli.cli, ["new-module", "withmod"], obj=project)
    assert again.exit_code != 0 and "exists" in again.output
    # --force writes only what is missing
    (apps / "withmod/interface/src/index.ts").write_text("// mine\n")
    (apps / "withmod/interface/README.md").unlink()
    runner.invoke(interface_cli.cli, ["new-module", "withmod", "--force"], obj=project)
    assert (apps / "withmod/interface/src/index.ts").read_text() == "// mine\n"
    assert (apps / "withmod/interface/README.md").is_file()


def test_new_module_refuses_an_app_that_is_not_installed(project):
    result = runner.invoke(interface_cli.cli, ["new-module", "nope"], obj=project)
    assert result.exit_code != 0 and "INSTALLED_APPS" in result.output


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_manifests_are_read_through_vite_in_node(apps, tmp_path):
    """A real run: a module made by `new-module` is copied into the working directory and its
    manifest read by Vite's loader (needs the packages installed in the package's `js/`)"""
    from pangloss_interface.modules import read_manifests
    from pangloss_interface.paths import JS_ROOT

    if not (JS_ROOT / "node_modules").is_dir():
        pytest.skip("the packages are not installed: npm install in js/")
    make_module(apps)
    modules = discover(["withmod"])
    # (the package's own workspace is the working directory, with the module beside it)
    directory = tmp_path / "work"
    shutil.copytree(
        JS_ROOT,
        directory,
        ignore=shutil.ignore_patterns("dist", "node_modules"),
    )
    shutil.copytree(apps / "withmod" / "interface", directory / "modules" / "withmod")
    (directory / "node_modules").symlink_to(JS_ROOT / "node_modules")
    found = read_manifests(find_runtime(), directory, modules)
    assert found["withmod"].name == "withmod"
    assert found["withmod"].components == ("ExampleCard",)
    assert found["withmod"].collapse_rules == ()
    assert found["withmod"].console_actions == ()
    assert found["withmod"].label_formatters == ()


def test_a_manifest_keeps_the_names_of_its_console_actions():
    from pangloss_interface.modules import Manifest

    read = Manifest.from_data({"name": "m", "consoleActions": ["Review", "Share"]})
    assert read.console_actions == ("Review", "Share")
    assert Manifest.from_data({"name": "m"}).console_actions == ()


def test_npm_ranges_as_peer_dependencies_are_understood():
    from pangloss_interface.modules import satisfies

    yes = [
        ("0.1.0", "*"),
        ("0.1.4", "^0.1.0"),
        ("0.1.0", "~0.1.0"),
        ("1.4.0", "^1.2.0"),
        ("0.1.0", ">=0.1.0"),
        ("0.1.0", ">=0.0.5 <0.2.0"),
        ("0.1.0", "0.1.x"),
        ("0.1.0", "^0.2.0 || ^0.1.0"),
        ("0.1.0", "0.1.0"),
    ]
    no = [
        ("0.2.0", "^0.1.0"),
        ("0.1.0", "^0.2.0"),
        ("2.0.0", "^1.2.0"),
        ("0.1.0", ">0.1.0"),
        ("0.1.0", "<0.1.0"),
        ("0.1.0", "0.2.x"),
        ("0.3.0", "~0.1.0"),
        ("0.0.4", "^0.0.3"),
    ]
    for version, wanted in yes:
        assert satisfies(version, wanted), (version, wanted)
    for version, wanted in no:
        assert not satisfies(version, wanted), (version, wanted)


def test_a_module_that_does_not_fit_this_version_of_the_library_is_reported(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"peerDependencies": {"@pangloss/interface-core": "^9.0.0"}})
    )
    module = InterfaceModule("withmod", tmp_path)
    found = problems([module], manifests(), exported(), interface_version="0.1.0")
    assert "needs @pangloss/interface-core ^9.0.0, and this is 0.1.0" in found[0]
    (tmp_path / "package.json").write_text(json.dumps({"peerDependencies": {}}))
    assert (
        "no peerDependencies" in problems([module], manifests(), exported(), "0.1.0")[0]
    )


def test_a_nav_link_inside_the_interface_goes_to_a_type_or_a_module_route(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"peerDependencies": {"@pangloss/interface-core": "*"}})
    )
    module = InterfaceModule("withmod", tmp_path)
    data = manifests(routes=({"path": "/withmod/month/:year", "component": "Page"},))

    def link(href, external=False):
        return {"label": "L", "href": href, "external": external}

    model = exported()
    model["nav"] = {
        "links": [
            link("/"),
            link("/Manuscript?q=x"),
            link("/withmod/month/1500"),
            link("https://example.org", external=True),
            link("/nowhere/at/all"),
        ]
    }
    found = problems([module], data, model, "0.1.0")
    assert len(found) == 1 and "'/nowhere/at/all'" in found[0]


def test_dev_link_uses_the_modules_where_they_are(apps, tmp_path):
    from pangloss_interface.workspace import prepare_linked

    make_module(apps)
    modules = discover(["withmod"])
    linked = prepare_linked(tmp_path, {"models": {}, "enums": {}}, modules)
    root = apps / "withmod" / "interface"
    assert linked.module_roots == [root]
    text = linked.modules.read_text()
    assert json.dumps(str(root / "src" / "index")) in text
    assert "modules: ModuleManifest[] = [module0]" in text
    assert f"@source {json.dumps(str(root))};" in linked.sources.read_text()
    # nothing is copied into the working directory
    assert not (working_directory(tmp_path) / "modules").exists()


def test_a_manifest_keeps_the_names_of_its_item_sections_and_incoming_views():
    read = Manifest.from_data(
        {"name": "m", "itemSections": ["Derived"], "incomingViews": ["ByDate"]}
    )
    assert read.item_sections == ("Derived",)
    assert read.incoming_views == ("ByDate",)
    assert read.contributions == ("Derived", "ByDate")
    assert Manifest.from_data({"name": "m"}).contributions == ()


def test_a_manifest_keeps_the_names_of_its_item_notices_and_a_project_can_disable_one():
    read = Manifest.from_data(
        {"name": "m", "itemSections": ["Derived"], "itemNotices": ["Merges"]}
    )
    assert read.item_notices == ("Merges",)
    assert read.contributions == ("Derived", "Merges")


def test_the_interface_ships_a_module_of_its_own_with_the_merge_pages_and_a_link_to_them():
    from pangloss_interface.config import load_configs

    [module] = discover(["pangloss_interface"])
    assert module.app == "pangloss_interface"
    assert module.package_name == "@pangloss-module/pangloss_interface"
    assert set(declared_names(module, "components")) == {
        "pangloss_interface:ComparePage",
        "pangloss_interface:MergePage",
        "pangloss_interface:MergesPage",
    }
    [(app, config)] = load_configs(["pangloss_interface"])
    assert app == "pangloss_interface"
    [link] = config.nav
    assert (link.label, link.href, link.requires_login) == ("Merges", "/merges", True)


def test_a_manifest_keeps_the_names_of_its_part_actions():
    read = Manifest.from_data({"name": "m", "partActions": ["Confirm"]})
    assert read.part_actions == ("Confirm",)
    assert "Confirm" in read.contributions


def test_a_manifest_keeps_the_names_of_its_result_marks():
    read = Manifest.from_data({"name": "m", "resultMarks": ["StatusFlag"]})
    assert read.result_marks == ("StatusFlag",)
    assert read.contributions == ("StatusFlag",)


def test_a_manifest_keeps_the_names_of_its_list_labels():
    read = Manifest.from_data({"name": "m", "listLabels": ["Similar"]})
    assert read.list_labels == ("Similar",)
    assert read.contributions == ("Similar",)


def test_a_manifest_keeps_the_names_of_its_list_filters():
    read = Manifest.from_data({"name": "m", "listFilters": ["Status"]})
    assert read.list_filters == ("Status",)
    assert read.contributions == ("Status",)


def test_what_a_project_disables_must_be_something_a_module_adds(module):
    given = manifests(
        console_actions=("SortByDate",),
        item_sections=("Derived",),
        incoming_views=("ByDate",),
    )
    fine = {
        **exported(),
        "disabled": ["withmod:SortByDate", "withmod:Derived", "withmod:ByDate"],
    }
    assert problems([module], given, fine) == []
    wrong_key = problems([module], given, {**exported(), "disabled": ["withmod:Page"]})
    assert wrong_key == [
        (
            "InterfaceConfig(disabled=...) 'withmod:Page': 'Page' is not in the consoleActions, newItemActions, newItemFields, editItemFields, itemSections, itemNotices, "
            "incomingViews, resultMarks, partActions, listLabels, listFilters or slots of withmod (SortByDate, Derived, ByDate)"
        )
    ]
    no_app = problems([module], given, {**exported(), "disabled": ["plain:Derived"]})
    assert "no installed app 'plain' has an interface module" in no_app[0]


def test_what_a_module_adds_to_a_named_place_can_be_disabled():
    manifest = Manifest.from_data(
        {"name": "m", "slots": {"admin": ["Jobs"], "other": ["Thing"]}}
    )
    assert manifest.slots == ("Jobs", "Thing")
    assert "Jobs" in manifest.contributions


def test_what_does_not_fit_the_shape_of_a_manifest_is_said_with_its_module_and_place(
    module,
):
    read = Manifest.from_data(
        {
            "name": "withmod",
            "components": ["Page"],
            "shapeProblems": [
                {
                    "path": ["listFilters", "Status", "params"],
                    "problem": "is missing: it should be a list of strings",
                },
                {
                    "path": ["itemSection"],
                    "problem": "is not known here (a manifest has: name, components)",
                },
            ],
        }
    )
    assert problems([module], {"withmod": read}, exported()) == [
        "withmod: listFilters.Status.params: is missing: it should be a list of strings",
        "withmod: itemSection: is not known here (a manifest has: name, components)",
    ]


def test_a_missing_name_is_said_once_as_a_problem_of_shape(module):
    read = Manifest.from_data(
        {
            "components": [],
            "shapeProblems": [
                {"path": ["name"], "problem": "is missing: it should be a string"}
            ],
        }
    )
    assert problems([module], {"withmod": read}, exported()) == [
        "withmod: name: is missing: it should be a string"
    ]


def node_workspace(tmp_path, modules):
    """The package's own JS workspace copied to a temporary directory, with the modules beside it (as
    `test_the_manifests_are_read_through_vite_in_node` does)"""
    from pangloss_interface.paths import JS_ROOT

    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    if not (JS_ROOT / "node_modules").is_dir():
        pytest.skip("the packages are not installed: npm install in js/")
    directory = tmp_path / "work"
    shutil.copytree(
        JS_ROOT, directory, ignore=shutil.ignore_patterns("dist", "node_modules")
    )
    for found in modules:
        shutil.copytree(
            found.root,
            directory / "modules" / found.app,
            ignore=shutil.ignore_patterns("node_modules", "dist"),
        )
    (directory / "node_modules").symlink_to(JS_ROOT / "node_modules")
    return directory


def test_a_manifest_read_in_node_is_checked_against_the_shape_core_gives(
    apps, tmp_path
):
    from pangloss_interface.modules import read_manifests

    make_module(apps)
    index = apps / "withmod" / "interface" / "src" / "index.ts"
    text = index.read_text()
    assert "components: {" in text
    # (as a module would be with its types not checked: a part misnamed, an entry lacking a key)
    index.write_text(
        text.replace(
            "components: {",
            "itemSection: {},\n  listFilters: { Status: { component: () => import('./index') } },\n"
            "  components: {",
        ).replace("defineModule({", "defineModule(<any>{")
    )
    modules = discover(["withmod"])
    directory = node_workspace(tmp_path, modules)
    found = read_manifests(find_runtime(), directory, modules)
    assert found["withmod"].shape_problems == (
        "listFilters.Status.params: is missing: it should be a list of strings",
        "itemSection: is not known here (a manifest has: "
        "name, requires, components, routes, collapseRules, labelFormatters, consoleActions, jsonLinkIn, "
        "newItemActions, newItemFields, editItemFields, itemSections, itemNotices, resultMarks, partActions, "
        "incomingViews, userHref, notOffered, listLabels, listFilters, slots, places)",
        # (every part is loaded: this one loads the manifest itself)
        "listFilters.Status.component: gives no component: the default export of what it loads is an object, "
        "where it should be a component",
    )


def repository_modules():
    """Every interface module in the repository: the packages' and the demo's"""
    from pangloss_interface.modules import MODULE_DIRECTORY, InterfaceModule

    root = Path(__file__).resolve().parents[3]
    found = [
        InterfaceModule(path.parent.name, path)
        for path in sorted(root.glob(f"packages/*/src/*/{MODULE_DIRECTORY}"))
        if (path / "package.json").is_file()
    ]
    demo = root / "pangloss-demo" / "demo_app" / MODULE_DIRECTORY
    if (demo / "package.json").is_file():
        found.append(InterfaceModule("demo_app", demo))
    return found


def test_every_module_in_the_repository_fits_the_shape_of_a_manifest(tmp_path):
    from pangloss_interface.modules import read_manifests

    modules = repository_modules()
    assert len(modules) > 10
    directory = node_workspace(tmp_path, modules)
    found = read_manifests(find_runtime(), directory, modules)
    assert {
        app: manifest.shape_problems
        for app, manifest in found.items()
        if manifest.shape_problems
    } == {}
    # (every module of the repository given at once: every place a part is given to is declared by one of them)
    assert {
        app: manifest.shape_warnings
        for app, manifest in found.items()
        if manifest.shape_warnings
    } == {}
    assert found["pangloss_admin"].places == ("admin",)


def test_a_manifests_warnings_are_said_apart_from_its_problems():
    from pangloss_interface.modules import Manifest, warnings

    manifest = Manifest.from_data(
        {
            "name": "pangloss_derived",
            "places": ["mine"],
            "shapeProblems": [
                {"path": ["slots", "admn"], "problem": "is a place no module draws"}
            ],
            "shapeWarnings": [
                {
                    "path": ["slots", "networkEdge"],
                    "problem": "is a place no installed module draws",
                }
            ],
        }
    )
    assert manifest.places == ("mine",)
    assert manifest.shape_problems == ("slots.admn: is a place no module draws",)
    assert warnings({"pangloss_derived": manifest}) == [
        "pangloss_derived: slots.networkEdge: is a place no installed module draws"
    ]
    assert warnings({"plain": Manifest.from_data({"name": "plain"})}) == []


SLOT_PARTS = {
    "Fine.tsx": "export default function Fine() { return <a href='/x'>x</a>; }\n",
    # (a syntax error, a name its import does not have, a package there is not, and a file there is not)
    "Unparsed.tsx": "export default function Unparsed() { return <a href='/x'>x</a> }}\n",
    "helper.ts": "export const there = 1;\n",
    "Misnamed.tsx": "import { notThere } from './helper';\nexport default function Misnamed() { return <a>{String(notThere)}</a>; }\n",
    "Unresolved.tsx": "import thing from 'no-such-package-of-pangloss';\nexport default function Unresolved() { return <a>{String(thing)}</a>; }\n",
    "Distant.tsx": "import gone from './gone';\nexport default function Distant() { return <a>{String(gone)}</a>; }\n",
    # (a `live()` feed made at the top of the file: it runs in the application, not outside it)
    "Live.tsx": (
        "import { live } from '@solidjs/web/server-functions';\n"
        "export const feed = live(async function* () { yield 1; });\n"
        "export default function Live() { return <a>live</a>; }\n"
    ),
    # (something else thrown as it is loaded: not known to be the module's fault, nor known not to be)
    "Throws.tsx": "throw new Error('the top of this file throws');\nexport default function Throws() { return <a>x</a>; }\n",
}


def test_a_part_that_cannot_be_imported_is_a_problem_and_one_that_runs_only_in_the_application_is_not(
    apps, tmp_path
):
    from pangloss_interface.modules import read_manifests

    make_module(apps)
    source = apps / "withmod" / "interface" / "src"
    for name, text in SLOT_PARTS.items():
        (source / "parts" / name).parent.mkdir(exist_ok=True)
        (source / "parts" / name).write_text(text)
    parts = [Path(name).stem for name in SLOT_PARTS if name.endswith(".tsx")]
    index = source / "index.ts"
    index.write_text(
        index.read_text().replace(
            "  routes: [",
            "  slots: { nav: {\n"
            + "".join(
                f"    {part}: () => import('./parts/{part}'),\n" for part in parts
            )
            + "  } },\n  routes: [",
        )
    )
    modules = discover(["withmod"])
    directory = node_workspace(tmp_path, modules)
    found = read_manifests(find_runtime(), directory, modules)["withmod"]
    said = {
        problem.split(":")[0].removeprefix("slots.nav."): problem
        for problem in found.shape_problems
    }
    assert sorted(said) == [
        "Distant",
        "Unparsed",
        "Unresolved",
        "src/parts/Misnamed.tsx",
    ]
    assert said["Unparsed"].startswith(
        "slots.nav.Unparsed: could not be loaded: Unexpected token"
    )
    assert "Unparsed.tsx" in said["Unparsed"]
    assert "no-such-package-of-pangloss" in said["Unresolved"]
    assert "./gone" in said["Distant"]
    # (Vite's loader gives a name a file does not export as undefined: found in what it compiled)
    assert said["src/parts/Misnamed.tsx"] == (
        'src/parts/Misnamed.tsx: imports "notThere" from "./helper.ts", which does not export it'
    )
    # (Live runs only in the application: passed over)
    assert found.shape_warnings == (
        "slots.nav.Throws: threw as it was loaded, outside the application (it may work in it, or be wrong): "
        "the top of this file throws",
    )


def test_every_part_of_a_module_is_loaded_and_a_name_it_imports_that_is_not_exported_is_found(
    apps, tmp_path
):
    """Not only the parts given to named places: a component, a console action, an item section. A broken import
    deep in a part (a file that is there, importing one that is not), a stylesheet that is not there (which the type
    check cannot see), and a name imported from a file, or from core, that does not export it"""
    from pangloss_interface.modules import read_manifests

    make_module(apps)
    source = apps / "withmod" / "interface" / "src"
    (source / "parts").mkdir(exist_ok=True)
    parts = {
        "helper.ts": "export const there = 1;\n",
        "deep.ts": "import gone from './gone';\nexport const deep = gone;\n",
        "Deep.tsx": "import { deep } from './deep';\nexport default function Deep() { return <a>{String(deep)}</a>; }\n",
        "Styled.tsx": "import './missing.css';\nexport default function Styled() { return <a>x</a>; }\n",
        "Misnamed.tsx": (
            "import { notThere, there } from './helper';\n"
            "import { noSuchThingInCore } from '@pangloss/interface-core';\n"
            "export default function Misnamed() { return <a>{String(notThere)}{there}{String(noSuchThingInCore)}</a>; }\n"
        ),
        "Fine.tsx": "import { there } from './helper';\nexport default function Fine() { return <a>{there}</a>; }\n",
    }
    for name, text in parts.items():
        (source / "parts" / name).write_text(text)
    index = source / "index.ts"
    index.write_text(
        index.read_text()
        .replace(
            "components: {",
            "components: {\n    Deep: () => import('./parts/Deep'),\n    Fine: () => import('./parts/Fine'),",
        )
        .replace(
            "  routes: [",
            "  consoleActions: { Styled: { loggedIn: true, load: () => import('./parts/Styled') } },\n"
            "  itemSections: { Misnamed: () => import('./parts/Misnamed') },\n"
            "  routes: [",
        )
    )
    modules = discover(["withmod"])
    directory = node_workspace(tmp_path, modules)
    found = read_manifests(find_runtime(), directory, modules)["withmod"]
    said = {problem.split(": ")[0]: problem for problem in found.shape_problems}
    assert sorted(said) == [
        "components.Deep",
        "consoleActions.Styled.load",
        "src/parts/Misnamed.tsx",
    ]
    assert "./gone" in said["components.Deep"]
    assert "missing.css" in said["consoleActions.Styled.load"]
    notthere, core = [
        p for p in found.shape_problems if p.startswith("src/parts/Misnamed.tsx")
    ]
    assert notthere == (
        'src/parts/Misnamed.tsx: imports "notThere" from "./helper.ts", which does not export it'
    )
    assert core.startswith(
        'src/parts/Misnamed.tsx: imports "noSuchThingInCore" from "'
    ) and core.endswith('interface-core/src/index.ts", which does not export it')
    assert found.shape_warnings == ()


def test_a_place_a_module_reads_by_name_that_it_does_not_declare_is_found(
    apps, tmp_path
):
    """`useModules().slot("name")` with the name written out, in a file a part loads: a place no module declares is a
    problem; one another module declares is a warning; one the module declares, or core's, is nothing"""
    from pangloss_interface.modules import read_manifests

    make_module(apps)
    source = apps / "withmod" / "interface" / "src"
    (source / "parts").mkdir(exist_ok=True)
    (source / "parts" / "Reads.tsx").write_text(
        "import { useModules } from '@pangloss/interface-core';\n"
        "export default function Reads() {\n"
        "  const modules = useModules();\n"
        '  const parts = [...modules.slot("undeclaredPlace"), ...modules.slot("ownPlace"), ...modules.slot("nav")];\n'
        '  const again = modules.slot("undeclaredPlace");\n'
        "  return <a>{parts.length + again.length}</a>;\n"
        "}\n"
    )
    index = source / "index.ts"
    index.write_text(
        index.read_text()
        .replace(
            "components: {",
            "components: {\n    Reads: () => import('./parts/Reads'),",
        )
        .replace("  routes: [", '  places: ["ownPlace"],\n  routes: [')
    )
    modules = discover(["withmod"])
    directory = node_workspace(tmp_path, modules)
    found = read_manifests(find_runtime(), directory, modules)["withmod"]
    assert found.shape_problems == (
        'src/parts/Reads.tsx: reads the place "undeclaredPlace", which its manifest does not declare: add it to '
        "`places`",
    )
    assert found.shape_warnings == ()
