"""What a plan says a record's run will write (``report.expected_artifacts``), planned ``--strict`` on the record's
native case kept as a fixture: the fields each myocardium model writes and the ionic exports its case lists, the
single-cell trace, the ECG, verifier and conduction-network files, the ``<file>.withDefaultValues`` a tissue run
leaves, and how a study, a route or the parallel form changes them. Each expectation is what cardiacFOAM writes for
that case (the native C++ named in each table). Nothing runs a solver."""
from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path

import pytest

from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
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


# A tissue writes Vm (myocardiumDomain), activationTime alone when eikonal (eikonalMyocardiumDomain), phiE and phiI
# when bidomain (bidomainSolver), and each name of ``outputVariables.export`` the ionic model offers
# (myocardiumDomain, through ionicModelIO::exportedFieldNamesRef).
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
    pytest.param(
        "manufacturedMonodomainPseudoECG", {}, {"Vm", "u1", "u2", "u3"}, {"phiE"}, id="manufactured-monodomain",
    ),
    # ``V`` is the manufactured model's own state, not an alias of Vm, so it is written under its own name.
    pytest.param(
        "manufacturedBathBidomain", {}, {"Vm", "phiE", "phiI", "V", "u1", "u2", "u3", "Iion"}, set(),
        id="manufactured-bath-bidomain",
    ),
])
def test_the_fields_a_tissue_run_writes(record, study, written, not_written, tmp_path):
    report = _plan(record, tmp_path, study)
    fields = _fields(report)
    assert written <= fields
    assert not fields & not_written
    assert {
        (a.format, a.instance_indexed) for a in report.expected_artifacts if a.path_pattern.startswith("{instance}/")
    } == {("openfoam_time_dirs", True)}


@pytest.mark.parametrize("record", ["niederer2011", "niederer2011Bidomain"])
def test_a_reaction_diffusion_myocardium_writes_its_activation_time_and_currents(record, tmp_path):
    """myocardiumDomain registers Vm, activationTime, ionicCurrent and externalStimulusCurrent ``AUTO_WRITE``; the
    record's own ``samplePoints`` step samples activationTime from those time directories."""
    assert {"Vm", "activationTime", "ionicCurrent", "externalStimulusCurrent"} <= _fields(_plan(record, tmp_path))


def test_an_exported_vm_is_written_as_vm_ionic(tmp_path):
    """rotorInstability exports ``(Vm Jsi)``: myocardiumDomain names the export field ionicModelIO::exportFieldName,
    and a Vm export is written as ``VmIonic`` beside the tissue's own Vm (the solver logs "Export Vm written as
    VmIonic")."""
    assert {"Vm", "VmIonic", "Jsi"} <= _fields(_plan("rotorInstability", tmp_path))


# singleCellSolver writes postProcessing/<ionicModel>_<tissue>_<protocol>.txt, the protocol "S1_<period>" and
# "_S2_<period>" when S2 beats are given (stimulusIO::protocolSuffix): the ionic exports the model offers, then the
# active-tension exports when the root turns ``activeTension`` on.
@pytest.mark.parametrize(("record", "study", "trace_file", "variables"), [
    pytest.param("singleCell", {}, SINGLE_CELL_TRACE, ("Vm", "cai", "AV_Ta"), id="with-active-tension"),
    pytest.param("singleCell", NO_ACTIVE_TENSION, SINGLE_CELL_TRACE, ("Vm", "cai"), id="active-tension-off"),
    pytest.param("singleCell", {**NO_ACTIVE_TENSION, EXPORT: []}, SINGLE_CELL_TRACE, (), id="no-export"),
    pytest.param(
        "singleCell", {**NO_ACTIVE_TENSION, f"{IONIC}:ionicModel": "TNNP", EXPORT: ["Vm", "Ca_i"]},
        "TNNP_endocardialCells_S1_1000.txt", ("Vm", "Ca_i"), id="an-ionic-model-switch-with-its-exports",
    ),
    pytest.param("restitutionCurves", {}, "BuenoOrovio_epicardialCells_S1_2000_S2_250.txt", ("Vm",), id="restitution"),
])
def test_a_single_cell_run_writes_its_trace_with_the_exports_it_lists(record, study, trace_file, variables, tmp_path):
    report = _plan(record, tmp_path, study)
    (trace,) = [artifact for artifact in report.expected_artifacts if artifact.artifact_id == "single_cell_trace"]
    assert fnmatch(f"postProcessing/{trace_file}", trace.path_pattern)
    assert trace.variables == variables
    assert "AV_Ta" not in _fields(report), "a single cell's active tension goes to its own trace, not a field"


# ecgDomain writes postProcessing/<ecgSolver>.dat for each ECG domain, and only when the root sets ``ecg yes``;
# eikonalECG writes its own eikonalECG.dat.
ECG_FILES = {"pseudoECG.dat", "torsoECG.dat", "eikonalECG.dat"}


@pytest.mark.parametrize(("record", "study", "written"), [
    # The cube keeps its ecgProperties; with ``ecg no`` nothing reads it.
    pytest.param("manufacturedMonodomainPseudoECG", {f"{ELECTRO}:ecg": False}, set(), id="ecg-off"),
    pytest.param("niederer2011", {}, set(), id="no-ecg"),
    pytest.param("manufacturedLeadFieldECG", {}, {"torsoECG.dat"}, id="torsoECG-monodomain"),
    pytest.param("manufacturedLeadFieldECGShell", {}, {"torsoECG.dat"}, id="torsoECG-bidomain"),
    pytest.param("manufacturedEikonalECG", {}, {"eikonalECG.dat"}, id="eikonalECG"),
])
def test_the_ecg_file_follows_the_ecg_solver_the_case_selects(record, study, written, tmp_path):
    predicted = {path.removeprefix("postProcessing/") for path in _paths(_plan(record, tmp_path, study))}
    assert predicted & ECG_FILES == written


# Each verifier's summary: verificationUtils::studyFileName "<tag>_<N>_cells.dat", the tag "<dimension>" or
# "3D_<cellKind>" for a shell; manufacturedEikonalVerifier and manufacturedRadialEikonalVerifier write their own.
@pytest.mark.parametrize(("record", "verifier", "summary"), [
    ("manufacturedMonodomainPseudoECG", "manufacturedAnisotropicMonodomainVerifier", "3D_20_cells.dat"),
    ("manufacturedMonodomainShell", "manufacturedShellMonodomainVerifier", "3D_hex_8_cells.dat"),
    ("manufacturedBidomain", "manufacturedFDABidomainVerifier", "3D_20_cells.dat"),
    ("manufacturedBathBidomain", "manufacturedFDABathBidomainVerifier", "3D_20_cells.dat"),
    ("manufacturedEikonalShell", "manufacturedShellEikonalVerifier", "3D_tet_16_cells.dat"),
    ("manufacturedEikonalECG", "manufacturedEikonalVerifier", "manufacturedEikonalActivationTime.dat"),
    ("manufacturedEikonal1D3DSphere", "manufacturedRadialEikonalVerifier", "radial_errors.dat"),
])
def test_the_verifier_summary_is_the_file_the_verifier_writes(record, verifier, summary, tmp_path):
    predicted = [a.path_pattern for a in _plan(record, tmp_path).expected_artifacts if a.produced_by == verifier]
    assert predicted
    assert all(fnmatch(f"postProcessing/{summary}", pattern) for pattern in predicted), predicted


@pytest.mark.parametrize(("record", "sampled"), [
    ("niederer2011", {f"postProcessing/Niederer{kind}/0/activationTime" for kind in ("points", "lines")}),
    ("rotorInstability", {"postProcessing/rotorpoints/*/activationTime"}),
])
def test_a_case_with_no_verifier_ecg_or_network_expects_only_its_own_sampling(record, sampled, tmp_path):
    assert {path for path in _paths(_plan(record, tmp_path)) if path.startswith("postProcessing/")} == sampled


# conductionSystemDomain writes postProcessing/purkinjeNetwork.dat and purkinjeNetworkVTK/purkinjeNetwork_%06d.vtk,
# and exists only when the root sets ``conductionSystem yes``.
@pytest.mark.parametrize(("record", "study", "written"), [
    pytest.param("purkinjeRestitution2DAntegrade", {}, True, id="coupled-2D"),
    pytest.param("manufacturedMonodomain1D3D", {"solver": "coupled"}, True, id="coupled-1D3D"),
    pytest.param("purkinjeRestitution2DMonodomain", {"solver": "graphOnly"}, True, id="graph-only"),
    pytest.param("niederer2011", {}, False, id="no-conduction-system"),
    # The case keeps its conductionSystemProperties; with ``conductionSystem no`` nothing reads it.
    pytest.param(
        "purkinjeRestitution2DAntegrade", {f"{ELECTRO}:conductionSystem": False}, False, id="conduction-system-off",
    ),
])
def test_the_network_files_are_expected_exactly_when_a_conduction_system_runs(record, study, written, tmp_path):
    paths = _paths(_plan(record, tmp_path, study))
    assert ("postProcessing/purkinjeNetwork.dat" in paths) is written
    assert any(fnmatch("postProcessing/purkinjeNetworkVTK/purkinjeNetwork_000010.vtk", p) for p in paths) is written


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


# electroDictionaries::write, at the end of a tissue run, rewrites each electro file the run read as
# <file>.withDefaultValues: the root, myocardiumProperties, ionicProperties unless eikonal, and the
# conduction-system, torso and ECG files when the root turns them on. singleCellSolver::end does not call it.
@pytest.mark.parametrize(("record", "documents"), [
    ("niederer2011Eikonal", ("electro", "myocardium")),
    ("niederer2011", ("electro", "myocardium", "ionic")),
    ("purkinjeRestitution2DAntegrade", ("electro", "myocardium", "ionic", "conductionSystem")),
    ("manufacturedBathBidomain", ("electro", "myocardium", "ionic", "torso")),
    ("manufacturedLeadFieldECG", ("electro", "myocardium", "ionic", "torso", "ecg")),
    ("singleCell", ()),
    ("restitutionCurves", ()),
])
def test_a_tissue_run_leaves_each_electro_file_it_read_with_its_default_values(record, documents, tmp_path):
    written = {path for path in _paths(_plan(record, tmp_path)) if path.endswith(".withDefaultValues")}
    assert written == {f"constant/{document}Properties.withDefaultValues" for document in documents}
