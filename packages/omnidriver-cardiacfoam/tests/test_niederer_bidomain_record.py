"""``niederer2011Bidomain`` against its case folder committed as a fixture
(``fixtures/tutorials/benchmarks/NiedererEtAl2011verification/bidomain``): each axis does what its ``Allrun`` option
does, and the case plans clean. Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
RECORD = "niederer2011Bidomain"
ELECTRO = "constant/electroProperties"
MESH = "system/blockMeshDict"
CONTROL = "system/controlDict"


def _patches(study: dict) -> dict[tuple[str, str], object]:
    preview = record_execution.preview_record_case(
        TUTORIAL_RECORDS[RECORD], cases_root=TUTORIALS, study_by_source={"base": study},
        driver_context=load_plugin_context("cardiacfoam"),
    )
    return {(patch["document"], ".".join(patch["key_path"])): patch["value"] for patch in preview["patches"]}


def test_the_case_plans_clean(tmp_path):
    report = strict_plan(
        RECORD, overrides={"cases_root": str(TUTORIALS)},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    errors = [
        d.message for group in (report.plugin_diagnostics, report.configuration_diagnostics)
        for d in group if d.level == "error"
    ]
    assert errors == []


def test_dx_sets_the_case_variables_the_block_counts_by():
    assert _patches({"dx": 0.0005}) == {(MESH, "_nx"): 40, (MESH, "_ny"): 6, (MESH, "_nz"): 14}


def test_a_dx_that_does_not_divide_the_slab_is_refused():
    with pytest.raises(TutorialRecordError, match="does not evenly divide"):
        _patches({"dx": 0.0003})


def test_dt_and_end_time_set_the_control_dictionary():
    assert _patches({"dt": 5e-06, "endTime": 0.08}) == {
        (CONTROL, "deltaT"): 5e-06, (CONTROL, "endTime"): 0.08, (CONTROL, "writeInterval"): 0.08,
    }


def test_published_conductivities_replace_the_equal_ones():
    assert _patches({"conductivity": "equal"}) == {}
    published = _patches({"conductivity": "published"})
    assert published[(ELECTRO, "bidomainSolverCoeffs.conductivityIntracellular")]["value"] == [0.17, 0, 0, 0.019, 0, 0.019]
    assert published[(ELECTRO, "bidomainSolverCoeffs.conductivityExtracellular")]["value"] == [0.62, 0, 0, 0.24, 0, 0.24]
