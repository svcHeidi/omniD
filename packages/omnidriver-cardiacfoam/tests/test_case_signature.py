"""``manufacturedMonodomainPseudoECG`` finds its case by the physics its dictionaries select.

The files under ``fixtures/case_signature`` are the electro dictionaries (and their variant links) of cardiacFOAM's
``tutorials/manufacturedSolutions/monodomain/{cube,sphericalShell,coupled1D3DCube}``, verbatim. The trees built from
them here are the matcher's input: which tutorial is where is the test's choice, not a claim about cardiacFOAM.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.tutorial_records import TutorialRecordError

from omnidriver.cardiacfoam.records.manufactured_monodomain_pseudo_ecg import RECORD

_FIXTURES = Path(__file__).parent / "fixtures" / "case_signature"
_HINT = RECORD.native_case_relpath


def _case(root: Path, relpath: str, tutorial: str = "cube", *, regression: bool = True, edits=None) -> Path:
    """The tutorial's constant/ electro files, links kept; ``edits`` maps a file name to a text rewrite of it."""
    case = root / relpath
    case.mkdir(parents=True)
    shutil.copytree(_FIXTURES / tutorial, case / "constant", symlinks=True)
    for name, edit in (edits or {}).items():
        path = case / "constant" / name
        path.write_text(edit(path.read_text()))
    if regression:
        (case / "regression").mkdir()
        (case / "regression" / "regressionTest.sh").write_text("#!/bin/bash\n")
    return case


def _resolve(root: Path):
    return resolve_record_case(RECORD, root, driver_context=load_plugin_context("cardiacfoam"))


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
