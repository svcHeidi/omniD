"""The idealized-heart records find their cases by the physics their dictionaries select.

The dictionaries under ``fixtures/case_signature`` are cond2cardiacFOAM's, verbatim:
``coordinatesConventionDict`` is the one ``system/`` file the variants of ``tutorials/idealizedHeart`` share, and
``generatePurkinjeTreeDict`` is the one of ``humanEndocardial`` and of ``pigMorphometricTransmural``, and
``setPurkinjeSlabDict`` is ``humanSlab``'s. The trees built
from them here are the matcher's input: which tutorial is where is the test's choice, not a claim about the solver.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.tutorial_records import TutorialRecordError

from omnidriver.cond2cardiac.records import TUTORIAL_RECORDS

_FIXTURES = Path(__file__).parent / "fixtures" / "case_signature"
_SLAB, _ENDOCARDIAL, _PIG = (
    TUTORIAL_RECORDS[name] for name in ("idealizedHeart", "idealizedHeartEndocardial", "idealizedHeartPigTransmural")
)
_TREE_OF = {_ENDOCARDIAL.name: "humanEndocardial", _PIG.name: "pigMorphometricTransmural"}
_SLAB_DICT = "system/setPurkinjeSlabDict"


def _case(
    root: Path, relpath: str, tree: str | None = None, *, regression: bool = True, slab: bool = False,
) -> Path:
    case = root / relpath
    (case / "system").mkdir(parents=True)
    (case / "system" / "coordinatesConventionDict").write_text((_FIXTURES / "coordinatesConventionDict").read_text())
    if tree is not None:
        (case / "system" / "generatePurkinjeTreeDict").write_text(
            (_FIXTURES / tree / "generatePurkinjeTreeDict").read_text()
        )
    if slab:
        (case / _SLAB_DICT).write_text((_FIXTURES / "setPurkinjeSlabDict").read_text())
    if regression:
        (case / "regression").mkdir()
        (case / "regression" / "regressionTest.sh").write_text("#!/bin/bash\n")
    return case


def _variants(root: Path, *, skip: str | None = None) -> None:
    for record in (_SLAB, _ENDOCARDIAL, _PIG):
        if record.name != skip:
            _case(root, record.native_case_relpath, _TREE_OF.get(record.name), slab=record is _SLAB)


def _resolve(record, root: Path):
    return resolve_record_case(record, root, driver_context=load_plugin_context("cond2cardiac"))


def _refused(record, root: Path) -> TutorialRecordError:
    with pytest.raises(TutorialRecordError) as caught:
        _resolve(record, root)
    return caught.value


@pytest.mark.parametrize("record", (_SLAB, _ENDOCARDIAL, _PIG), ids=lambda record: record.name)
def test_each_variant_matches_at_its_hint_among_its_siblings(tmp_path, record):
    _variants(tmp_path)
    found, resolution = _resolve(record, tmp_path)
    assert found.native_case_relpath == record.native_case_relpath and resolution["by"] == "hint"


@pytest.mark.parametrize("record", (_ENDOCARDIAL, _PIG), ids=lambda record: record.name)
def test_a_moved_tree_variant_is_found_among_its_siblings(tmp_path, record):
    _variants(tmp_path, skip=record.name)
    _case(tmp_path, "elsewhere/moved", _TREE_OF[record.name])
    found, resolution = _resolve(record, tmp_path)
    assert found.native_case_relpath == "elsewhere/moved"
    assert resolution["by"] == "signature" and resolution["hint"] == record.native_case_relpath


def test_a_moved_slab_variant_is_found_among_its_siblings_by_its_slab_dictionary(tmp_path):
    _variants(tmp_path, skip=_SLAB.name)
    _case(tmp_path, "elsewhere/moved", slab=True)
    found, resolution = _resolve(_SLAB, tmp_path)
    assert found.native_case_relpath == "elsewhere/moved"
    assert resolution["by"] == "signature" and resolution["signature"]["documents"] == [_SLAB_DICT]


def test_a_tree_variant_at_the_slab_hint_is_refused_naming_the_missing_slab_dictionary(tmp_path):
    _case(tmp_path, _SLAB.native_case_relpath, _TREE_OF[_ENDOCARDIAL.name])
    _case(tmp_path, "elsewhere/moved", slab=True)
    detail = _refused(_SLAB, tmp_path).diagnostics[0].detail
    assert detail["differs"] == [_SLAB_DICT] and detail["matching_elsewhere"] == ["elsewhere/moved"]


def test_a_tree_variant_at_the_hint_of_another_is_refused_naming_the_selections_that_differ(tmp_path):
    _case(tmp_path, _ENDOCARDIAL.native_case_relpath, _TREE_OF[_PIG.name])
    refused = _refused(_ENDOCARDIAL, tmp_path)
    assert refused.code == "record_case_differs"
    differs = set(refused.diagnostics[0].detail["differs"])
    assert "system/generatePurkinjeTreeDict:lv.terminalModel" in differs
    assert "system/generatePurkinjeTreeDict:lv.terminalSelectionModel" in differs


def test_a_variant_without_its_regression_script_is_refused(tmp_path):
    _case(tmp_path, _SLAB.native_case_relpath, regression=False, slab=True)
    assert _refused(_SLAB, tmp_path).diagnostics[0].detail["differs"] == ["regression"]
