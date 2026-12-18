"""The cardiac stack's capability manifest: the fields a resolved model offers for sampling, by region, and what
``describe`` lists without a repository."""

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.core.introspection import describe_stack
from omnidriver.core.plugin_interface import driver_context as _driver_context
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin

# Two adapters are installed side by side, so there is no ambient default
# left to discover. A test that means cardiacFoam says so.
_CTX = _driver_context(OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:capability_manifest")


def _samplable(solver: str | None = None, ionic_model: str | None = None, active_tension: str | None = None):
    resolved = {"solver": solver, "ionic_model": ionic_model, "active_tension": active_tension}
    return _CTX.stack.call("get_samplable_fields", resolved)


def test_a_tissue_with_active_tension_has_a_solid_region_with_its_fields():
    """No fixture holds an electromechanical tissue, so the resolved models are given."""
    solid = _samplable(solver="monodomain", ionic_model="TNNP", active_tension="LandNiederer")["solid"]
    assert {"Ta", "lambda", "XW"} <= set(solid)


def test_an_ionic_model_the_catalogue_lacks_still_offers_the_solvers_fields():
    assert "Vm" in _samplable(ionic_model="NotARealModel")["region0"]


def test_without_a_repository_describe_lists_no_utility_and_says_why():
    listed = describe_stack(_CTX)["capability_manifest"]
    assert (listed["utilities"], listed["allowed_commands"]["utilities"]) == ({}, [])
    assert "no repository was supplied" in listed["utilities_note"]
