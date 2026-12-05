"""The two lead-field ECG records against the case folders committed as fixtures
(``fixtures/tutorials/manufacturedSolutions/leadFieldECG`` and its ``sphericalShell``): each axis does what its
``Allrun`` option does, each route plans clean, and a parallel run builds the lead fields under the solve's
decomposition. Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
BOX, SHELL = "manufacturedLeadFieldECG", "manufacturedLeadFieldECGShell"
ELECTRO = "constant/electroProperties"


def _preview(record: str, study: dict) -> dict:
    return record_execution.preview_record_case(
        TUTORIAL_RECORDS[record], cases_root=TUTORIALS, study_by_source={"base": study},
        driver_context=load_plugin_context("cardiacfoam"),
    )


def _patches(record: str, study: dict) -> dict[tuple[str, str], object]:
    return {
        (patch["document"], ".".join(patch["key_path"])): None if patch.get("removes") else patch["value"]
        for patch in _preview(record, study)["patches"]
    }


@pytest.mark.parametrize("record", [BOX, SHELL])
@pytest.mark.parametrize("mesh", ["hex", "tet"])
def test_each_route_plans_clean(record, mesh, tmp_path):
    report = strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), "mesh": mesh},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    # The utilities are the supplied repository's and the binaries OpenFOAM's: neither is here, so only the case is
    # judged.
    errors = [
        d.message for group in (report.plugin_diagnostics, report.configuration_diagnostics)
        for d in group if d.level == "error"
    ]
    assert errors == []


def test_the_layered_problem_switches_dictionaries_template_torso_and_verifier():
    preview = _preview(BOX, {"problem": "layered"})
    patches = {(p["document"], ".".join(p["key_path"])): p["value"] for p in preview["patches"]}
    assert patches == {
        (ELECTRO, "_leadFieldVerifier"): {
            "type": "manufacturedLeadFieldECGVerifier", "reference": "layered", "layerInterfaces": [-0.5, 1.5],
        },
        (ELECTRO, "torso.cellZones"): ["torsoInner", "torsoOuter"],
        (ELECTRO, "torso.surfaceCurrentPatches"): {"xMin": -0.01, "xMax": 0.01},
    }
    argv = preview["workflow_commands"]
    assert argv["mesh"] == ["blockMesh", "-dict", "system/blockMeshDict.layered"]
    assert argv["topoSet"] == ["topoSet", "-dict", "system/topoSetDict.layered"]
    assert argv["setConductivity"] == ["setTorsoOrganConductivityField", "-dict", "system/setTorsoOrganConductivityFieldDict.layered"]


def test_the_wall_current_problem_sets_only_the_reference():
    assert _patches(BOX, {"problem": "wallCurrent"}) == {(ELECTRO, "_leadFieldVerifier.reference"): "wallCurrent"}


def test_the_layered_tet_route_meshes_the_layered_template():
    gmsh = _preview(BOX, {"problem": "layered", "mesh": "tet", "seed": 2})["workflow_commands"]["gmsh"]
    assert gmsh[gmsh.index("-3") + 1] == "layered_box.geo.template"
    assert gmsh[-6:] == ["-setnumber", "lc", "0.1", "-setnumber", "seed", "2"]


@pytest.mark.parametrize("n, cells", [(10, 5), (20, 10), (40, 20)])
def test_the_layered_hex_n_derives_the_cells_across_each_torso_layer(n, cells):
    patches = _patches(BOX, {"problem": "layered", "numberCells": n})
    layered = "system/blockMeshDict.layered"
    layers = ("nOuterLeft", "nInnerLeft", "nInnerRight", "nOuterRight")
    assert {key: patches[(layered, key)] for key in layers} == dict.fromkeys(layers, cells)
    assert patches[(layered, "N")] == patches[("system/blockMeshDict", "N")] == n


def test_a_layered_hex_n_with_no_whole_cells_across_a_layer_is_refused():
    with pytest.raises(TutorialRecordError, match="whole number of cells"):
        _preview(BOX, {"problem": "layered", "numberCells": 11})


def test_alpha_sets_the_surface_currents_and_zero_insulates():
    assert _patches(BOX, {"problem": "layered", "alpha": 0.02})[(ELECTRO, "torso.surfaceCurrentPatches")] == {
        "xMin": -0.02, "xMax": 0.02,
    }
    assert (ELECTRO, "torso.surfaceCurrentPatches") not in _patches(BOX, {"problem": "layered", "alpha": 0})


def test_alpha_with_another_problem_is_refused():
    with pytest.raises(TutorialRecordError, match="layered only"):
        _preview(BOX, {"alpha": 0.01})


def test_a_bidomain_heart_removes_the_ecg_domains_own_conductivities():
    patches = _patches(BOX, {"problem": "layered", "myocardium": "bidomain"})
    assert patches[(ELECTRO, "myocardiumSolver")] == "bidomainSolver"
    assert patches[(ELECTRO, "torso.surfaceCurrentPatches")] == {"xMin": -0.01, "xMax": 0.01}
    for key in ("conductivitySource", "conductivityIntracellular", "conductivityExtracellular"):
        assert patches[(ELECTRO, f"ecgDomains.ECG.{key}")] is None


def test_a_conductivity_set_is_read_from_the_cases_own_sets():
    patches = _patches(BOX, {"conductivity": "unequal"})
    tensor = lambda key: patches[(ELECTRO, key)]["value"]
    assert tensor("monodomainSolverCoeffs.conductivity") == [0.111453302, 0, 0, 0.207559294976, 0, 0.009434513408]
    assert tensor("bidomainSolverCoeffs.conductivityExtracellular") == [0.046165469, 0, 0, 0.121585420, 0, 0.0030396355]
    assert tensor("ecgDomains.ECG.conductivityIntracellular") == [0.380525375260, 0, 0, 0.415118589951, 0, 0.103779647488]
    assert patches[(ELECTRO, "monodomainSolverCoeffs.conductivity")]["dimensions"] == [-1, -3, 3, 0, 0, 2, 0]
    assert _patches(BOX, {"conductivity": "anisotropic"}) == {}


def test_a_bidomain_heart_keeps_its_set_but_not_the_ecg_domains_gi_and_ge():
    patches = _patches(BOX, {"conductivity": "isotropic", "myocardium": "bidomain"})
    assert patches[(ELECTRO, "ecgDomains.ECG.conductivityIntracellular")] is None
    assert patches[(ELECTRO, "bidomainSolverCoeffs.conductivityIntracellular")]["value"][0] == 0.111453302


@pytest.mark.parametrize("n", [8, 12, 16])
def test_the_shell_hex_n_is_a_multiple_of_4(n):
    assert _patches(SHELL, {"numberCells": n}) == {("system/blockMeshDict", "N"): n}


def test_any_other_shell_hex_n_is_refused():
    with pytest.raises(TutorialRecordError, match="multiple of 4"):
        _preview(SHELL, {"numberCells": 10})


def test_the_shell_tet_route_defaults_to_the_allruns_n_and_seed():
    gmsh = _preview(SHELL, {"mesh": "tet"})["workflow_commands"]["gmsh"]
    assert gmsh[-6:] == ["-setnumber", "lc", str(1 / 12), "-setnumber", "seed", "1"]


@pytest.mark.parametrize("record", [BOX, SHELL])
def test_a_parallel_run_builds_the_lead_fields_and_solves_under_one_decomposition(record):
    """``decomposePar; runParallel buildLeadFields; runParallel cardiacFoam``, then the reconstruct omniD reads the
    outputs from: a second decomposition would delete the lead fields each processor wrote."""
    chosen = TUTORIAL_RECORDS[record]
    serial = record_execution._workflow_dag_for_record(
        chosen, workflow_step_ids=chosen.workflow_variants["hex"], command_arguments={},
    )
    dag = record_execution._parallel_workflow_dag(
        chosen, serial, request=True, driver_context=load_plugin_context("cardiacfoam"),
        read_value=lambda document, key_path: 2, allocation=None,
    )
    tail = [(step["command"], step.get("args", [])) for step in dag["steps"]][-4:]
    assert tail == [
        ("decomposePar", ["-force"]), ("mpirun", ["-np", "2", "buildLeadFields", "-parallel"]),
        ("mpirun", ["-np", "2", "cardiacFoam", "-parallel"]), ("reconstructPar", []),
    ]
