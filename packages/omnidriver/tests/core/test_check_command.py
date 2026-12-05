"""``omnidriver check``: the conformance checks over a record's declared study, reported and never gating."""
from __future__ import annotations

import json

import pytest

from omnidriver.cli import main
from cli_refusal import refusal
from plugins.toy import PROBING_PLUGIN, REGRESSION_ENVIRONMENT_PLUGIN, TOY_PLUGIN, WARNING_PREFLIGHT_PLUGIN, write_toy_native_case


def _check(tmp_path, capsys, *extra, prepare=None, plugin=TOY_PLUGIN):
    native = write_toy_native_case(tmp_path / "native")
    if prepare is not None:
        prepare(native)
    code = main([
        "check", "--plugin", plugin, "--cases-root", str(tmp_path / "native"),
        "--scratch-dir", str(tmp_path / "scratch"), *extra,
    ])
    return code, json.loads(capsys.readouterr().out)


def test_the_selected_checks_run_on_the_records_declared_study_and_are_reported(tmp_path, capsys):
    code, report = _check(tmp_path, capsys, "--record", "toyTutorial", "--checks", "C1,C3,C4")
    assert code == 0
    (record,) = report["records"]
    assert (record["record"], record["status"]) == ("toyTutorial", "passed")
    assert [(item["check"], item["status"]) for item in record["checks"]] == [
        ("C1", "passed"), ("C3", "passed"), ("C4", "passed"),
    ]
    assert report["summary"] == {"checks": 3, "passed": 3, "failed": 0, "not_applicable": 0}


def test_a_check_that_verifies_nothing_is_counted_apart_from_the_passed(tmp_path, capsys):
    code, report = _check(tmp_path, capsys, "--record", "toyTutorial", "--checks", "C1,C2,C12,C13")
    (record,) = report["records"]
    assert code == 0 and record["status"] == "passed"
    assert [(item["check"], item["status"]) for item in record["checks"]] == [
        ("C1", "passed"), ("C2", "passed"), ("C12", "not_applicable"), ("C13", "not_applicable"),
    ]
    assert record["verified"] == ["C1", "C2"]
    assert report["summary"] == {"checks": 4, "passed": 2, "failed": 0, "not_applicable": 2}


def test_a_failing_check_is_reported_with_its_reason_and_the_exit_code_stays_zero(tmp_path, capsys):
    code, report = _check(
        tmp_path, capsys, "--checks", "C4",
        prepare=lambda native: (native / "constant" / "mesh.json").write_text(json.dumps({"cells": "1"})),
    )
    (record,) = report["records"]
    assert code == 0 and record["status"] == "failed"
    assert report["summary"]["failed"] == 1 and record["checks"][0]["detail"]


def test_a_command_missing_from_the_shell_is_named_and_nothing_runs(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    code, report = _check(tmp_path, capsys, "--checks", "C1")
    (record,) = report["records"]
    assert (record["status"], record["missing_commands"]) == ("not_run", ["touch"])
    assert code == 0 and report["summary"]["checks"] == 0


def test_a_record_without_a_native_regression_script_is_reported(tmp_path, capsys):
    _code, report = _check(tmp_path, capsys, "--checks", "C1", "--regression")
    assert report["records"][0]["regression"]["status"] == "no_script"


def test_an_unknown_check_or_record_is_refused_by_name(tmp_path, capsys):
    code, report = _check(tmp_path, capsys, "--checks", "C99")
    assert code == 1 and "C99" in report["error"]
    code, report = _check(tmp_path / "again", capsys, "--record", "noSuchRecord")
    assert code == 1 and "noSuchRecord" in report["error"]


def test_check_needs_a_scratch_root_and_takes_no_entry(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("OMNIDRIVER_SCRATCH_DIR", raising=False)
    assert main(["check", "--plugin", TOY_PLUGIN, "--cases-root", str(tmp_path)]) == 1
    assert "scratch" in json.loads(capsys.readouterr().out)["error"].lower()
    assert "takes --plugin or --repo" in refusal(
        capsys, ["check", "--plugin", TOY_PLUGIN, "--scratch-dir", str(tmp_path / "s"), "--entry", "toyTutorial"],
    )


def test_a_probe_of_the_record_reports_beside_the_checks_and_a_drifted_one_fails_the_record(tmp_path, capsys):
    code, report = _check(tmp_path, capsys, "--record", "toyTutorial", "--checks", "C1", plugin=PROBING_PLUGIN)
    (record,) = report["records"]
    assert "probes" not in record, "a probe runs with the full set of checks, not a selection"

    code, report = _check(tmp_path / "all", capsys, "--record", "toyTutorial", plugin=PROBING_PLUGIN)
    (record,) = report["records"]
    probes = {name: (item["status"], item["detail"]) for name, item in record["probes"].items()}
    assert code == 0 and probes == {
        "matches": ("passed", "3 models match"),
        "drifted": ("failed", "model A has a constant the solver lacks"),
        "unreadable": ("failed", "OSError: the utility is not built"),
    }
    assert all(item["status"] != "failed" for item in record["checks"]) and record["status"] == "failed"


def _native_with_script(tmp_path, body):
    native = tmp_path / "native" / "case"
    (native / "regression").mkdir(parents=True)
    (native / "regression" / "regressionTest.sh").write_text(body)
    return native, native / "regression" / "regressionTest.sh"


def _regression_of(script, native, work, timeout_s, repository=None, *, inputs=(), supplied=None, plugin=TOY_PLUGIN):
    """``_regression`` over the toy record pointed at ``native``, declaring ``inputs``."""
    import dataclasses

    from omnidriver.conformance.report import _regression
    from omnidriver.core.plugin_interface import load_plugin_context
    from plugins.toy import _TOY_RECORD, _solve

    consumed = tuple(destination for input_ in inputs for _, destination in input_.files)
    record = dataclasses.replace(
        _TOY_RECORD, native_case_relpath=native.name, inputs=tuple(inputs),
        workflow_steps=(_solve(("touch", "solved.marker"), consumes=consumed),),
    )
    context = dataclasses.replace(load_plugin_context(plugin), repository=repository)
    return _regression(
        record, script, cases_root=native.parent, work=work, timeout_s=timeout_s,
        driver_context=context, inputs=supplied,
    )


def test_the_native_regression_runs_in_a_copy_and_leaves_the_native_case_alone(tmp_path):
    native, script = _native_with_script(tmp_path, "echo ran > produced.txt; echo compared\n")
    result = _regression_of(script, native, tmp_path / "work", 30.0)
    assert (result["status"], result["exit_code"], result["script"]) == ("passed", 0, "regression/regressionTest.sh")
    assert "compared" in result["output_tail"]
    assert (tmp_path / "work" / "case" / "produced.txt").is_file()
    assert not (native / "produced.txt").exists()


def test_a_regression_in_a_repository_runs_at_its_depth_beside_a_copy_of_the_repository_scripts(tmp_path):
    from omnidriver.core.repository import read_repository

    repo = tmp_path / "repo"
    (repo / "applications" / "scripts").mkdir(parents=True)
    (repo / "applications" / "scripts" / "compare.sh").write_text("echo compared\n")
    (repo / "omnidriver.toml").write_text(
        'plugin = "p"\ntutorials = "cases"\nsource = "src"\nscripts = "applications/scripts"\n'
    )
    native = repo / "cases" / "case"
    (native / "regression").mkdir(parents=True)
    script = native / "regression" / "regressionTest.sh"
    script.write_text('sh "$(dirname "$0")/../../../applications/scripts/compare.sh"\n')

    result = _regression_of(script, native, tmp_path / "work", 30.0, read_repository(repo))

    assert (result["status"], result["output_tail"].strip()) == ("passed", "compared")
    assert result["case"] == str(tmp_path / "work" / "cases" / "case")
    copy = tmp_path / "work" / "applications" / "scripts"
    assert not copy.is_symlink() and (copy / "compare.sh").is_file()


@pytest.mark.parametrize(("body", "status"), [("exit 77\n", "skipped"), ("echo drifted >&2; exit 3\n", "failed")])
def test_a_regression_that_declines_or_fails_is_reported_as_such(tmp_path, body, status):
    native, script = _native_with_script(tmp_path, body)
    result = _regression_of(script, native, tmp_path / "work", 30.0)
    assert result["status"] == status
    assert "drifted" in result["output_tail"] or status == "skipped"


def test_a_regression_runs_with_the_variables_the_stack_names_for_its_native_case(tmp_path):
    native, script = _native_with_script(tmp_path, 'echo "$TOY_NATIVE_CASE"; echo "${PATH:+path kept}"\n')
    result = _regression_of(script, native, tmp_path / "work", 30.0, plugin=REGRESSION_ENVIRONMENT_PLUGIN)
    assert result["status"] == "passed"
    assert result["output_tail"].split("\n")[:2] == [str(native), "path kept"]


def test_a_regression_that_outlives_its_timeout_is_a_failure_naming_it(tmp_path):
    native, script = _native_with_script(tmp_path, "sleep 30\n")
    result = _regression_of(script, native, tmp_path / "work", 0.5)
    assert result["status"] == "failed" and "timed out" in result["detail"]


def test_a_regression_runs_on_the_records_declared_inputs_as_a_run_stages_them(tmp_path):
    from omnidriver.core.tutorial_records import RecordInput

    native, script = _native_with_script(tmp_path, "cat constant/mesh/points\n")
    mesh = tmp_path / "native" / "mesh"
    mesh.mkdir()
    (mesh / "points").write_text("native mesh\n")
    shared = RecordInput(name="mesh", files=((".", "constant/mesh"),), native_relpath="mesh")
    result = _regression_of(script, native, tmp_path / "work", 30.0, inputs=(shared,))
    assert (result["status"], result["output_tail"].strip()) == ("passed", "native mesh")

    supplied = tmp_path / "elsewhere"
    supplied.mkdir()
    (supplied / "points").write_text("supplied mesh\n")
    result = _regression_of(
        script, native, tmp_path / "again", 30.0, inputs=(shared,), supplied={"mesh": str(supplied)},
    )
    assert result["output_tail"].strip() == "supplied mesh"

    unsupplied = RecordInput(name="anatomy", files=(("points", "constant/points"),))
    result = _regression_of(script, native, tmp_path / "third", 30.0, inputs=(unsupplied,))
    assert result["status"] == "failed" and "anatomy" in result["detail"]
    assert not (native / "constant").exists()


def test_the_regression_script_is_where_the_stacks_case_file_rule_puts_it(tmp_path):
    from types import SimpleNamespace

    from omnidriver.core.case_signature import regression_script

    native, script = _native_with_script(tmp_path, "true\n")
    profile = SimpleNamespace(case_files=[
        SimpleNamespace(role="case.documentation", path="README.md"),
        SimpleNamespace(role="case.regression_test", path="regression/regressionTest.sh"),
    ])
    context = SimpleNamespace(stack=SimpleNamespace(call=lambda member: profile))
    assert regression_script(context, native) == script
    assert regression_script(context, tmp_path) is None


def test_the_environment_warnings_env_prints_are_carried_once_and_gate_nothing(tmp_path, capsys):
    code, report = _check(tmp_path, capsys, "--checks", "C1", plugin=WARNING_PREFLIGHT_PLUGIN)
    assert code == 0 and report["summary"]["failed"] == 0
    assert [(item["level"], item["code"]) for item in report["environment_diagnostics"]] == [("warning", "toy_stale_build")]
