"""``niedererNVersion`` finds its case by the models its ``nversion.par`` selects.

The ``nversion.par`` and ``singlecell.sv`` under ``fixtures/tutorials`` are openCARP's own, verbatim. The trees
built from them here are the matcher's input: which tutorial is where is the test's choice, not a claim about
openCARP.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError
from omnidriver.opencarp.records.niederer_n_version import RECORD

_TUTORIALS = Path(__file__).parent / "fixtures" / "tutorials"
_HINT = RECORD.native_case_relpath


def _case(root: Path, relpath: str, *, edit=None) -> Path:
    case = root / relpath
    shutil.copytree(_TUTORIALS / _HINT, case)
    par = case / "nversion.par"
    if edit is not None:
        par.write_text(edit(par.read_text()))
    return case


def _resolve(root: Path):
    return resolve_record_case(RECORD, root, driver_context=load_plugin_context("opencarp"))


def _refused(root: Path) -> TutorialRecordError:
    with pytest.raises(TutorialRecordError) as caught:
        _resolve(root)
    return caught.value


def test_the_hinted_case_matches(tmp_path):
    _case(tmp_path, _HINT)
    record, resolution = _resolve(tmp_path)
    assert record.native_case_relpath == _HINT and resolution["by"] == "hint"


def test_a_moved_case_is_found_among_siblings_that_select_other_physics(tmp_path):
    _case(tmp_path, "tissue/resolution/nversion")
    _case(tmp_path, "tissue/bidomain", edit=lambda text: text.replace("bidomain    = 0", "bidomain    = 1"))
    record, resolution = _resolve(tmp_path)
    assert record.native_case_relpath == "tissue/resolution/nversion"
    assert resolution["by"] == "signature" and resolution["hint"] == _HINT


def test_a_changed_resolution_or_time_step_is_still_the_case(tmp_path):
    _case(tmp_path, _HINT, edit=lambda text: text + "tend = 12.0\ndt = 10.0\n")
    assert _resolve(tmp_path)[1]["by"] == "hint"


def test_a_bidomain_case_at_the_hint_is_refused(tmp_path):
    _case(tmp_path, _HINT, edit=lambda text: text.replace("bidomain    = 0", "bidomain    = 1"))
    refused = _refused(tmp_path)
    assert refused.code == "record_case_differs"
    detail = refused.diagnostics[0].detail
    assert detail["differs"] == ["nversion.par:bidomain"]
    assert detail["declares"]["nversion.par:bidomain"] == "1"


def test_another_ionic_model_at_the_hint_is_refused(tmp_path):
    _case(tmp_path, _HINT, edit=lambda text: text.replace("tenTusscherPanfilov", "LuoRudy91"))
    detail = _refused(tmp_path).diagnostics[0].detail
    assert detail["differs"] == ["nversion.par:imp_region[0].im"]
    assert detail["declares"]["nversion.par:imp_region[0].im"] == "LuoRudy91"


def test_a_root_without_the_case_says_what_the_others_declare(tmp_path):
    _case(tmp_path, "somewhere/else", edit=lambda text: text.replace("tenTusscherPanfilov", "LuoRudy91"))
    refused = _refused(tmp_path)
    assert refused.code == "record_case_not_found"
    (candidate,) = refused.diagnostics[0].detail["candidates"]
    assert candidate["path"] == "somewhere/else" and candidate["differs"] == ["nversion.par:imp_region[0].im"]


def test_two_matching_cases_away_from_the_hint_are_ambiguous(tmp_path):
    _case(tmp_path, "a/nversion")
    _case(tmp_path, "b/nversion")
    refused = _refused(tmp_path)
    assert refused.code == "record_case_ambiguous"
    assert [item["path"] for item in refused.diagnostics[0].detail["candidates"]] == ["a/nversion", "b/nversion"]


def test_a_plan_stages_the_case_it_found_and_names_the_move(tmp_path):
    _case(tmp_path / "tutorials", "tissue/resolution/nversion")
    report = strict_plan(
        "niedererNVersion", overrides={"cases_root": str(tmp_path / "tutorials")},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("opencarp"),
    )
    assert report.resolved_entry["entry_path"] == "tissue/resolution/nversion"
    assert report.resolved_entry["case_resolution"]["by"] == "signature"
    assert (Path(report.launch["case_root"]) / "nversion.par").is_file()
    assert "record_case_found_by_signature" in {d["code"] for d in report.run_document.validation["diagnostics"]}
