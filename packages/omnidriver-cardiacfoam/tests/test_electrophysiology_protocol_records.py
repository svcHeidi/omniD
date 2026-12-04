"""The records over ``eikonal1DCableCV``, ``ionicHeterogeneity`` and ``rotorInstability``, against case folders
committed as fixtures (their ``constant/`` and ``system/``, and the cable's ``setup/extract_cv.py``): each plans
clean and writes what the cable's CV summary collects. Whether a record's steps still match the solver's own
``Allrun`` is the solver's state, not omniD's; nothing here reads one, and nothing runs a solver."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
PROTOCOLS = TUTORIALS / "electrophysiologyProtocols"

NEW_RECORDS = ("cable1DEikonalCV", "ionicHeterogeneity", "rotorInstability")


def _plan(record: str, tmp_path, study: dict | None = None):
    return strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **(study or {})},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )


def _foam_value(case: Path, document: str, key: str) -> str:
    match = re.search(rf"^\s*{key}\s+(\S+);", (case / document).read_text(), re.MULTILINE)
    assert match is not None, f"{case / document} has no {key}"
    return match.group(1)


@pytest.mark.parametrize("record", ["cable1DCVConvergence", "cable1DEikonalCV"])
def test_a_cable_cv_record_writes_its_summary_where_table_summary_collects_it(record):
    """``extract_cv.py`` writes ``<output-dir>/<case folder>_cv_summary.json``; ``table_summary.py`` globs
    ``cases/*/postProcessing/*_cv_summary.json``."""
    dag = record_execution._workflow_dag_for_record(
        TUTORIAL_RECORDS[record], workflow_step_ids=TUTORIAL_RECORDS[record].step_ids(), command_arguments={},
    )
    summary = next(step for step in dag["steps"] if step["id"] == "cvSummary")
    assert [summary["command"], *summary["args"]] == ["./setup/extract_cv.py", "--output-dir", "postProcessing"]


@pytest.mark.parametrize("record", NEW_RECORDS)
def test_a_new_record_plans_clean(record, tmp_path):
    report = _plan(record, tmp_path)
    assert report.status == "ok", [d.message for d in report.plugin_diagnostics if d.level == "error"]


def test_the_eikonal_cables_dx_axis_resizes_the_cables_one_hex_block():
    case = PROTOCOLS / "cableProtocol" / "eikonal1DCableCV"
    assert re.search(r"hex \(0 1 2 3 4 5 6 7\) \(400 1 1\)", (case / "system" / "blockMeshDict").read_text())
    record = TUTORIAL_RECORDS["cable1DEikonalCV"]
    preview = record_execution.preview_record_case(
        record, cases_root=TUTORIALS, study_by_source={"base": {"dx": 0.0001}},
        driver_context=load_plugin_context("cardiacfoam"),
    )
    [patch] = preview["patches"]
    assert (patch["document"], tuple(patch["value"])) == ("system/blockMeshDict", (200, 1, 1))


def test_ionic_heterogeneity_has_nothing_to_split_across_processes():
    with pytest.raises(TutorialRecordError, match="'ionicHeterogeneity' is serial only"):
        record_execution.preview_record_case(
            TUTORIAL_RECORDS["ionicHeterogeneity"], cases_root=TUTORIALS, study_by_source={"base": {"parallel": True}},
            driver_context=load_plugin_context("cardiacfoam"),
        )


def test_ionic_heterogeneity_consumes_what_the_probe_reads():
    [step] = TUTORIAL_RECORDS["ionicHeterogeneity"].workflow_steps
    assert {"constant/electroProperties", "constant/ionicHeterogeneityProbe"} <= set(step.consumes)
    assert _foam_value(PROTOCOLS / "ionicHeterogeneity", "system/controlDict", "application") == "ionicHeterogeneityProbe"


@pytest.mark.parametrize("study", [{}, {"parallel": True}], ids=["serial", "parallel"])
def test_a_solving_record_predicts_the_solvers_fields_in_serial_and_in_parallel(study, tmp_path):
    report = _plan("rotorInstability", tmp_path, study)
    assert {"monodomain_vm_series", "monodomain_jsi_series"} <= {a.artifact_id for a in report.expected_artifacts}
    assert any(step["command"] == "mpirun" for step in report.workflow_dag["steps"]) is bool(study)


def test_the_utility_only_record_predicts_no_solver_field(tmp_path):
    ids = {a.artifact_id for a in _plan("ionicHeterogeneity", tmp_path).expected_artifacts}
    assert "single_cell_trace" not in ids
    assert "ionic_heterogeneity_ap_metrics" in ids
