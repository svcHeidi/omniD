"""``manufacturedEikonal1D3DSphere`` against the case folder committed as a fixture
(``fixtures/tutorials/manufacturedSolutions/eikonal/coupled1D3DSphere``): each mesh and scheme option does what its
``Allrun`` option does; ``test_record_axes`` covers the options that write the case's dictionaries. Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
RECORD = "manufacturedEikonal1D3DSphere"
SCHEMES = "system/fvSchemes"
#: The ``Allrun``'s wall thickness.
L = 0.0131


def _preview(study: dict) -> dict:
    return record_execution.preview_record_case(
        TUTORIAL_RECORDS[RECORD], cases_root=TUTORIALS, study_by_source={"base": study},
        driver_context=load_plugin_context("cardiacfoam"),
    )


def _patches(study: dict) -> dict[tuple[str, str], object]:
    return {(patch["document"], ".".join(patch["key_path"])): patch["value"] for patch in _preview(study)["patches"]}


def _gmsh(study: dict) -> dict[str, str]:
    argv = _preview(study)["workflow_commands"]["gmsh"]
    assert argv[argv.index("-nt") : argv.index("-nt") + 2] == ["-nt", "1"]
    return {argv[i + 1]: argv[i + 2] for i, token in enumerate(argv) if token == "-setnumber"}


def test_the_default_mesh_is_the_allruns():
    assert _gmsh({}) == {
        "seed": "1", "Ro": repr(L * 1.25), "lc": repr(L / 10), "ax": "1", "ay": "1", "az": "1", "angle": "0.7",
    }


@pytest.mark.parametrize("study, match", [
    ({"axes": [1, 2, 3], "seedProfile": "front"}, "cannot seed"),
    ({"axes": [1, 0, 3]}, "three positive numbers"),
    ({"seedProfile": "steady"}, "curvedFront"),
    ({"PeL": 0}, "more than 0"), ({"ballRatio": -1}, "more than 0"), ({"numberCells": 0}, "more than 0"),
    ({"convection": "central"}, "linearUpwind"), ({"gradient": "weighted"}, "pointCells"),
    ({"upstream": "limited"}, "pointCellsLimited"),
])
def test_a_value_the_allrun_would_refuse_is_refused(study, match):
    with pytest.raises(TutorialRecordError, match=match):
        _patches(study)


def test_the_gradient_option_is_the_scheme_of_the_activation_time_gradient_and_its_component():
    patches = _patches({"gradient": "pointCells"})
    assert patches[(SCHEMES, "gradSchemes.grad(activationTime)")] == "pointCellsLeastSquares"
    assert patches[(SCHEMES, "gradSchemes.grad(activationTime.component(0))")] == "pointCellsLeastSquares"
    assert _patches({"gradient": "gaussLinear"})[(SCHEMES, "gradSchemes.grad(activationTime)")] == "Gauss linear"
    assert _patches({"gradient": "stock"})[(SCHEMES, "gradSchemes.grad(activationTime)")] == "leastSquares"


@pytest.mark.parametrize("upstream, scheme", [
    ("pointCellsLimited", "cellMDLimited pointCellsLeastSquares 1"), ("stock", "leastSquares"),
])
def test_the_upstream_option_sets_the_limited_gradient(upstream, scheme):
    assert _patches({"upstream": upstream})[(SCHEMES, "gradSchemes.limitedGrad")] == scheme


def test_the_upstream_sealed_option_takes_the_gradient_in_the_convection_which_upwind_replaces():
    divergence = (SCHEMES, "divSchemes.div(phiU,activationTime)")
    assert _patches({"upstream": "sealed"})[divergence] == "Gauss linearUpwind grad(activationTime)"
    assert _patches({"convection": "upwind"})[divergence] == "Gauss upwind"
    assert _patches({"convection": "upwind", "upstream": "sealed"})[divergence] == "Gauss upwind"
    assert divergence not in _patches({"convection": "linearUpwind", "upstream": "stockLimited"})
