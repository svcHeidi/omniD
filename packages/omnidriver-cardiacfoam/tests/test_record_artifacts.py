"""What a plan says a record's run will write (``report.expected_artifacts``), planned ``--strict`` on the record's
native case kept as a fixture. Each row follows a choice the case or the study makes, which the plan has to read from
the right file: the myocardium model, the export list, the active-tension switch, the ECG domain, the conduction
system, the route and the parallel form. Nothing runs a solver."""
from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path

import pytest

from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
#: The trace is named after the case's ionic model, tissue and S1 period.
SINGLE_CELL_TRACE = "TWorld_endocardialCells_S1_1000.txt"
ELECTRO = "constant/electroProperties"
IONIC = "constant/ionicProperties"
EXPORT = f"{IONIC}:outputVariables.export"
NO_ACTIVE_TENSION = {f"{ELECTRO}:activeTension": False}


def _plan(record: str, tmp_path, study: dict | None = None):
    return strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **(study or {})},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )


def _paths(report) -> set[str]:
    return {artifact.path_pattern for artifact in report.expected_artifacts}


def _fields(report) -> set[str]:
    """The fields expected in each written time directory."""
    return {path.removeprefix("{instance}/") for path in _paths(report) if path.startswith("{instance}/")}


# The solved field follows myocardiumProperties' model, and each further field a name of ionicProperties' export list.
@pytest.mark.parametrize(("record", "study", "written", "not_written"), [
    pytest.param("niederer2011Eikonal", {}, {"activationTime"}, {"Vm", "phiE", "phiI"}, id="eikonal"),
    pytest.param("niederer2011", {}, {"Vm"}, {"phiE", "phiI", "Ta"}, id="monodomain"),
    pytest.param("niederer2011Bidomain", {}, {"Vm", "phiE", "phiI"}, set(), id="bidomain"),
    pytest.param("rotorInstability", {}, {"Vm", "Jsi"}, set(), id="BuenoOrovio-exports"),
    pytest.param("rotorInstability", {EXPORT: []}, {"Vm"}, {"Jsi"}, id="an-empty-export-list"),
    pytest.param(
        "rotorInstability", {f"{IONIC}:ionicModel": "TNNP", EXPORT: ["Ca_i", "K_i"]}, {"Vm", "Ca_i", "K_i"}, {"Jsi"},
        id="an-ionic-model-switch-with-its-exports",
    ),
])
def test_the_fields_a_tissue_run_writes(record, study, written, not_written, tmp_path):
    report = _plan(record, tmp_path, study)
    fields = _fields(report)
    assert written <= fields
    assert not fields & not_written


# The trace holds the ionic exports, then the active-tension exports while the root turns ``activeTension`` on.
@pytest.mark.parametrize(("record", "study", "trace_file", "variables"), [
    pytest.param("singleCell", {}, SINGLE_CELL_TRACE, ("Vm", "cai", "AV_Ta"), id="with-active-tension"),
    pytest.param("singleCell", NO_ACTIVE_TENSION, SINGLE_CELL_TRACE, ("Vm", "cai"), id="active-tension-off"),
    pytest.param("singleCell", {**NO_ACTIVE_TENSION, EXPORT: []}, SINGLE_CELL_TRACE, (), id="no-export"),
    pytest.param(
        "singleCell", {**NO_ACTIVE_TENSION, f"{IONIC}:ionicModel": "TNNP", EXPORT: ["Vm", "Ca_i"]},
        "TNNP_endocardialCells_S1_1000.txt", ("Vm", "Ca_i"), id="an-ionic-model-switch-with-its-exports",
    ),
])
def test_a_single_cell_run_writes_its_trace_with_the_exports_it_lists(record, study, trace_file, variables, tmp_path):
    report = _plan(record, tmp_path, study)
    (trace,) = [artifact for artifact in report.expected_artifacts if artifact.artifact_id == "single_cell_trace"]
    assert fnmatch(f"postProcessing/{trace_file}", trace.path_pattern)
    assert trace.variables == variables


def test_the_ecg_file_is_the_one_of_the_solver_the_cases_ecg_domain_names(tmp_path):
    predicted = {path for path in _paths(_plan("manufacturedLeadFieldECG", tmp_path)) if path.endswith("ECG.dat")}
    assert predicted == {"postProcessing/torsoECG.dat"}


@pytest.mark.parametrize(("record", "sampled"), [
    ("niederer2011", {f"postProcessing/Niederer{kind}/0/activationTime" for kind in ("points", "lines")}),
    ("rotorInstability", {"postProcessing/rotorpoints/*/activationTime"}),
])
def test_a_case_with_no_verifier_ecg_or_network_expects_only_its_own_sampling(record, sampled, tmp_path):
    assert {path for path in _paths(_plan(record, tmp_path)) if path.startswith("postProcessing/")} == sampled


@pytest.mark.parametrize(("record", "study", "written"), [
    pytest.param("purkinjeRestitution2DAntegrade", {}, True, id="coupled-2D"),
    pytest.param("manufacturedMonodomain1D3D", {"solver": "coupled"}, True, id="coupled-1D3D"),
    pytest.param("purkinjeRestitution2DMonodomain", {"solver": "graphOnly"}, True, id="graph-only"),
    pytest.param("niederer2011", {}, False, id="no-conduction-system"),
])
def test_the_network_files_are_expected_exactly_when_a_conduction_system_runs(record, study, written, tmp_path):
    paths = _paths(_plan(record, tmp_path, study))
    assert ("postProcessing/purkinjeNetwork.dat" in paths) is written


@pytest.mark.parametrize(("record", "study"), [
    # runPurkinjeGraph advances the network with no myocardium.
    pytest.param("purkinjeRestitution2DMonodomain", {"solver": "graphOnly"}, id="purkinjeRestitution2D-graphOnly"),
    pytest.param("manufacturedMonodomain1D3D", {"solver": "graphOnly"}, id="manufacturedMonodomain1D3D-graphOnly"),
    # The probe reads the electro files and runs no cardiacFoam.
    pytest.param("ionicHeterogeneity", {}, id="ionicHeterogeneity"),
])
def test_a_workflow_that_runs_no_cardiac_foam_expects_no_solver_output(record, study, tmp_path):
    report = _plan(record, tmp_path, study)
    assert _fields(report) == set()
    assert not [a for a in report.expected_artifacts if a.artifact_id == "single_cell_trace"]


@pytest.mark.parametrize("record", ["rotorInstability", "niederer2011Bidomain"])
def test_the_parallel_form_expects_what_the_serial_run_writes(record, tmp_path):
    """reconstructPar reassembles the decomposed time directories, so a run under ``mpirun -parallel`` leaves what the
    serial one does."""
    serial = _plan(record, tmp_path / "serial")
    parallel = _plan(record, tmp_path / "parallel", {"parallel": True})
    solve = next(step for step in parallel.to_json()["run_document"]["workflowDag"]["steps"] if step["id"] == "solve")
    assert (solve["command"], "cardiacFoam", "-parallel") == ("mpirun", *solve["args"][-2:])
    assert _paths(parallel) == _paths(serial)
