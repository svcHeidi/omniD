"""``manufacturedMonodomain1D3DShell`` against the case folder committed as a fixture
(``fixtures/tutorials/manufacturedSolutions/monodomain/coupled1D3DShell``): each axis does
what its ``Allrun`` option does. Nothing runs a solver."""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
RECORD = "manufacturedMonodomain1D3DShell"
CONTROL = "system/controlDict"


def _preview(study: dict) -> dict:
    return record_execution.preview_record_case(
        TUTORIAL_RECORDS[RECORD], cases_root=TUTORIALS, study_by_source={"base": study},
        driver_context=load_plugin_context("cardiacfoam"),
    )


def _patches(study: dict) -> dict[tuple[str, str], object]:
    return {(patch["document"], ".".join(patch["key_path"])): patch["value"] for patch in _preview(study)["patches"]}


def _gmsh(study: dict) -> list[str]:
    return _preview(study)["workflow_commands"]["gmsh"]


def test_the_mesh_is_gmsh_tetrahedra_of_the_cases_n_and_seed_one():
    assert _gmsh({}) == [
        "gmsh", "-o", "shell.msh", "-format", "msh2", "-3", "shell.geo.template",
        "-setnumber", "lc", str(1 / 12), "-setnumber", "seed", "1",
    ]


def test_endtime_sets_the_write_interval_and_the_step_the_allrun_takes_for_it():
    patches = _patches({"numberCells": 10, "endTime": 0.1})
    assert patches[(CONTROL, "endTime")] == 0.1
    assert patches[(CONTROL, "writeInterval")] == 0.1
    assert patches[(CONTROL, "deltaT")] == pytest.approx(0.1 / math.ceil(0.1 / 0.00892857), rel=1e-12)


def test_dt_replaces_the_derived_time_step():
    patches = _patches({"numberCells": 14, "dt": 0.001})
    assert patches[(CONTROL, "deltaT")] == 0.001


def test_seed_replaces_the_default_gmsh_seed():
    assert _gmsh({"seed": 3})[-6:] == ["-setnumber", "lc", str(1 / 12), "-setnumber", "seed", "3"]


@pytest.mark.parametrize("study, match", [
    ({"coupling": "mixed"}, "unidirectional"), ({"kernel": "box"}, "gaussian"),
    ({"rPvj": 0}, "more than 0"), ({"radius": -0.1}, "more than 0"), ({"numberCells": 0}, "more than 0"),
    ({"endTime": 0}, "more than 0"), ({"dt": 0}, "more than 0"),
])
def test_a_value_the_allrun_would_refuse_is_refused(study, match):
    with pytest.raises(TutorialRecordError, match=match):
        _preview(study)


def test_a_parallel_run_decomposes_after_the_fields_and_reconstructs_after_the_solve():
    """``decomposePar; runParallel cardiacFoam; reconstructPar``, the fields written serially before the split."""
    chosen = TUTORIAL_RECORDS[RECORD]
    serial = record_execution._workflow_dag_for_record(
        chosen, workflow_step_ids=chosen.step_ids(), command_arguments={},
    )
    dag = record_execution._parallel_workflow_dag(
        chosen, serial, request=True, driver_context=load_plugin_context("cardiacfoam"),
        read_value=lambda document, key_path: 2, allocation=None,
    )
    tail = [(step["command"], step.get("args", [])) for step in dag["steps"]][-4:]
    assert tail == [
        ("setManufacturedFields", []), ("decomposePar", ["-force"]),
        ("mpirun", ["-np", "2", "cardiacFoam", "-parallel"]), ("reconstructPar", []),
    ]
