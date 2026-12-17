"""What the supplied C++ requires of the electro files, as the catalogue's relations judge a case."""

from __future__ import annotations

import pytest

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.cardiacfoam.validation import infer_virtual_presence
from omnidriver.openfoam.case_rules import rule_diagnostics

PURKINJE = "net"


def _entries(document: str):
    return CardiacFoamPlugin.get_dictionary_catalog().entries_for(document)


def _missing(document: str, context: dict) -> set[str]:
    context = dict(context)
    infer_virtual_presence(context)
    return {item.field for item in rule_diagnostics(_entries(document), context, document=f"constant/{document}")}


def test_max_steps_is_optional_because_ode_solver_defaults_it() -> None:
    entry = next(entry for entry in _entries("ionicProperties") if entry.driver_path == "$IONIC.maxSteps")
    assert not entry.required and not entry.required_when
    assert "maxSteps" not in _missing("ionicProperties", {"myocardiumModel": "monodomain", "ionicModel": "BuenoOrovio"})


@pytest.mark.parametrize(("ionic", "needs_solver"), [("BuenoOrovio", True), ("BuenoOroviocompactBatched", False)])
def test_solver_is_required_wherever_the_cell_model_builds_an_ode_solver(ionic: str, needs_solver: bool) -> None:
    context = {"myocardiumModel": "monodomain", "ionicModel": ionic}
    assert ("solver" in _missing("ionicProperties", context)) is needs_solver


def test_ionic_model_or_ionic_models_is_required_and_not_both() -> None:
    assert "ionicModel" in _missing("ionicProperties", {"myocardiumModel": "monodomain"})
    blocks = {"ionicModels.left.cellZone": "left", "ionicModels.left.ionicModel": "BuenoOrovio"}
    assert "ionicModel" not in _missing("ionicProperties", {"myocardiumModel": "monodomain", **blocks})
    assert "ionicModel" in _missing("ionicProperties", {"myocardiumModel": "monodomain", "ionicModel": "TNNP", **blocks})


def test_an_ionic_models_block_selects_its_cells_by_one_means() -> None:
    assert "ionicModels.left.cellZone" in _missing("ionicProperties", {"ionicModels.left.ionicModel": "BuenoOrovio"})
    found = _missing("ionicProperties", {
        "ionicModels.left.ionicModel": "BuenoOrovio", "ionicModels.left.cellZone": "a", "ionicModels.left.field": "t",
    })
    assert {"ionicModels.left.cellZone", "ionicModels.left.field"} & found


def test_a_gradient_axis_must_name_its_field() -> None:
    context = {
        "myocardiumModel": "monodomain",
        "ionicModel": "BuenoOrovio",
        "ionicHeterogeneity.gradientAxes.apicobasal.beta": 2.0,
    }
    assert "ionicHeterogeneity.gradientAxes.apicobasal.field" in _missing("ionicProperties", context)


def test_the_fda_bidomain_verifier_requires_its_reference_point() -> None:
    context = {"myocardiumModel": "bidomain", "verificationModel.type": "manufacturedFDABidomainVerifier"}
    assert "phiERefPoint" in _missing("myocardiumProperties", context)
    assert "phiERefPoint" not in _missing("myocardiumProperties", {"myocardiumModel": "bidomain"})


@pytest.mark.parametrize(
    ("selector", "needs_ionic_model"),
    [
        ({}, True),
        ({f"{PURKINJE}.conductionSystemSolver": "monodomain1DSolver"}, True),
        ({f"{PURKINJE}.conductionSystemSolver": "eikonalSolver1D"}, False),
    ],
)
def test_a_network_without_a_solver_runs_the_default_one_and_needs_its_ionic_model(
    selector: dict, needs_ionic_model: bool,
) -> None:
    context = {"myocardiumModel": "monodomain", f"{PURKINJE}.chi": 1.0, **selector}
    assert (f"{PURKINJE}.ionic.ionicModel" in _missing("conductionSystemProperties", context)) is needs_ionic_model


@pytest.mark.parametrize(("ionic", "needs_solver"), [("Stewart", True), ("StewartcompactBatched", False)])
def test_a_network_solver_is_required_only_where_its_ionic_model_builds_an_ode_solver(ionic: str, needs_solver: bool) -> None:
    context = {"myocardiumModel": "monodomain", f"{PURKINJE}.ionic.ionicModel": ionic}
    assert (f"{PURKINJE}.ionic.solver" in _missing("conductionSystemProperties", context)) is needs_solver


@pytest.mark.parametrize(("ionic", "needs_solver"), [("BuenoOrovio", True), ("BuenoOroviocompactBatched", False)])
def test_a_personalized_template_solver_is_required_only_where_the_ionic_model_builds_an_ode_solver(ionic: str, needs_solver: bool) -> None:
    prefix = "ecg.personalizedTemplates.ionicModelConfig"
    context = {"myocardiumModel": "eikonal", "ecg.ecgSolver": "eikonalECG", f"{prefix}.ionicModel": ionic}
    assert (f"{prefix}.solver" in _missing("ecgProperties", context)) is needs_solver


def test_the_batched_integrator_menu_and_its_review_name_the_two_values_the_cxx_accepts() -> None:
    import json
    from pathlib import Path

    import omnidriver.cardiacfoam as package

    entry = next(entry for entry in _entries("ionicProperties") if entry.driver_path == "$IONIC.batchedIntegrator")
    assert entry.enum_values == ("euler", "rushLarsen")
    reviewed = (Path(package.__file__).parent / "dict_key_allowlist.json").read_text()
    assert "rushLarsenHeun" not in json.dumps(json.loads(reviewed))
