"""What OpenFOAM knows (its ODE solvers, the stability of its ddt schemes) is held by the OpenFOAM layer, and cardiacFOAM uses it from there."""
from __future__ import annotations

from omnidriver.cardiacfoam import validation
from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.openfoam.scheme_tables import OpenFoamTableEntry


def test_every_ode_solver_key_takes_its_menu_from_openfoams_ode_solver_table():
    catalogue = CardiacFoamPlugin.get_dictionary_catalog()
    solvers = {
        document: [entry for entry in catalogue.entries_for(document) if entry.driver_path.endswith(".solver")]
        for document in ("ionicProperties", "conductionSystemProperties", "ecgProperties", "activeTensionProperties",
                         "electroMechanicalProperties", "prePacingProperties")
    }
    assert {document: len(entries) for document, entries in solvers.items()} == {
        "ionicProperties": 1, "conductionSystemProperties": 1, "ecgProperties": 2, "activeTensionProperties": 1,
        "electroMechanicalProperties": 2, "prePacingProperties": 2,
    }
    entries = [entry for group in solvers.values() for entry in group]
    assert all(isinstance(entry, OpenFoamTableEntry) and entry.table == "ODESolver" for entry in entries)
    assert {entry.value_kind for entry in entries} == {"word"}


def test_the_ddt_stability_limits_are_not_restated_here():
    assert not hasattr(validation, "_DDT_STABILITY_LIMIT")


def test_the_ddt_stability_bounds_are_not_restated_in_notes_or_docstrings():
    import re

    from omnidriver.cardiacfoam.dict_entries_catalog import ELECTRO_ENTRY_GROUPS

    texts = [entry.notes for group in ELECTRO_ENTRY_GROUPS.values() for entry in group]
    texts.append(validation._evaluate_pvj_stability.__doc__)
    restated = re.compile(r"\b[24]\b[^.]{0,40}\b(Euler|backward)\b|\b(Euler|backward)\b[^.]{0,20}\b[24]\b")
    assert not [text for text in texts if restated.search(text)]
