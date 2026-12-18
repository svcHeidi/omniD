"""The records over ``purkinjeRestitution2D``, one per sibling case folder committed as a fixture: each plans
clean and stages its own folder's dictionaries. Nothing runs a solver."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
PURKINJE_2D = TUTORIALS / "electrophysiologyProtocols" / "purkinjeRestitution2D"

PURKINJE_RECORDS = {
    "antegrade": "purkinjeRestitution2DAntegrade",
    "retrograde": "purkinjeRestitution2DRetrograde",
    "monodomain": "purkinjeRestitution2DMonodomain",
}

_STAGED_DOCUMENTS = (
    "constant/electroProperties", "constant/myocardiumProperties", "constant/ionicProperties",
    "constant/conductionSystemProperties", "system/controlDict",
)


def _plan(record: str, tmp_path, study: dict | None = None):
    return strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **(study or {})},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )


@pytest.mark.parametrize("variant, record", sorted(PURKINJE_RECORDS.items()))
def test_a_purkinje_record_stages_its_own_case_folders_dictionaries(variant, record, tmp_path):
    case_root = Path(_plan(record, tmp_path).launch["case_root"])
    for document in _STAGED_DOCUMENTS:
        assert (case_root / document).read_text() == (PURKINJE_2D / variant / document).read_text()


def test_the_monodomain_variant_alone_can_advance_the_network_without_the_tissue():
    record = TUTORIAL_RECORDS[PURKINJE_RECORDS["monodomain"]]
    assert record.workflow_variants == {
        "coupled": ("mesh", "solve", "redistributeRestartState"), "graphOnly": ("mesh", "solveGraphOnly"),
    }
    assert record.default_variant == "coupled"
    [graph_only] = [step for step in record.workflow_steps if step.step_id == "solveGraphOnly"]
    assert graph_only.command == ("runPurkinjeGraph", "-network", "purkinjeNetwork")
    for other in ("antegrade", "retrograde"):
        assert not TUTORIAL_RECORDS[PURKINJE_RECORDS[other]].workflow_variants


@pytest.mark.parametrize("record", sorted(PURKINJE_RECORDS.values()))
def test_a_purkinje_record_plans_clean(record, tmp_path):
    report = _plan(record, tmp_path)
    assert report.status == "ok", [d.message for d in report.plugin_diagnostics if d.level == "error"]
