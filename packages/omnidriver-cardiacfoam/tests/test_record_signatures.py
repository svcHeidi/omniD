"""Every cardiacFOAM record declares a case signature, and the signatures tell the sibling cases apart.

The case folders of the supplied checkout, copied, are the matcher's input; they are moved to places no record hints, so
each record can only find its case by what its dictionaries select. Which tutorial is where is the test's choice,
not a claim about cardiacFOAM. The second half follows one record, ``manufacturedMonodomainPseudoECG``, through
every way its case can match, differ or go missing.
"""
from __future__ import annotations

import dataclasses
import re
import shutil
from pathlib import Path

import pytest

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.repository import Repository
from omnidriver.core.tutorial_records import TutorialRecordError

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from cardiacfoam_tutorials import TUTORIALS

_TUTORIALS = TUTORIALS

_HINTS = sorted({record.native_case_relpath for record in TUTORIAL_RECORDS.values()})


@pytest.mark.parametrize("name", sorted(TUTORIAL_RECORDS))
def test_every_record_declares_a_case_signature(name):
    assert TUTORIAL_RECORDS[name].signature is not None


@pytest.fixture(scope="module")
def moved_root(tmp_path_factory) -> tuple[Path, dict[str, str]]:
    """Every record's case folder copied under ``moved/<n>``, and where each record's hint went."""
    root = tmp_path_factory.mktemp("moved")
    where: dict[str, str] = {}
    for hint in _HINTS:
        destination = f"moved/case{len(where)}"
        # A case nested in another (leadFieldECG/sphericalShell) is moved on its own, not inside its parent too.
        nested = {other.rpartition("/")[2] for other in _HINTS if other.startswith(hint + "/")}
        shutil.copytree(_TUTORIALS / hint, root / destination, ignore=lambda _dir, names: nested & set(names))
        where[hint] = destination
    return root, where


@pytest.mark.parametrize("name", sorted(TUTORIAL_RECORDS))
def test_a_record_finds_its_own_case_among_the_moved_siblings(name, moved_root):
    root, where = moved_root
    record = TUTORIAL_RECORDS[name]
    found, resolution = resolve_record_case(record, root, driver_context=load_plugin_context("cardiacfoam"))
    assert resolution["by"] == "signature"
    assert found.native_case_relpath == where[record.native_case_relpath]


def test_a_purkinje_variant_is_found_only_where_its_own_case_is(tmp_path):
    case = tmp_path / "somewhere"
    shutil.copytree(_TUTORIALS / "electrophysiologyProtocols" / "purkinjeRestitution2D", case)
    shutil.rmtree(case / "retrograde")
    context = load_plugin_context("cardiacfoam")
    for name in ("purkinjeRestitution2DAntegrade", "purkinjeRestitution2DMonodomain"):
        _, resolution = resolve_record_case(TUTORIAL_RECORDS[name], tmp_path, driver_context=context)
        assert resolution["by"] == "signature"
    with pytest.raises(TutorialRecordError) as refused:
        resolve_record_case(TUTORIAL_RECORDS["purkinjeRestitution2DRetrograde"], tmp_path, driver_context=context)
    assert refused.value.code == "record_case_not_found"


#: cardiacFOAM's eikonal cases selecting the cable's solver: the ``configurationChecks/variants`` ``eikonalECG`` and
#: ``eikonalPurkinje``, and ``manufacturedSolutions/eikonal/cube``.
_MANUFACTURED = _TUTORIALS / "manufacturedSolutions"
_EIKONAL_SIBLINGS = {
    "eikonalECG": _TUTORIALS / "configurationChecks" / "variants" / "eikonalECG" / "constant",
    "eikonalPurkinje": _TUTORIALS / "configurationChecks" / "variants" / "eikonalPurkinje" / "constant",
    "eikonalCube": _MANUFACTURED / "eikonal" / "cube" / "constant",
}
_CABLE = TUTORIAL_RECORDS["cable1DEikonalCV"]


def _eikonal_case(root: Path, relpath: str, electro_files: Path) -> None:
    shutil.copytree(electro_files, root / relpath / "constant", symlinks=True)


def test_the_eikonal_cable_is_told_from_eikonal_cases_selecting_its_solver_by_what_they_add(tmp_path):
    shutil.copytree(_TUTORIALS / _CABLE.native_case_relpath, tmp_path / "moved" / "cable")
    for name, electro_files in _EIKONAL_SIBLINGS.items():
        _eikonal_case(tmp_path, name, electro_files)
    context = load_plugin_context("cardiacfoam")
    found, resolution = resolve_record_case(_CABLE, tmp_path, driver_context=context)
    assert resolution["by"] == "signature" and found.native_case_relpath == "moved/cable"


def test_a_verified_eikonal_case_at_the_cables_path_differs(tmp_path):
    _eikonal_case(tmp_path, _CABLE.native_case_relpath, _EIKONAL_SIBLINGS["eikonalCube"])
    with pytest.raises(TutorialRecordError) as refused:
        resolve_record_case(_CABLE, tmp_path, driver_context=load_plugin_context("cardiacfoam"))
    assert refused.value.code == "record_case_differs"
    detail = refused.value.diagnostics[0].detail
    assert "constant/myocardiumProperties:verificationModel.type" in detail["differs"]
    assert detail["declares"]["constant/electroProperties:ecg"] == "yes"


def test_the_cables_dictionary_among_configuration_checks_is_skipped_only_when_the_repository_says_so(tmp_path):
    shutil.copytree(_TUTORIALS / _CABLE.native_case_relpath, tmp_path / "moved" / "cable")
    _eikonal_case(tmp_path, "checks/eikonal", _TUTORIALS / _CABLE.native_case_relpath / "constant")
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


_PSEUDO_ECG = TUTORIAL_RECORDS["manufacturedMonodomainPseudoECG"]
_HINT = _PSEUDO_ECG.native_case_relpath


def _case(root: Path, relpath: str, tutorial: str = "cube", *, regression: bool = True, edits=None) -> Path:
    """The constant/ of ``manufacturedSolutions/monodomain/<tutorial>``, links kept; ``edits`` maps a file name to a
    text rewrite of it."""
    case = root / relpath
    case.mkdir(parents=True)
    shutil.copytree(_MANUFACTURED / "monodomain" / tutorial / "constant", case / "constant", symlinks=True)
    for name, edit in (edits or {}).items():
        path = case / "constant" / name
        path.write_text(edit(path.read_text()))
    if regression:
        (case / "regression").mkdir()
        (case / "regression" / "regressionTest.sh").write_text("#!/bin/bash\n")
    return case


def _resolve(root: Path):
    return resolve_record_case(_PSEUDO_ECG, root, driver_context=load_plugin_context("cardiacfoam"))


def _refused(root: Path) -> TutorialRecordError:
    with pytest.raises(TutorialRecordError) as caught:
        _resolve(root)
    return caught.value


def _siblings(root: Path) -> None:
    _case(root, "manufacturedSolutions/monodomain/sphericalShell", "sphericalShell")
    _case(root, "manufacturedSolutions/monodomain/coupled1D3DCube", "coupled1D3DCube")


def test_the_hinted_cube_matches(tmp_path):
    _case(tmp_path, _HINT)
    _siblings(tmp_path)
    record, resolution = _resolve(tmp_path)
    assert record.native_case_relpath == _HINT and resolution["by"] == "hint"


def test_a_renamed_cube_is_found_among_its_siblings(tmp_path):
    _case(tmp_path, "manufacturedSolutions/monodomainPseudoECG")
    _siblings(tmp_path)
    record, resolution = _resolve(tmp_path)
    assert record.native_case_relpath == "manufacturedSolutions/monodomainPseudoECG"
    assert resolution["by"] == "signature" and resolution["hint"] == _HINT


def test_a_cube_switched_to_the_fda_field_still_matches(tmp_path):
    constant = _case(tmp_path, _HINT) / "constant"
    (constant / "myocardiumProperties").unlink()
    (constant / "myocardiumProperties").symlink_to("myocardiumProperties.fda")
    assert _resolve(tmp_path)[1]["by"] == "hint"


def test_another_ionic_model_at_the_hint_is_refused(tmp_path):
    _case(tmp_path, _HINT, edits={
        "ionicProperties": lambda text: re.sub(r"ionicModel\s+monodomainFDAManufactured", "ionicModel BuenoOrovio", text),
    })
    refused = _refused(tmp_path)
    assert refused.code == "record_case_differs"
    detail = refused.diagnostics[0].detail
    assert detail["differs"] == ["constant/ionicProperties:ionicModel"]
    assert detail["declares"]["constant/ionicProperties:ionicModel"] == "BuenoOrovio"


def test_a_cube_without_its_regression_script_is_refused(tmp_path):
    _case(tmp_path, _HINT, regression=False)
    assert _refused(tmp_path).diagnostics[0].detail["differs"] == ["regression"]


def test_only_siblings_is_not_found_and_lists_what_they_declare(tmp_path):
    _siblings(tmp_path)
    refused = _refused(tmp_path)
    assert refused.code == "record_case_not_found"
    candidates = {item["path"]: item for item in refused.diagnostics[0].detail["candidates"]}
    shell = candidates["manufacturedSolutions/monodomain/sphericalShell"]
    assert shell["declares"]["constant/myocardiumProperties:verificationModel.type"] == (
        "manufacturedShellMonodomainVerifier"
    )


def test_two_cubes_away_from_the_hint_are_ambiguous(tmp_path):
    _case(tmp_path, "a/cube")
    _case(tmp_path, "b/cube")
    refused = _refused(tmp_path)
    assert refused.code == "record_case_ambiguous"
    assert [item["path"] for item in refused.diagnostics[0].detail["candidates"]] == ["a/cube", "b/cube"]


def _local(case: Path, **files: str) -> None:
    (case / "local").mkdir()
    for name, text in files.items():
        (case / "local" / name).write_text(text)


def test_the_local_files_allrun_writes_are_read_through_their_includes(tmp_path):
    # The cube's dictionaries include these three, which the signature's slots do not depend on.
    _local(
        _case(tmp_path, _HINT), timeCoupling="timeCouplingScheme  godunov;\n", dimension='dimension  "3D";\n',
        ecgVerification="anisotropic     yes;\n",
    )
    assert _resolve(tmp_path)[1]["by"] == "hint"


def test_a_verifier_a_local_file_selects_decides_the_match(tmp_path):
    _local(_case(tmp_path, _HINT), ecgVerification="type    manufacturedFDAMonodomainVerifier;\n")
    detail = _refused(tmp_path).diagnostics[0].detail
    assert detail["differs"] == ["constant/ecgProperties:ECG.verificationModel.type"]
    assert detail["declares"]["constant/ecgProperties:ECG.verificationModel.type"] == "manufacturedFDAMonodomainVerifier"
