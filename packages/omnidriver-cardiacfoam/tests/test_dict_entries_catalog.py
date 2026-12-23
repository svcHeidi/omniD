"""Gates over the whole cardiacFOAM dictionary catalogue: one group per electro file, unique paths, a phase for every
entry, and recommended active-tension exports the model offers; and an active-tension file that names no model."""
from __future__ import annotations

import shutil
from pathlib import Path

from omnidriver.cardiacfoam.active_tension_catalog import ACTIVE_TENSION_MODEL_CATALOG
from omnidriver.cardiacfoam.common_dict_entries import PHYSICS_PROPERTY_ENTRIES
from omnidriver.cardiacfoam.detection import active_tension_model_name
from omnidriver.cardiacfoam.dict_entries_catalog import ELECTRO_ENTRY_GROUPS
from omnidriver.cardiacfoam.electro_files import ELECTRO_FILES, read_electro_case
from omnidriver.core.plugin_interface import load_plugin_context
from cardiacfoam_tutorials import TUTORIALS

SINGLE_CELL = TUTORIALS / "electrophysiologyProtocols" / "singleCell"
VALID_PHASES = {"anatomy", "physics", "stimulus", "solver"}


def _all_entries():
    yield from PHYSICS_PROPERTY_ENTRIES
    for group in ELECTRO_ENTRY_GROUPS.values():
        yield from group


def test_every_electro_file_has_one_catalogue_group():
    assert set(ELECTRO_ENTRY_GROUPS) == set(ELECTRO_FILES)


def test_catalog_paths_are_unique():
    documented = [entry.driver_path for entry in load_plugin_context("cardiacfoam").stack.call("get_dict_entries")]
    assert len(documented) == len(set(documented))


def test_each_recommended_export_is_a_name_the_model_offers():
    for name, model in ACTIVE_TENSION_MODEL_CATALOG.items():
        assert set(model.recommended_exports) <= set(model.output_variables), name


def test_an_active_tension_file_naming_no_model_has_no_model(tmp_path):
    case = shutil.copytree(SINGLE_CELL, tmp_path / "singleCell")
    tension = case / "constant" / "activeTensionProperties"
    assert "activeTensionModel LandNiedererTWorld;" in tension.read_text()
    tension.write_text(tension.read_text().replace("activeTensionModel LandNiedererTWorld;", ""))

    assert active_tension_model_name(read_electro_case(case)) is None


def test_every_dict_entry_has_at_least_one_phase():
    unclassified = [e.driver_path for e in _all_entries() if not e.phases]
    assert not unclassified, f"{len(unclassified)} entries have no phases: {', '.join(unclassified[:10])}"


def test_every_phase_value_is_a_valid_literal():
    invalid = [(e.driver_path, sorted(e.phases - VALID_PHASES)) for e in _all_entries() if e.phases - VALID_PHASES]
    assert not invalid, f"invalid phases: {invalid}"


def test_a_verification_tension_model_is_offered_to_a_manufactured_ionic_model_only():
    from omnidriver.cardiacfoam.dict_entries_catalog import ACTIVE_TENSION_MODELS_BY_IONIC_MODEL as menus

    assert "ManufacturedElectromechanics" in menus["monodomainFDAManufactured"]
    assert "ManufacturedElectromechanics" not in menus["BuenoOrovio"]
    assert "NashPanfilov" in menus["BuenoOrovio"]
