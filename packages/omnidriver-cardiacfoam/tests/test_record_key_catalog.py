"""The cardiacFOAM stack's ``get_record_key_catalog`` over case files kept as input
(``restitutionCurves_s1s2Protocol``, ``singleCell``): it lists what ``record_key_validator`` accepts and nothing it
refuses; both are the same three rules (``record_key_validation``). ``partition_record_keys`` sorts it by the case."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from foamlib import FoamFile

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.cardiacfoam.electro_files import read_electro_case
from omnidriver.cardiacfoam.record_key_validation import record_key_validator
from omnidriver.core.plugin_interface import KeyPartition, load_plugin_context
from omnidriver.core.runtime.record_surface import ANY_KEY, record_key_partition

PROTOCOLS = Path(__file__).resolve().parent / "fixtures" / "tutorials" / "electrophysiologyProtocols"
CASE = PROTOCOLS / "restitutionCurves_s1s2Protocol"
SINGLE_CELL = PROTOCOLS / "singleCell"


def _catalogue(case=CASE):
    context = load_plugin_context("cardiacfoam")
    return context.stack.call("get_record_key_catalog", case, driver_context=context)


def test_a_file_scope_token_is_stripped_and_only_the_files_the_case_holds_are_listed():
    keys = {(e["document"], e["key"]) for e in _catalogue()}
    assert not [k for k in keys if "$" in k[1]]
    assert ("constant/ionicProperties", "tissue") in keys
    assert ("constant/electroProperties", "electroModel") in keys
    assert ("constant/physicsProperties", "type") in keys
    held = {"constant/electroProperties", "constant/ionicProperties", "constant/physicsProperties"}
    assert {document for document, _ in keys if document.startswith("constant/")} == held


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
    assert "tissue" in checked and "electroModel" in checked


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


def test_describe_rules_out_only_the_keys_the_cases_own_model_excludes():
    plugin = CardiacFoamPlugin()
    listed = plugin.get_record_key_catalog(CASE, driver_context=None)
    partition = plugin.partition_record_keys(KeyPartition(active=listed), CASE)
    assert partition.ruled_out, "a single-cell case rules out the keys only a tissue model reads"
    assert ("constant/ionicProperties", "tissue") in {(e["document"], e["key"]) for e in partition.active}
    selectors = read_electro_case(CASE).selectors

    def values(relation, item, selector):
        named = item.get(relation, {}).get(selector)
        return None if named is None else [named] if isinstance(named, str) else named

    def excludes(item, selector):
        applicable, forbidden = values("applicable_when", item, selector), values("forbidden_when", item, selector)
        return (applicable is not None and selectors.get(selector) not in applicable) or selectors.get(selector) in (forbidden or [])

    for item in partition.ruled_out:
        assert any(excludes(item, selector) for selector in ("electroModel", "myocardiumModel")), item["key"]
    # A document with no key ruled out or switched on by a block keeps its listing, with the case's value added.
    judged = {e["document"] for e in partition.ruled_out} | {e["document"] for g in partition.reachable for e in g.keys}
    assert [e for e in listed if e["document"] not in judged] == [
        {name: field for name, field in e.items() if name != "value"}
        for e in partition.active if e["document"] not in judged
    ]
    assert len(partition.ruled_out_why) == 1 and "electroModel" in partition.ruled_out_why[0]
    assert "catalog" not in partition.ruled_out_why[0] and "<record>" not in partition.ruled_out_why[0]


def test_a_case_with_no_electro_properties_is_left_active(tmp_path):
    plugin = CardiacFoamPlugin()
    partition = KeyPartition(active=({"document": "system/controlDict", "key": "<any>", "validated": False},))
    assert plugin.partition_record_keys(partition, tmp_path) == partition


def _partition(case=SINGLE_CELL):
    return record_key_partition(case, driver_context=load_plugin_context("cardiacfoam"))


def test_single_cell_lists_its_own_keys_active_and_its_features_reachable():
    partition = _partition()
    active = {(e["document"], e["key"]): e for e in partition.active}
    assert active[("constant/ionicProperties", "ionicModel")]["value"] == "TWorld"
    assert active[("constant/activeTensionProperties", "activeTensionModel")]["value"] == "LandNiedererTWorld"
    assert active[("constant/ionicProperties", "outputVariables.export")]["value"] == ["Vm", "cai"]
    assert active[("constant/electroProperties", "activeTension")]["value"] is True
    features = ("ionicModels.", "ionicHeterogeneity.", "ionicConstantOverrides.")
    assert not [key for document, key in active if document == "constant/ionicProperties" and key.startswith(features)]
    names = {group.name for group in partition.reachable}
    assert {"block:ionicModels", "block:ionicHeterogeneity", "block:ionicConstantOverrides"} <= names
    assert not [key for group in partition.reachable for key in group.enabled_by if key.startswith("$")]


def test_the_system_and_physics_documents_are_judged_by_the_case_too():
    active = {(e["document"], e["key"]): e for e in _partition().active}
    assert active[("system/controlDict", "deltaT")]["value"] == 1e-6
    assert active[("system/controlDict", "endTime")]["value"] == 2
    assert active[("constant/physicsProperties", "type")]["value"] == "electroModel"


_PRE_PACING = """FoamFile { version 2.0; format ascii; class dictionary; object prePacingProperties; }
tolerance 1e-4;
singleCellStimulus { stim_start 20; stim_duration 1; }
"""


@pytest.mark.parametrize("folder, read", [("rotorInstability", True), ("singleCell", False)])
def test_pre_pacing_is_judged_by_the_solver_of_its_case(tmp_path, folder, read):
    import shutil

    case = shutil.copytree(PROTOCOLS / folder, tmp_path / folder)
    (case / "constant" / "prePacingProperties").write_text(_PRE_PACING)
    partition = _partition(case)
    document = "constant/prePacingProperties"
    active = {e["key"]: e for e in partition.active if e["document"] == document}
    ruled_out = [e["key"] for e in partition.ruled_out if e["document"] == document]
    if read:
        assert active["tolerance"]["value"] == 1e-4 and active["singleCellStimulus.stim_start"]["value"] == 20
        assert not ruled_out
        regions = {e["key"] for g in partition.reachable if g.name == "block:regions" for e in g.keys}
        assert "regions.<region_name>.tolerance" in regions
    else:
        assert not active and "tolerance" in ruled_out


def test_no_key_a_study_could_switch_on_is_ruled_out():
    from omnidriver.cardiacfoam.dict_entries_catalog import ELECTRO_ENTRY_GROUPS
    from omnidriver.cardiacfoam.record_key_validation import ELECTRO_ENTRIES_BY_PATH
    from omnidriver.openfoam.case_rules import judge_entry

    case = read_electro_case(SINGLE_CELL)
    partition = _partition()
    assert partition.ruled_out
    for item in partition.ruled_out:
        name = item["document"].rsplit("/", 1)[-1]
        judged = judge_entry(
            ELECTRO_ENTRIES_BY_PATH[item["driver_path"]], case.context(name), entries=ELECTRO_ENTRY_GROUPS[name],
        )
        assert {"electroModel", "myocardiumModel"} & set(judged.unmet), item["key"]


@pytest.mark.parametrize("case", [SINGLE_CELL, CASE], ids=["singleCell", "restitutionCurves_s1s2Protocol"])
def test_every_catalogued_key_is_in_exactly_one_tier(case):
    partition = _partition(case)
    tiers = [*partition.active, *(e for g in partition.reachable for e in g.keys), *partition.ruled_out]
    assert Counter((e["document"], e["key"]) for e in tiers) == Counter((e["document"], e["key"]) for e in _catalogue(case))


@pytest.mark.parametrize("case", [SINGLE_CELL, CASE], ids=["singleCell", "restitutionCurves_s1s2Protocol"])
def test_the_partition_is_deterministic(case):
    def printed():
        partition = _partition(case)
        return json.dumps([
            list(partition.active), [[g.name, dict(g.enabled_by), list(g.keys)] for g in partition.reachable],
            list(partition.ruled_out), list(partition.ruled_out_why),
        ])

    assert printed() == printed()


def _main(capsys, *argv):
    from omnidriver.cli import main

    status = main([*argv, "--plugin", "cardiacfoam"])
    return status, json.loads(capsys.readouterr().out)


def _cli(capsys, *argv):
    return _main(capsys, *argv, "--cases-root", str(PROTOCOLS.parent), "--entry", "singleCell")


def _runs_each_reachable_catalog_call_as_given(capsys, reachable, partition, *supplied):
    assert reachable
    groups = {g.name: g for g in partition.reachable}
    for item in reachable:
        status, printed = _main(capsys, *item["catalog"], *supplied)
        assert status == 0, printed
        assert {(e["document"], e["key"]) for e in printed["entries"]} == {
            (k["document"], k["key"]) for k in groups[item["group"]].keys
        }
        assert all("description" in e or "value_kind" in e for e in printed["entries"])


def test_each_reachable_catalog_call_lists_exactly_its_group(capsys):
    _, described = _cli(capsys, "describe")
    _runs_each_reachable_catalog_call_as_given(
        capsys, described["record_surface"]["reachable"], _partition(), "--cases-root", str(PROTOCOLS.parent),
    )


def test_each_reachable_catalog_call_of_a_case_folder_runs_as_given(capsys):
    folder = PROTOCOLS / "rotorInstability"
    status, described = _main(capsys, "describe", "--case", str(folder))
    assert status == 0, described
    surface = described["record_surface"]
    assert all(item["catalog"][1:3] == ["--case", str(folder)] for item in surface["reachable"])
    assert surface["ruled_out"]["catalog"] == ["catalog", "--case", str(folder)]
    _runs_each_reachable_catalog_call_as_given(capsys, surface["reachable"], _partition(folder))
    status, printed = _main(capsys, *surface["ruled_out"]["catalog"])
    assert status == 0 and printed["entries"]


def test_an_unknown_group_is_refused_by_name(capsys):
    status, printed = _cli(capsys, "catalog", "--group", "block:noSuchBlock")
    assert status == 1
    assert "block:noSuchBlock" in printed["error"] and "block:ionicModels" in printed["error"]
