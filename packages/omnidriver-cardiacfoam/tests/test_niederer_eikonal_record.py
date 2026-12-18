"""``niederer2011Eikonal`` against its case folder committed as a fixture
(``fixtures/tutorials/benchmarks/NiedererEtAl2011verification/eikonal``): each axis does what its ``Allrun`` option
does. Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
RECORD = "niederer2011Eikonal"
MESH = "system/blockMeshDict"
SOLUTION = "system/fvSolution"


def _preview(study: dict) -> dict:
    return record_execution.preview_record_case(
        TUTORIAL_RECORDS[RECORD], cases_root=TUTORIALS, study_by_source={"base": study},
        driver_context=load_plugin_context("cardiacfoam"),
    )


def _patches(study: dict) -> dict[tuple[str, str], object]:
    return {(patch["document"], ".".join(patch["key_path"])): patch["value"] for patch in _preview(study)["patches"]}


def test_the_workflow_is_the_allruns_without_a_restart_state_redistribution():
    assert _preview({})["workflow_step_ids"] == ["mesh", "setConductivity", "solve", "samplePoints", "sampleLines"]


def test_a_parallel_run_decomposes_the_filled_tensor_and_reconstructs_before_sampling(tmp_path):
    report = strict_plan(
        RECORD, overrides={"cases_root": str(TUTORIALS), "parallel": True},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    steps = report.run_document.to_json()["workflowDag"]["steps"]
    assert [(step["id"], step["command"]) for step in steps] == [
        ("mesh", "blockMesh"), ("setConductivity", "setExprFields"), ("solve.decompose", "decomposePar"),
        ("solve", "mpirun"), ("solve.reconstruct", "reconstructPar"), ("samplePoints", "postProcess"),
        ("sampleLines", "postProcess"),
    ]


def test_dx_sets_the_case_variables_the_block_counts_by():
    assert _patches({"dx": 0.0005}) == {(MESH, "_nx"): 40, (MESH, "_ny"): 6, (MESH, "_nz"): 14}


def test_a_dx_that_does_not_divide_the_slab_is_refused():
    with pytest.raises(TutorialRecordError, match="does not evenly divide"):
        _patches({"dx": 0.0003})


def test_fibres_pick_the_dictionary_setexprfields_fills_the_tensor_from():
    assert _preview({})["workflow_commands"]["setConductivity"] == [
        "setExprFields", "-dict", "system/setExprFieldsDict.aligned",
    ]
    for fibres in ("aligned", "rotated"):
        preview = _preview({"fibres": fibres})
        assert preview["workflow_commands"]["setConductivity"] == [
            "setExprFields", "-dict", f"system/setExprFieldsDict.{fibres}",
        ]
        assert preview["patches"] == []


def test_a_fibre_field_the_case_has_no_dictionary_for_is_refused():
    with pytest.raises(TutorialRecordError, match="not one of"):
        _preview({"fibres": "oblique"})


def test_an_unknown_wall_treatment_is_refused():
    with pytest.raises(TutorialRecordError, match="not one of"):
        _preview({"wall": "insulated"})


def test_the_solver_numbers_set_the_keys_the_allrun_writes_to_local():
    assert _patches({"tolerance": 1e-6, "relaxation": 0.7, "iterations": 100}) == {
        (SOLUTION, "PIMPLE.residualControl.activationTime.tolerance"): 1e-06,
        (SOLUTION, 'relaxationFactors.equations."activationTime.*"'): 0.7,
        (SOLUTION, "PIMPLE.nOuterCorrectors"): 100,
    }


@pytest.mark.parametrize(
    "study", [{"c0": 0}, {"tolerance": 0}, {"relaxation": -0.5}, {"iterations": 0}, {"iterations": 2.5}],
    ids=lambda study: next(iter(study)),
)
def test_a_value_the_allrun_would_not_run_is_refused(study):
    with pytest.raises(TutorialRecordError):
        _preview(study)
