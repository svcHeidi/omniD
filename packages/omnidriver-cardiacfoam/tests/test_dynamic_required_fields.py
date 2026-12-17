"""Required-field enforcement inside every configured network: a network's ``coupling`` block can otherwise reach
the solver missing a key."""

from __future__ import annotations

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.openfoam.case_rules import rule_diagnostics

_DOCUMENT = "conductionSystemProperties"


def _found(context):
    entries = CardiacFoamPlugin.get_dictionary_catalog().entries_for(_DOCUMENT)
    return rule_diagnostics(entries, {"myocardiumModel": "monodomain", **context}, document=f"constant/{_DOCUMENT}")


def _fields(context) -> list[str]:
    return sorted(item.field for item in _found(context))


def test_a_coupling_missing_a_required_leaf_is_reported():
    assert "netA.coupling.couplingMode" in _fields({
        "netA.conductionSystemDomain": "purkinjeGraphModel",
        "netA.coupling.type": "eikonalMonodomainPvjCoupler",
    })


def test_a_network_without_a_coupling_type_is_reported():
    assert "netA.coupling.type" in _fields({"netA.conductionSystemDomain": "purkinjeGraphModel"})


def test_sibling_networks_are_scoped_independently():
    """One network's value must never satisfy another's requirement."""
    fields = _fields({
        "netA.graphFile": "purkinjeGraph", "netA.chi": 140000, "netA.cm": 0.01,
        "netA.coupling.type": "reactionDiffusionPvjCoupler",
        "netA.coupling.couplingMode": "bidirectional",
        "netA.purkinjeFibreRadius": 1e-5,
        "netA.ionic.ionicModel": "Stewart",
        "netA.ionic.solver": "RKF45",
        "netB.coupling.type": "reactionDiffusionPvjCoupler",
    })
    assert not [field for field in fields if field.startswith("netA.")], fields
    assert "netB.coupling.couplingMode" in fields


_RADIUS = "net.purkinjeFibreRadius"


def _bidirectional(mode, **extra):
    return {
        "net.conductionSystemDomain": "purkinjeGraphModel",
        "net.conductionSystemSolver": "monodomain1DSolver",
        "net.coupling.type": "reactionDiffusionPvjCoupler",
        "net.coupling.couplingMode": mode,
        **extra,
    }


def test_the_fibre_radius_is_required_once_a_coupling_is_bidirectional():
    assert _RADIUS in _fields(_bidirectional("bidirectional"))
    assert _RADIUS not in _fields(_bidirectional("unidirectional"))
    assert _RADIUS not in _fields(_bidirectional("bidirectional", **{_RADIUS: 1.7e-5}))


def test_the_fibre_radius_must_be_above_zero():
    assert _RADIUS in _fields(_bidirectional("bidirectional", **{_RADIUS: 0.0}))
