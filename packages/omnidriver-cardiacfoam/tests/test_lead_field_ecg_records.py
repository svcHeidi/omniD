"""The two lead-field ECG records against the case folders committed as fixtures
(``fixtures/tutorials/manufacturedSolutions/leadFieldECG`` and its ``sphericalShell``): each axis does what its
``Allrun`` option does, and a parallel run builds the lead fields under the solve's
decomposition. Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
BOX, SHELL = "manufacturedLeadFieldECG", "manufacturedLeadFieldECGShell"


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


def test_alpha_with_another_problem_is_refused():
    with pytest.raises(TutorialRecordError, match="layered only"):
        _preview(BOX, {"alpha": 0.01})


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
