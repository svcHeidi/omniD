"""Every cardiacFOAM record declares a case signature, and the signatures tell the sibling cases apart.

The case folders under ``fixtures/tutorials`` are the matcher's input; they are moved to places no record hints, so
each record can only find its case by what its dictionaries select. Which tutorial is where is the test's choice,
not a claim about cardiacFOAM.
"""
from __future__ import annotations

import dataclasses
import shutil
from pathlib import Path

import pytest

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.repository import Repository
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
    hints = sorted({record.native_case_relpath for record in _FIXTURED.values()})
    for hint in hints:
        destination = f"moved/case{len(where)}"
        # A case nested in another (leadFieldECG/sphericalShell) is moved on its own, not inside its parent too.
        nested = {other.rpartition("/")[2] for other in hints if other.startswith(hint + "/")}
        shutil.copytree(_TUTORIALS / hint, root / destination, ignore=lambda _dir, names: nested & set(names))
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


#: cardiacFOAM's ``constant/electroProperties`` of eikonal cases selecting the cable's solver, verbatim: the
#: ``configurationChecks/variants`` ``eikonalECG`` and ``eikonalPurkinje``, and ``manufacturedSolutions/eikonal/cube``.
_EIKONAL_SIBLINGS = {
    "eikonalECG": Path(__file__).parent / "fixtures" / "case_signature" / "eikonalECG" / "electroProperties",
    "eikonalPurkinje": Path(__file__).parent / "fixtures" / "case_signature" / "eikonalPurkinje" / "electroProperties",
    "eikonalCube": Path(__file__).parent / "fixtures" / "eikonal_ecg" / "electroProperties",
}
_CABLE = TUTORIAL_RECORDS["cable1DEikonalCV"]


def _eikonal_case(root: Path, relpath: str, electro_properties: Path) -> None:
    (root / relpath / "constant").mkdir(parents=True)
    shutil.copy(electro_properties, root / relpath / "constant" / "electroProperties")


def test_the_eikonal_cable_is_told_from_eikonal_cases_selecting_its_solver_by_what_they_add(tmp_path):
    shutil.copytree(_TUTORIALS / _CABLE.native_case_relpath, tmp_path / "moved" / "cable")
    for name, electro_properties in _EIKONAL_SIBLINGS.items():
        _eikonal_case(tmp_path, name, electro_properties)
    context = load_plugin_context("cardiacfoam")
    found, resolution = resolve_record_case(_CABLE, tmp_path, driver_context=context)
    assert resolution["by"] == "signature" and found.native_case_relpath == "moved/cable"


def test_a_verified_eikonal_case_at_the_cables_path_differs(tmp_path):
    _eikonal_case(tmp_path, _CABLE.native_case_relpath, _EIKONAL_SIBLINGS["eikonalCube"])
    with pytest.raises(TutorialRecordError) as refused:
        resolve_record_case(_CABLE, tmp_path, driver_context=load_plugin_context("cardiacfoam"))
    assert refused.value.code == "record_case_differs"
    detail = refused.value.diagnostics[0].detail
    assert "constant/electroProperties:eikonalSolverCoeffs.verificationModel.type" in detail["differs"]
    assert detail["declares"]["constant/electroProperties:ecgDomains"] == "present"


def test_the_cables_dictionary_among_configuration_checks_is_skipped_only_when_the_repository_says_so(tmp_path):
    shutil.copytree(_TUTORIALS / _CABLE.native_case_relpath, tmp_path / "moved" / "cable")
    _eikonal_case(tmp_path, "checks/eikonal", _TUTORIALS / _CABLE.native_case_relpath / "constant" / "electroProperties")
    context = load_plugin_context("cardiacfoam")
    with pytest.raises(TutorialRecordError) as refused:
        resolve_record_case(_CABLE, tmp_path, driver_context=context)
    assert refused.value.code == "record_case_ambiguous"

    repository = Repository(
        root=tmp_path, plugin="cardiacfoam", tutorials=tmp_path, source=tmp_path / "src", scripts=tmp_path / "scripts",
        configuration_checks=(tmp_path / "checks").resolve(),
    )
    found, resolution = resolve_record_case(
        _CABLE, tmp_path, driver_context=dataclasses.replace(context, repository=repository),
    )
    assert resolution["by"] == "signature" and found.native_case_relpath == "moved/cable"
