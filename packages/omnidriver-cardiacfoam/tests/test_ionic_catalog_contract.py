"""Every ionic model's recommended exports name a variable the model has."""

from __future__ import annotations

from omnidriver.cardiacfoam.ionic_model_catalog import IONIC_MODEL_CATALOG

# Voltage and calcium spellings some models recommend that name no state or algebraic variable.
_VOLTAGE_AND_CALCIUM_ALIASES = {"membrane_V", "calcium_Cai", "Cass", "Vm", "V", "Cai"}


def test_recommended_exports_are_states_algebraics_or_voltage_and_calcium_aliases() -> None:
    bad = {
        name: unknown for name, entry in IONIC_MODEL_CATALOG.items()
        if (unknown := set(entry.recommended_exports) - set(entry.states) - set(entry.algebraic)
            - _VOLTAGE_AND_CALCIUM_ALIASES)
    }
    assert bad == {}
