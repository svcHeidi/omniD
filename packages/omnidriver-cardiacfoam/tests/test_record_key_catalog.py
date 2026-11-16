"""The cardiacFOAM stack's ``get_record_key_catalog`` over a native case committed verbatim as a fixture
(``restitutionCurves_s1s2Protocol``): it lists what ``record_key_validator`` accepts and nothing it
refuses; both are the same three rules (``record_key_validation``)."""
from __future__ import annotations

from pathlib import Path

from foamlib import FoamFile

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.cardiacfoam.record_key_validation import record_key_validator
from omnidriver.core.plugin_interface import KeyPartition, load_plugin_context
from omnidriver.core.runtime.record_surface import ANY_KEY

CASE = Path(__file__).resolve().parent / "fixtures" / "tutorials" / "electrophysiologyProtocols" / "restitutionCurves_s1s2Protocol"


def _catalogue(case=CASE):
    context = load_plugin_context("cardiacfoam")
    return context.stack.call("get_record_key_catalog", case, driver_context=context)


def test_the_coeffs_token_is_the_cases_own_solver_scope():
    keys = {(e["document"], e["key"]) for e in _catalogue()}
    assert not [k for k in keys if "$" in k[1]]
    assert ("constant/electroProperties", "singleCellSolverCoeffs.tissue") in keys
    assert ("constant/electroProperties", "myocardiumSolver") in keys
    assert ("constant/physicsProperties", "type") in keys
    assert not [k for k in keys if k[1].startswith(("monodomainSolverCoeffs.", "bidomainSolverCoeffs."))]


def test_every_system_document_of_the_case_is_listed_open_and_nothing_else_is():
    open_entries = [e for e in _catalogue() if e["key"] == ANY_KEY]
    assert sorted(e["document"] for e in open_entries) == sorted(
        p.relative_to(CASE).as_posix() for p in (CASE / "system").rglob("*") if p.is_file()
    )
    assert all(e["validated"] is False and "value_kind" not in e for e in open_entries)


def test_every_listed_key_the_case_holds_is_accepted_by_the_validator_with_its_kind():
    """Values are read typed with foamlib: the stack's config reader answers text, which the shape check is not for."""
    checked = []
    for entry in _catalogue():
        if entry["key"] == ANY_KEY or "<" in entry["key"] or "[Int]" in entry["key"]:
            continue
        key_path = tuple(entry["key"].split("."))
        try:
            value = FoamFile(CASE / entry["document"])[key_path]
        except KeyError:
            continue
        if entry["value_kind"] == "string" and isinstance(value, tuple):
            value = " ".join(str(word) for word in value)  # a scheme phrase is written as text; foamlib reads its words
        assert record_key_validator(entry["document"], key_path, value) == (entry["value_kind"], True), entry
        checked.append(entry["key"])
    assert "singleCellSolverCoeffs.tissue" in checked and "myocardiumSolver" in checked


def test_the_catalogued_control_dict_keys_are_listed_with_their_bounds_beside_the_open_row():
    control = [e for e in _catalogue() if e["document"] == "system/controlDict"]
    delta_t = next(e for e in control if e["key"] == "deltaT")
    assert delta_t["exclusive_minimum"] == 0 and delta_t["value_kind"] == "scalar"
    assert "minimum" not in next(e for e in control if e["key"] == "endTime")
    assert [e for e in control if e["key"] == ANY_KEY] == [{"document": "system/controlDict", "key": ANY_KEY, "validated": False}]


def test_the_fv_schemes_keys_are_listed_with_their_menus_beside_the_open_row():
    fv = [e for e in _catalogue() if e["document"] == "system/fvSchemes"]
    ddt = next(e for e in fv if e["key"] == "ddtSchemes.default")
    assert {"Euler", "backward", "steadyState", "none"} <= set(ddt["menu"]) and ddt["value_kind"] == "string"
    assert any(e["key"] == "gradSchemes.<term>" for e in fv)
    assert [e for e in fv if e["key"] == ANY_KEY] == [{"document": "system/fvSchemes", "key": ANY_KEY, "validated": False}]


def test_a_pre_pacing_file_the_case_holds_is_listed_by_the_keys_a_study_may_set(tmp_path):
    import shutil

    case = tmp_path / "case"
    shutil.copytree(CASE, case)
    (case / "constant" / "prePacingProperties").write_text("FoamFile { version 2.0; format ascii; class dictionary; object x; }\n")
    keys = {e["key"] for e in _catalogue(case) if e["document"] == "constant/prePacingProperties"}
    assert {"tolerance", "maxBeats", "regions.<region_name>.maxBeats", "singleCellStimulus.stim_start", "regions.<region_name>.singleCellStimulus.stim_start"} <= keys
    assert not [key for key in keys if "$" in key]


def test_describe_rules_out_only_the_keys_the_cases_own_solver_excludes():
    plugin = CardiacFoamPlugin()
    listed = plugin.get_record_key_catalog(CASE, driver_context=None)
    partition = plugin.partition_record_keys(KeyPartition(active=listed), CASE)
    kept = {(e["document"], e["key"]) for e in partition.active}
    gone = {(e["document"], e["key"]) for e in partition.ruled_out}
    assert gone, "a single-cell case rules out the keys of the other solvers"
    assert kept | gone == {(e["document"], e["key"]) for e in listed} and not kept & gone
    # What a study can make apply by setting another key (here the ionic model) is not ruled out.
    assert ("constant/electroProperties", "singleCellSolverCoeffs.tissue") in kept
    by_key = {(e["document"], e["key"]): e for e in listed}
    for item in (by_key[key] for key in gone):
        assert (
            "singleCellSolver" not in item.get("applicable_when", {}).get("myocardiumSolver", ["singleCellSolver"])
            or item.get("forbidden_when", {}).get("myocardiumSolver")
        ), item["key"]
    assert any(e.get("applicable_when", {}).get("ionicModel") for e in partition.active)
    assert [e for e in listed if e["document"] != "constant/electroProperties"] == [
        e for e in partition.active if e["document"] != "constant/electroProperties"
    ]
    assert len(partition.ruled_out_why) == 1 and "myocardiumSolver" in partition.ruled_out_why[0]
    assert "omnidriver catalog --entry" in partition.ruled_out_why[0]


def test_a_case_with_no_electro_properties_is_left_active(tmp_path):
    plugin = CardiacFoamPlugin()
    partition = KeyPartition(active=({"document": "system/controlDict", "key": "<any>", "validated": False},))
    assert plugin.partition_record_keys(partition, tmp_path) == partition
