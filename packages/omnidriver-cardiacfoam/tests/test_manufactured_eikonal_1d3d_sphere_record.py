"""``manufacturedEikonal1D3DSphere`` against the case folder committed as a fixture
(``fixtures/tutorials/manufacturedSolutions/eikonal/coupled1D3DSphere``): the case plans clean, and each axis does
what its ``Allrun`` option does. Nothing runs a solver."""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
RECORD = "manufacturedEikonal1D3DSphere"
ELECTRO = "constant/electroProperties"
SCHEMES = "system/fvSchemes"
COEFFS = "eikonalSolverCoeffs"
VERIFIER = f"{COEFFS}.verificationModel"
COUPLER = f"{COEFFS}.domainCouplings.purkinjeToMyocardium"
NETWORK = f"{COEFFS}.conductionNetworkDomains.purkinjeNetwork"

#: The ``Allrun``'s own numbers: the wall thickness, ``sigma``, and ``m = sigma/(chi Cm)`` with the case's
#: ``chi 140000`` and ``cm 0.01``.
L, SIGMA, M = 0.0131, 0.4978, 0.4978 / 1400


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


def _problem(pe: float) -> tuple[float, float]:
    """The ``Allrun``'s awk: ``c0 = Pe sqrt(m)/L``, ``V = c0 sqrt(m)``, ``Tk = 2 L/V``."""
    c0 = pe * math.sqrt(M) / L
    return c0, 2 * L / (c0 * math.sqrt(M))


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


def test_the_allruns_defaults_are_a_ball_a_coupler_seeds_through_one_terminal():
    patches = _patches({})
    c0, terminal_time = _problem(46)
    assert patches[(ELECTRO, f"{COEFFS}.c0")] == {"value": pytest.approx(c0), "dimensions": [0, 0, -0.5, 0, 0, 0, 0]}
    verifier = {key[len(VERIFIER) + 1:]: value for (_document, key), value in patches.items() if key.startswith(VERIFIER)}
    assert verifier == {
        "wallThickness": L, "ballRatio": 0.25, "terminalTime": pytest.approx(terminal_time), "sigma": SIGMA,
        "axes": [1, 1, 1], "angle": 0.7,
    }
    assert patches[(ELECTRO, f"{COUPLER}.electroDomainCoupler")] == "eikonalPvjCoupler"
    assert patches[(ELECTRO, f"{COUPLER}.seedProfile")] == "front"
    assert patches[(ELECTRO, f"{COUPLER}.pvjRadius")] == pytest.approx(0.25 * L)
    assert patches[(ELECTRO, f"{COUPLER}.couplingMode")] == "unidirectional"
    assert patches[(ELECTRO, f"{NETWORK}.purkinjeGraphModelCoeffs.conductionSystemSolver")] == "eikonalSolver1D"
    assert patches[(ELECTRO, f"{NETWORK}.purkinjeGraphModelCoeffs.purkinjeCV")]["value"] == 3.33


def test_the_default_mesh_is_the_allruns():
    assert _gmsh({}) == {
        "seed": "1", "Ro": repr(L * 1.25), "lc": repr(L / 10), "ax": "1", "ay": "1", "az": "1", "angle": "0.7",
    }


@pytest.mark.parametrize("profile", ["flat", "front", "curvedFront"])
def test_a_seed_profile_of_a_coupler_is_the_couplers(profile):
    patches = _patches({"seedProfile": profile})
    assert patches[(ELECTRO, f"{COUPLER}.seedProfile")] == profile
    assert (ELECTRO, f"{VERIFIER}.seedProfile") not in patches


def test_the_exact_profile_is_the_verifiers_and_writes_no_graph_or_coupler():
    patches = _patches({"seedProfile": "exact"})
    assert patches[(ELECTRO, f"{VERIFIER}.seedProfile")] == "exact"
    assert not [key for _document, key in patches if ".conductionNetworkDomains." in key or ".domainCouplings." in key]


def test_the_regressions_curved_front_run_is_pe_21_on_20_cells_across_the_wall():
    study = {"seedProfile": "curvedFront", "PeL": 21, "numberCells": 20}
    patches = _patches(study)
    c0, terminal_time = _problem(21)
    assert patches[(ELECTRO, f"{COEFFS}.c0")]["value"] == pytest.approx(c0)
    assert patches[(ELECTRO, f"{VERIFIER}.terminalTime")] == pytest.approx(terminal_time)
    assert _gmsh(study)["lc"] == repr(L / 20)


def test_the_ball_ratio_sizes_the_sphere_the_verifier_and_the_support():
    study = {"ballRatio": 0.4}
    patches = _patches(study)
    assert _gmsh(study)["Ro"] == repr(L * 1.4)
    assert patches[(ELECTRO, f"{VERIFIER}.ballRatio")] == 0.4
    assert patches[(ELECTRO, f"{COUPLER}.pvjRadius")] == pytest.approx(0.4 * L)


def test_axes_make_ellipsoids_which_the_verifier_holds_flat_unless_exact():
    study = {"axes": [1, 2, 3]}
    patches = _patches(study)
    assert {name: _gmsh(study)[name] for name in ("ax", "ay", "az")} == {"ax": "1", "ay": "2", "az": "3"}
    assert patches[(ELECTRO, f"{VERIFIER}.axes")] == [1, 2, 3]
    assert patches[(ELECTRO, f"{VERIFIER}.seedProfile")] == "flat"
    assert not [key for _document, key in patches if ".domainCouplings." in key]
    assert _patches({**study, "seedProfile": "exact"})[(ELECTRO, f"{VERIFIER}.seedProfile")] == "exact"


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


def test_the_conormal_stabilisation_flag_is_the_solvers_key():
    assert _patches({"conormalStabilisation": True})[(ELECTRO, f"{COEFFS}.eikonalConormalStabilisation")] is True


def test_a_chi_and_cm_the_case_lacks_refuse_the_derivation_by_name(tmp_path):
    case = tmp_path / "case"
    (case / "constant").mkdir(parents=True)
    source = (TUTORIALS / "manufacturedSolutions/eikonal/coupled1D3DSphere/constant/electroProperties").read_text()
    chi = "chi                 [ 0 -1 0 0 0 0 0 ] 140000;"
    assert chi in source
    (case / "constant" / "electroProperties").write_text(source.replace(chi, ""))
    derivation = next(d for d in TUTORIAL_RECORDS[RECORD].derivations if d.name == "radialAllrun")
    with pytest.raises(TutorialRecordError, match="eikonalSolverCoeffs.chi"):
        derivation.derive({}, case)
