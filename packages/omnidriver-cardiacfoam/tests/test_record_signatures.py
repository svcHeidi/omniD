"""Every cardiacFOAM record declares a case signature, and the signatures tell the sibling cases apart.

The case folders under ``fixtures/tutorials`` are the matcher's input; they are moved to places no record hints, so
each record can only find its case by what its dictionaries select. Which tutorial is where is the test's choice,
not a claim about cardiacFOAM.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.tutorial_records import TutorialRecordError, resolve_record_inputs

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS

_TUTORIALS = Path(__file__).parent / "fixtures" / "tutorials"

#: The records whose case folder the fixtures hold.
_FIXTURED = {
    name: record for name, record in TUTORIAL_RECORDS.items()
    if record.native_case_relpath and (_TUTORIALS / record.native_case_relpath / "constant").is_dir()
}


@pytest.mark.parametrize("name", sorted(TUTORIAL_RECORDS))
def test_every_record_declares_a_case_signature(name):
    assert TUTORIAL_RECORDS[name].signature is not None


@pytest.fixture(scope="module")
def moved_root(tmp_path_factory) -> tuple[Path, dict[str, str]]:
    """Every fixtured case folder copied under ``moved/<n>``, and where each record's hint went."""
    root = tmp_path_factory.mktemp("moved")
    where: dict[str, str] = {}
    for hint in sorted({record.native_case_relpath for record in _FIXTURED.values()}):
        destination = f"moved/case{len(where)}"
        shutil.copytree(_TUTORIALS / hint, root / destination)
        where[hint] = destination
    return root, where


@pytest.mark.parametrize("name", sorted(_FIXTURED))
def test_a_record_finds_its_own_case_among_the_moved_siblings(name, moved_root):
    root, where = moved_root
    record = _FIXTURED[name]
    found, resolution = resolve_record_case(record, root, driver_context=load_plugin_context("cardiacfoam"))
    assert resolution["by"] == "signature"
    assert found.native_case_relpath == where[record.native_case_relpath]


def test_the_variant_inputs_of_a_moved_case_follow_it(moved_root):
    root, where = moved_root
    record = TUTORIAL_RECORDS["purkinjeRestitution2DRetrograde"]
    found, _ = resolve_record_case(record, root, driver_context=load_plugin_context("cardiacfoam"))
    (resolved,) = resolve_record_inputs(found, None, cases_root=root)
    assert resolved.path == root / where[record.native_case_relpath]


def test_a_purkinje_variant_is_found_only_where_its_own_dictionary_is(tmp_path):
    case = tmp_path / "somewhere"
    shutil.copytree(_TUTORIALS / "electrophysiologyProtocols" / "purkinjeRestitution2D", case)
    (case / "constant" / "electroProperties.retrograde").unlink()
    context = load_plugin_context("cardiacfoam")
    for name in ("purkinjeRestitution2DAntegrade", "purkinjeRestitution2DMonodomain"):
        _, resolution = resolve_record_case(TUTORIAL_RECORDS[name], tmp_path, driver_context=context)
        assert resolution["by"] == "signature"
    with pytest.raises(TutorialRecordError) as refused:
        resolve_record_case(TUTORIAL_RECORDS["purkinjeRestitution2DRetrograde"], tmp_path, driver_context=context)
    assert refused.value.code == "record_case_not_found"


def test_the_eikonal_cable_is_told_from_an_eikonal_case_selecting_the_same_by_its_probe_line(tmp_path):
    cable = _TUTORIALS / TUTORIAL_RECORDS["cable1DEikonalCV"].native_case_relpath
    shutil.copytree(cable, tmp_path / "moved" / "cable")
    (tmp_path / "variants" / "eikonal" / "constant").mkdir(parents=True)
    shutil.copy(cable / "constant" / "electroProperties", tmp_path / "variants" / "eikonal" / "constant")
    context = load_plugin_context("cardiacfoam")
    found, resolution = resolve_record_case(TUTORIAL_RECORDS["cable1DEikonalCV"], tmp_path, driver_context=context)
    assert resolution["by"] == "signature" and found.native_case_relpath == "moved/cable"

    (tmp_path / "moved" / "cable" / "system" / "cableProbes").unlink()
    with pytest.raises(TutorialRecordError) as refused:
        resolve_record_case(TUTORIAL_RECORDS["cable1DEikonalCV"], tmp_path, driver_context=context)
    assert refused.value.code == "record_case_not_found"
    assert {item["path"]: item["differs"] for item in refused.value.diagnostics[0].detail["candidates"]} == {
        "moved/cable": ["system/cableProbes"], "variants/eikonal": ["system/cableProbes"],
    }
