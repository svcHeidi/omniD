"""The models the cardiac plugin resolves from a case's electro files, and the fields it then offers for sampling,
on records' native cases kept as fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.core.plugin_interface import driver_context as _driver_context
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin
from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin

# Two adapters are installed side by side, so there is no ambient default
# left to discover. A test that means cardiacFoam says so.
_CTX = _driver_context(OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:case_introspection_capability")
PROTOCOLS = Path(__file__).resolve().parent / "fixtures" / "tutorials" / "electrophysiologyProtocols"


@pytest.mark.parametrize(("case", "resolved"), [
    pytest.param(
        "rotorInstability", {"solver": "monodomain", "ionic_model": "BuenoOrovio", "active_tension": None},
        id="tissue",
    ),
    # A single cell's active tension couples to no mechanics, so it implies no solid region.
    pytest.param(
        "singleCell", {"solver": "singleCell", "ionic_model": "TWorld", "active_tension": "LandNiedererTWorld"},
        id="single-cell-with-active-tension",
    ),
])
def test_a_case_resolves_its_models_and_offers_the_solvers_fields_with_no_solid_region(case, resolved):
    assert _CTX.stack.call("resolve_case_models", PROTOCOLS / case) == resolved
    fields = _CTX.stack.call("get_samplable_fields", resolved)
    assert {"Vm", "activationTime"} <= set(fields["region0"])
    assert fields["solid"] == ()


def test_missing_case_file_resolves_to_none_without_raising(tmp_path: Path) -> None:
    resolved = _CTX.stack.call("resolve_case_models", tmp_path)
    assert resolved == {"solver": None, "ionic_model": None, "active_tension": None}
