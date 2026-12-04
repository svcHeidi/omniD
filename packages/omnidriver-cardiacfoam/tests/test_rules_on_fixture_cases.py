"""The catalogue's rules and cardiacFOAM's cross-field rules on the resolved case of a native record,
committed verbatim as a fixture: it plans clean, and a study that breaks a rule is refused by name
with the rule's own message, before anything executes."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.validation import case_diagnostics
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
COEFFS = "constant/electroProperties:"


def _plan(record: str, tmp_path, study: dict | None = None):
    return strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **(study or {})},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )


@pytest.mark.parametrize("record", ["singleCell", "restitutionCurves"])
def test_a_native_record_plans_clean(record, tmp_path):
    report = _plan(record, tmp_path)
    assert report.status == "ok", [d.message for d in report.plugin_diagnostics if d.level == "error"]


@pytest.mark.parametrize(("study", "fragments"), [
    # A cross-field rule: a tissue label the ionic model does not accept.
    (
        {"ionicModel": "AlievPanfilovcompactBatched", COEFFS + "singleCellSolverCoeffs.tissue": "epicardialCells"},
        ("tissue 'epicardialCells' is not in the compatible tissues for ionicModel 'AlievPanfilovcompactBatched'",),
    ),
    # A value outside the menu the catalogue lists.
    (
        {COEFFS + "singleCellSolverCoeffs.tissue": "nowhere"},
        ("tissue is 'nowhere', not one of the values",),
    ),
])
def test_a_study_that_breaks_a_rule_is_refused_before_it_runs(study, fragments, tmp_path):
    with pytest.raises(TutorialRecordError) as exc:
        _plan("singleCell", tmp_path, study)
    message = str(exc.value)
    assert "tutorial record 'singleCell': the resolved case breaks" in message
    for fragment in fragments:
        assert fragment in message, (fragment, message)


def test_a_rule_refusal_names_the_key_by_its_dotted_path_in_the_document(tmp_path):
    with pytest.raises(TutorialRecordError) as exc:
        _plan("singleCell", tmp_path, {COEFFS + "singleCellSolverCoeffs.tissue": "nowhere"})
    assert [(d.source, d.field) for d in exc.value.diagnostics] == [
        ("constant/electroProperties", "singleCellSolverCoeffs.tissue"),
    ]


def test_a_misspelled_key_is_a_warning_and_never_fails_the_plan(tmp_path):
    cases_root = tmp_path / "tutorials"
    shutil.copytree(TUTORIALS, cases_root)
    ep = cases_root / "electrophysiologyProtocols" / "singleCell" / "constant" / "electroProperties"
    ep.write_text(ep.read_text().replace("writeFrequency  0.001;", "writeFrequenc  0.001;"))
    report = strict_plan(
        "singleCell", overrides={"cases_root": str(cases_root)},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    assert report.status == "ok"
    warnings = [d for d in report.plugin_diagnostics if d.code == "uncatalogued_case_dict_key"]
    assert [(d.field, d.level) for d in warnings] == [("writeFrequenc", "warning")]


def _single_cell_without_a_solver(tmp_path) -> Path:
    cases_root = tmp_path / "tutorials"
    shutil.copytree(TUTORIALS, cases_root)
    ep = cases_root / "electrophysiologyProtocols" / "singleCell" / "constant" / "electroProperties"
    ep.write_text(ep.read_text().replace("myocardiumSolver ", "myocardiumSolvr ", 1))
    return cases_root


def test_a_case_that_names_no_myocardium_solver_is_no_longer_the_records_case(tmp_path):
    cases_root = _single_cell_without_a_solver(tmp_path)
    with pytest.raises(TutorialRecordError) as exc:
        strict_plan(
            "singleCell", overrides={"cases_root": str(cases_root)},
            scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
        )
    assert exc.value.code == "record_case_differs"
    assert exc.value.diagnostics[0].detail["differs"] == ["constant/electroProperties:myocardiumSolver"]


def test_a_misspelled_myocardium_solver_is_reported_as_a_missing_solver(tmp_path):
    case = _single_cell_without_a_solver(tmp_path) / "electrophysiologyProtocols" / "singleCell"
    found = case_diagnostics(case)
    assert [(d.code, d.field) for d in found] == [("missing_solver", "myocardiumSolver")]
    assert "names no myocardiumSolver whose <solver>Coeffs block it holds: KeyError" in found[0].message


def test_switching_the_ionic_model_refuses_the_keys_it_leaves_stale(tmp_path):
    # The native case exports `cai` and drives LandNiedererTWorld from it: TWorld has a `cai` state, BuenoOrovio none.
    with pytest.raises(TutorialRecordError) as exc:
        _plan("singleCell", tmp_path, {"ionicModel": "BuenoOrovio"})
    refused = {d.field: d.message for d in exc.value.diagnostics}
    assert "'cai'" in refused["singleCellSolverCoeffs.outputVariables.ionic.export"]
    assert "ionicModel=BuenoOrovio" in refused["singleCellSolverCoeffs.outputVariables.ionic.export"]
    assert "'LandNiedererTWorld'" in refused["singleCellSolverCoeffs.activeTensionModel"]
    assert "ionicModel=BuenoOrovio" in refused["singleCellSolverCoeffs.activeTensionModel"]


def test_switching_the_ionic_model_with_its_dependent_keys_plans_clean(tmp_path):
    report = _plan("singleCell", tmp_path, {
        "ionicModel": "BuenoOrovio",
        COEFFS + "singleCellSolverCoeffs.outputVariables.ionic.export": ["Vm", "jsi", "RATES_u"],
        COEFFS + "singleCellSolverCoeffs.activeTensionModel": "NashPanfilov",
        COEFFS + "singleCellSolverCoeffs.outputVariables.activeTension.export": [],
    })
    assert report.status == "ok", [d.message for d in report.plugin_diagnostics if d.level == "error"]


def test_switching_the_active_tension_model_refuses_the_outputs_it_leaves_stale(tmp_path):
    # The native case exports LandNiedererTWorld's AV_Ta; NashPanfilov's tension is the state Ta, and the
    # active-tension writer matches names exactly, so `ta` names nothing either.
    with pytest.raises(TutorialRecordError) as exc:
        _plan("singleCell", tmp_path, {
            COEFFS + "singleCellSolverCoeffs.activeTensionModel": "NashPanfilov",
            COEFFS + "singleCellSolverCoeffs.outputVariables.activeTension.debug": ["ta"],
        })
    refused = {d.field: d.message for d in exc.value.diagnostics}
    export = refused["singleCellSolverCoeffs.outputVariables.activeTension.export"]
    assert "'AV_Ta'" in export and "activeTensionModel=NashPanfilov" in export
    assert "'ta'" in refused["singleCellSolverCoeffs.outputVariables.activeTension.debug"]


def test_switching_the_active_tension_model_with_its_outputs_plans_clean(tmp_path):
    report = _plan("singleCell", tmp_path, {
        COEFFS + "singleCellSolverCoeffs.activeTensionModel": "NashPanfilov",
        COEFFS + "singleCellSolverCoeffs.outputVariables.activeTension.export": ["Ta", "AV_u", "RATES_Ta"],
    })
    assert report.status == "ok", [d.message for d in report.plugin_diagnostics if d.level == "error"]
