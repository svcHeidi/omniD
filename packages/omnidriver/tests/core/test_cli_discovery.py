"""What a caller sees before it knows what to run: the stack's records, one refusal shape, and a cases root that is always supplied."""
from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

import pytest

from omnidriver.cli import main
from omnidriver.core.introspection import _catalog_spelled
from omnidriver.core.plugin_discovery import discover_plugins
from omnidriver.core.quantities.errors import PointReferenceError
from omnidriver.core.repository import REPOSITORY_FILE
from omnidriver.core.tutorial_records import TutorialRecordError
from plugins.toy import write_toy_native_case

from cli_refusal import refusal

PLUGIN = "plugins.toy:ToyStack"


def _run(capsys, *argv):
    code = main(list(argv))
    return code, json.loads(capsys.readouterr().out)


@pytest.fixture(autouse=True)
def _no_ambient_cases_root(monkeypatch):
    monkeypatch.delenv("OMNIDRIVER_CASES_ROOT", raising=False)


# -- describe with no record lists the stack --------------------------------------


def test_describe_with_no_entry_lists_the_records_the_scripts_and_the_installed_plugins(capsys):
    code, payload = _run(capsys, "describe", "--plugin", PLUGIN)
    assert code == 0
    (record,) = payload["records"]
    assert record["name"] == "toyTutorial" and record["native_case_relpath"] == "toyTutorial"
    assert set(record) == {"name", "native_case_relpath", "case_signature", "axes", "inputs", "serial_only"}
    assert record["case_signature"] is None
    assert payload["scripts"] == []
    assert payload["capability_manifest"]["utilities"] == {}
    assert payload["installed_plugins"] == sorted(discover_plugins())
    assert payload["plugin"]


def test_listing_the_stack_needs_no_cases_root_and_takes_no_preview_flag(capsys):
    assert _run(capsys, "describe", "--plugin", PLUGIN)[0] == 0
    assert "preview a record" in refusal(capsys, ["describe", "--plugin", PLUGIN, "--parallel"])


def test_an_unknown_plugin_lists_the_installed_ids(capsys):
    with mock.patch("omnidriver.cli.discover_plugins", return_value={"alpha": object(), "beta": object()}):
        error = refusal(capsys, ["describe", "--plugin", "nosuch"])
    assert "'nosuch'" in error and "installed plugins: ['alpha', 'beta']" in error


# -- one refusal shape ------------------------------------------------------------


@pytest.mark.parametrize("argv, fragment", [
    ([], "action"),
    (["plan", "--strict"], "--entry or --case is required"),
    (["describe", "--plugin", PLUGIN, "--repo", "."], "omnidriver.toml"),
    (["compare"], "requires --comparison-request and --report"),
])
def test_every_refusal_is_the_same_json_shape_on_stdout(capsys, argv, fragment):
    assert fragment in refusal(capsys, argv)


def test_help_is_still_argparse_output(capsys):
    with pytest.raises(SystemExit) as exit_:
        main(["--help"])
    assert exit_.value.code == 0 and "usage:" in capsys.readouterr().out


# -- a cases root is supplied, never discovered ------------------------------------


def test_a_command_that_needs_a_cases_root_refuses_without_one_by_name(capsys, tmp_path, monkeypatch):
    write_toy_native_case(tmp_path)
    monkeypatch.chdir(tmp_path)
    error = refusal(capsys, ["describe", "--plugin", PLUGIN, "--entry", "toyTutorial"])
    assert "--cases-root" in error and "--repo" in error


def test_a_cases_root_that_is_not_a_folder_is_refused(capsys, tmp_path):
    error = refusal(capsys, ["describe", "--plugin", PLUGIN, "--entry", "toyTutorial", "--cases-root", str(tmp_path / "nowhere")])
    assert "nowhere" in error and "not a directory" in error


def test_a_repository_whose_tutorials_folder_is_missing_is_refused(capsys, tmp_path):
    (tmp_path / REPOSITORY_FILE).write_text(
        f'plugin = "{PLUGIN}"\ntutorials = "tutorials"\nsource = "src"\nscripts = "scripts"\n'
    )
    assert "not a directory" in refusal(capsys, ["describe", "--entry", "toyTutorial", "--repo", str(tmp_path)])


def test_the_environment_variable_still_supplies_the_cases_root(capsys, tmp_path, monkeypatch):
    write_toy_native_case(tmp_path)
    monkeypatch.setenv("OMNIDRIVER_CASES_ROOT", str(tmp_path))
    code, payload = _run(capsys, "describe", "--plugin", PLUGIN, "--entry", "toyTutorial")
    assert code == 0 and payload["entry"]["entry_name"] == "toyTutorial"


@pytest.mark.parametrize("action", ["sweep-plan", "sweep-run"])
def test_a_sweep_takes_its_cases_root_from_its_spec_and_so_needs_none_from_the_command(capsys, action, tmp_path):
    runner = {"sweep-plan": "omnidriver.cli.sweep_plan", "sweep-run": "omnidriver.cli.sweep_run"}[action]
    result = {"case_count": 0, "cases": [], "failed_count": 0}
    with mock.patch(runner, return_value=result):
        code, payload = _run(capsys, action, "--plugin", PLUGIN, "--spec", "s.json", "--output-dir", str(tmp_path / "o"))
    assert code == 0 and payload["status"] == "ok"


# -- the sweep commands report a status --------------------------------------------


def test_a_failed_sweep_says_so_at_the_top_level(capsys, tmp_path):
    with mock.patch("omnidriver.cli.sweep_plan", return_value={"case_count": 1, "cases": [{"status": "failed"}]}):
        code, payload = _run(capsys, "sweep-plan", "--plugin", PLUGIN, "--spec", "s.json", "--output-dir", str(tmp_path / "o"))
    assert code == 1 and payload["status"] == "failed" and payload["case_count"] == 1
    with mock.patch("omnidriver.cli.sweep_run", return_value={"case_count": 1, "failed_count": 1}):
        code, payload = _run(capsys, "sweep-run", "--plugin", PLUGIN, "--spec", "s.json", "--output-dir", str(tmp_path / "o"))
    assert code == 1 and payload["status"] == "failed"


# -- named catalogs are listed by name; the detail is one command away ------------

NAMED = "plugins.toy:NamedCatalogPlugin"


def test_describe_lists_a_catalogs_named_items_by_name_only(tmp_path, capsys):
    code, payload = _run(capsys, "describe", "--plugin", NAMED)
    assert code == 0
    assert payload["plugin_catalogs"] == {"models": {
        "schema_version": "1.0", "models": ["alpha", "beta"], "rules": [{"valid": True}],
    }}


def test_catalog_named_prints_the_catalog_in_full_or_one_item(capsys):
    code, payload = _run(capsys, "catalog", "--plugin", NAMED, "--named", "models")
    assert code == 0 and payload["content"]["models"]["alpha"] == {"states": ["u"], "notes": "n"}
    code, payload = _run(capsys, "catalog", "--plugin", NAMED, "--named", "models", "--item", "beta")
    assert code == 0 and payload["content"] == {"models": {"states": ["v"]}}


def test_a_named_catalog_or_item_that_is_not_there_is_refused_listing_what_is(capsys):
    assert "['models']" in refusal(capsys, ["catalog", "--plugin", NAMED, "--named", "nosuch"])
    assert "no item 'gamma'" in refusal(capsys, ["catalog", "--plugin", NAMED, "--named", "models", "--item", "gamma"])
    assert "--named" in refusal(capsys, ["catalog", "--plugin", NAMED, "--item", "alpha"])
    assert "['models']" in refusal(capsys, ["catalog", "--plugin", NAMED, "--named"])
    assert "['models']" in refusal(capsys, ["catalog", "--plugin", NAMED, "--named", ""])
    assert "['models']" in refusal(capsys, ["catalog", "--plugin", NAMED, "--named", "models_nosuch"])
    assert "takes no --document" in refusal(capsys, ["catalog", "--plugin", NAMED, "--named", "models", "--key", "x"])


@pytest.mark.parametrize("spelling", ["Model", "model_catalog", "models_catalog"])
def test_a_name_that_spells_one_catalog_selects_it_and_an_entry_beside_it_is_no_error(spelling, capsys):
    code, payload = _run(capsys, "catalog", "--plugin", NAMED, "--named", spelling, "--entry", "x", "--item", "beta")
    assert code == 0 and (payload["catalog"], payload["content"]) == ("models", {"models": {"states": ["v"]}})


def test_a_name_that_spells_two_catalogs_or_none_selects_nothing():
    catalogs = {"ionic_model_catalog": {}, "ionic_current_catalog": {}}
    assert _catalog_spelled("ionicModels", catalogs) == "ionic_model_catalog"
    assert _catalog_spelled("ionicCurrent", catalogs) == "ionic_current_catalog"
    for name in ("i", "x", "catalog", "", "ionic_model_TNNP"):
        with pytest.raises(TutorialRecordError, match="the stack has"):
            _catalog_spelled(name, catalogs)
    with pytest.raises(TutorialRecordError, match="the stack has"):
        _catalog_spelled("Rule", {"rule": {}, "rules": {}})


def test_a_benchmarks_folder_that_cannot_be_read_is_refused_as_json(capsys, tmp_path):
    write_toy_native_case(tmp_path)
    (tmp_path / "wrong").mkdir()
    with mock.patch("omnidriver.cli.describe_entry", side_effect=PointReferenceError("cannot read the reference x")):
        code, payload = _run(
            capsys, "describe", "--plugin", PLUGIN, "--entry", "toyTutorial",
            "--cases-root", str(tmp_path), "--benchmarks", str(tmp_path / "wrong"),
        )

    assert code == 1 and (payload["status"], payload["code"]) == ("failed", "benchmark_unreadable")
    assert "cannot read the reference" in payload["error"]
