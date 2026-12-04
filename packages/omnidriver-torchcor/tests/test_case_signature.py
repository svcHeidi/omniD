"""``nversion`` finds its case by the ionic model its ``case.json`` selects.

``fixtures/case.json`` is a solver case's ``case.json``, verbatim. The trees built from it here are the matcher's
input: which case is where is the test's choice, not a claim about the solver repository.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from torchcor_testing import FIXTURES, context_of

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.tutorial_records import TutorialRecordError
from omnidriver.torchcor.records.nversion import RECORD

_HINT = RECORD.native_case_relpath
_CASE = json.loads((FIXTURES / "case.json").read_text())


def _case(root: Path, relpath: str, **changed) -> Path:
    case = root / relpath
    case.mkdir(parents=True)
    (case / "case.json").write_text(json.dumps({**_CASE, **changed}, indent=2) + "\n")
    return case


def _resolve(root: Path):
    return resolve_record_case(RECORD, root, driver_context=context_of())


def _refused(root: Path) -> TutorialRecordError:
    with pytest.raises(TutorialRecordError) as caught:
        _resolve(root)
    return caught.value


def test_the_hinted_case_matches(tmp_path):
    _case(tmp_path, _HINT)
    record, resolution = _resolve(tmp_path)
    assert record.native_case_relpath == _HINT and resolution["by"] == "hint"


def test_a_moved_case_is_found_among_cases_of_another_model(tmp_path):
    _case(tmp_path, "slab/nversion")
    _case(tmp_path, "slab/other", ionic_model="BuenoOrovio")
    record, resolution = _resolve(tmp_path)
    assert record.native_case_relpath == "slab/nversion"
    assert resolution["by"] == "signature" and resolution["hint"] == _HINT


def test_a_changed_resolution_or_time_step_is_still_the_case(tmp_path):
    _case(tmp_path, _HINT, dx_mm=0.25, dt_ms=0.01)
    assert _resolve(tmp_path)[1]["by"] == "hint"


def test_another_ionic_model_at_the_hint_is_refused(tmp_path):
    _case(tmp_path, _HINT, ionic_model="BuenoOrovio")
    refused = _refused(tmp_path)
    assert refused.code == "record_case_differs"
    detail = refused.diagnostics[0].detail
    assert detail["differs"] == ["case.json:ionic_model"]
    assert detail["declares"]["case.json:ionic_model"] == "BuenoOrovio"


def test_a_root_without_the_case_says_what_the_others_declare(tmp_path):
    _case(tmp_path, "elsewhere", ionic_model="BuenoOrovio")
    refused = _refused(tmp_path)
    assert refused.code == "record_case_not_found"
    (candidate,) = refused.diagnostics[0].detail["candidates"]
    assert candidate["path"] == "elsewhere" and candidate["declares"] == {"case.json:ionic_model": "BuenoOrovio"}


def test_two_matching_cases_away_from_the_hint_are_ambiguous(tmp_path):
    _case(tmp_path, "a/nversion")
    _case(tmp_path, "b/nversion")
    refused = _refused(tmp_path)
    assert refused.code == "record_case_ambiguous"
    assert [item["path"] for item in refused.diagnostics[0].detail["candidates"]] == ["a/nversion", "b/nversion"]
