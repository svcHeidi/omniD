"""The sealed-wall key: every myocardium model requires it, and the bath's heart phiE trace is one of the two words
the C++ accepts and is asked of a bidomain heart beside a torso."""

from __future__ import annotations

import pytest

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.openfoam.case_rules import rule_diagnostics

SEALED = "sealedHeartBoundary"
TRACE = "bathHeartPhiETrace"


def _errors(context):
    entries = CardiacFoamPlugin.get_dictionary_catalog().entries_for("myocardiumProperties")
    found = rule_diagnostics(entries, context, document="constant/myocardiumProperties")
    return {item.field: item.message for item in found}


@pytest.mark.parametrize("model", ["monodomain", "bidomain", "eikonal"])
def test_every_myocardium_model_requires_the_sealed_wall_key(model):
    assert SEALED in _errors({"myocardiumModel": model})


def test_the_bath_heart_phie_trace_is_one_of_the_two_words_the_cxx_accepts():
    torso = {"torsoCoupling": "bath"}
    errors = _errors({"myocardiumModel": "bidomain", SEALED: "true", TRACE: "conormal", **torso})
    assert "conormal" in errors[TRACE]
    assert TRACE not in _errors({"myocardiumModel": "bidomain", SEALED: "true", TRACE: "global", **torso})


def test_a_torso_asks_a_bidomain_heart_for_its_phie_trace_and_no_torso_does_not():
    assert TRACE in _errors({"myocardiumModel": "bidomain", SEALED: "true", "torsoCoupling": "leadField"})
    assert TRACE not in _errors({"myocardiumModel": "bidomain", SEALED: "true", "torsoCoupling": "none"})
