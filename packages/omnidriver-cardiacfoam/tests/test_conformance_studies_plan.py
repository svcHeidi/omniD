"""Every record's conformance study (what ``omnidriver check`` asks of the real solver), planned on the record's
fixture case: its base study and patch plan clean and the patch changes the case while the key it must leave alone
keeps the native value, each sweep value plans, and its unknown name is refused. A record that takes a mesh is
previewed, since a plan needs the mesh. Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.cardiacfoam.records.manufactured_solution_axes import case_value
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
RECORDS = sorted(TUTORIAL_RECORDS)
PLANNED = [name for name in RECORDS if not TUTORIAL_RECORDS[name].inputs]


def _preview(record: str, study: dict) -> dict:
    return record_execution.preview_record_case(
        TUTORIAL_RECORDS[record], cases_root=TUTORIALS, study_by_source={"base": study},
        driver_context=load_plugin_context("cardiacfoam"),
    )


def _plan(record: str, study: dict, tmp_path):
    report = strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **study},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    errors = [(d.code, d.field, d.message) for d in report.plugin_diagnostics if d.level == "error"]
    return errors, tmp_path / "scratch" / "records" / record


@pytest.mark.parametrize("record", RECORDS)
def test_every_record_declares_a_conformance_study(record):
    assert TUTORIAL_RECORDS[record].conformance is not None


@pytest.mark.parametrize("record", RECORDS)
def test_the_patch_changes_the_case_and_its_unknown_name_is_refused(record):
    study = TUTORIAL_RECORDS[record].conformance
    name, value = study.patch

    changed = {
        f"{patch['document']}:{'.'.join(patch['key_path'])}"
        for patch in _preview(record, {**study.base_study, name: value})["patches"] if patch["status"] == "changed"
    }
    assert name in changed

    with pytest.raises(TutorialRecordError):
        _preview(record, {**study.base_study, study.unknown_name: value})


@pytest.mark.parametrize("record", PLANNED)
def test_the_patched_case_plans_clean_and_leaves_its_untouched_key_as_the_native_case_has_it(record, tmp_path):
    study = TUTORIAL_RECORDS[record].conformance
    document, key_path = study.untouched

    errors, case = _plan(record, {**study.base_study, study.patch[0]: study.patch[1]}, tmp_path)

    assert errors == []
    native = TUTORIALS / TUTORIAL_RECORDS[record].native_case_relpath
    assert case_value(case, document, key_path) == case_value(native, document, key_path)


@pytest.mark.parametrize("record", PLANNED)
def test_each_value_of_the_sweep_plans_clean(record, tmp_path):
    study = TUTORIAL_RECORDS[record].conformance

    for index, value in enumerate(study.sweep_values):
        errors, _case = _plan(record, {**study.base_study, study.sweep_name: value}, tmp_path / str(index))
        assert errors == [], value
