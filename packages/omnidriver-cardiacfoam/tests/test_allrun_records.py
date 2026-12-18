"""A record that runs its case's own ``Allrun``: a study's options reach the script's command line, and nothing of
what the script writes is restated. Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.cardiacfoam.records.allrun import STEP_ID
from omnidriver.cardiacfoam.validation import case_diagnostics
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError
from omnidriver.openfoam.dictionary_reader import read_foam_entry

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
ALLRUN_RECORDS = sorted(
    name for name, record in TUTORIAL_RECORDS.items() if [step.step_id for step in record.workflow_steps] == [STEP_ID]
)
SPHERE = "manufacturedEikonal1D3DSphere"


def _command(record: str, study: dict, tmp_path: Path) -> list[str]:
    report = strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **study}, scratch_root=tmp_path / "scratch",
        driver_context=load_plugin_context("cardiacfoam"),
    )
    (step,) = report.workflow_dag["steps"]
    return [step["command"], *step["args"]]


@pytest.mark.parametrize("record", ALLRUN_RECORDS)
def test_a_study_naming_no_option_runs_the_allrun_with_its_own_defaults(record, tmp_path):
    assert _command(record, {}, tmp_path) == ["Allrun"]


def test_each_option_a_study_names_is_passed_to_the_allrun_whatever_the_order_it_names_them_in(tmp_path):
    study = {"conormalStabilisation": True, "axes": [1, 2, 1], "seedProfile": "exact", "numberCells": 6, "PeL": 30.5}

    assert _command(SPHERE, study, tmp_path) == [
        "Allrun", "-N", "6", "-PeL", "30.5", "-seedProfile", "exact", "-axes", "1 2 1", "-conormalStabilisation",
    ]


def test_a_switch_a_study_sets_false_is_not_passed(tmp_path):
    assert _command(SPHERE, {"conormalStabilisation": False}, tmp_path) == ["Allrun"]


def test_a_study_key_is_still_written_to_the_case_the_allrun_then_completes(tmp_path):
    slot = "constant/myocardiumProperties:useGraphPrePopulation"
    _command(SPHERE, {slot: False, "numberCells": 6}, tmp_path)

    staged = tmp_path / "scratch" / "records" / SPHERE / "constant" / "myocardiumProperties"
    assert read_foam_entry(staged, "useGraphPrePopulation") == "no"


def test_an_option_the_record_does_not_name_is_refused_by_name(tmp_path):
    with pytest.raises(TutorialRecordError, match="relaxatio"):
        _command(SPHERE, {"relaxatio": 0.5}, tmp_path)


def test_a_required_key_the_allrun_writes_names_the_absent_file_it_awaits_and_does_not_refuse_the_plan(tmp_path):
    found = case_diagnostics(TUTORIALS / TUTORIAL_RECORDS[SPHERE].native_case_relpath)
    errors = [item for item in found if item.level == "error"]

    assert errors and all("local/verification" in item.detail["awaits"] for item in errors)
    assert _command(SPHERE, {}, tmp_path) == ["Allrun"]


def test_a_parallel_study_passes_the_allrun_its_parallel_word_and_a_serial_only_allrun_refuses_it(tmp_path):
    assert _command("manufacturedBidomainShell", {"parallel": True, "numberCells": 8}, tmp_path) == [
        "Allrun", "-N", "8", "parallel",
    ]
    with pytest.raises(TutorialRecordError, match="serial only"):
        _command(SPHERE, {"parallel": True}, tmp_path)
