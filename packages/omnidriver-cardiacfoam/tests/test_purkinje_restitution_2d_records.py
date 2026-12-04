"""The records over ``purkinjeRestitution2D``, one per variant, against the case folder committed as a fixture
(its ``constant/`` and ``system/``): each plans clean and stages its variant's dictionaries under the names the
solver reads. Nothing runs a solver."""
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


def _plan(record: str, tmp_path, study: dict | None = None):
    return strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **(study or {})},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )


@pytest.mark.parametrize("variant, record", sorted(PURKINJE_RECORDS.items()))
def test_a_purkinje_record_stages_its_variants_dictionaries_under_the_names_the_solver_reads(variant, record, tmp_path):
    case_root = Path(_plan(record, tmp_path).launch["case_root"])
    for document in ("constant/electroProperties", "system/controlDict"):
        assert (case_root / document).read_text() == (PURKINJE_2D / f"{document}.{variant}").read_text()


def test_the_monodomain_variant_alone_can_advance_the_network_without_the_tissue():
    record = TUTORIAL_RECORDS[PURKINJE_RECORDS["monodomain"]]
    assert record.workflow_variants == {
        "coupled": ("mesh", "solve", "redistributeRestartState"), "graphOnly": ("mesh", "solveGraphOnly"),
    }
    assert record.default_variant == "coupled"
    [graph_only] = [step for step in record.workflow_steps if step.step_id == "solveGraphOnly"]
    assert graph_only.command == ("runPurkinjeGraph", "-conductionDomain", "purkinjeNetwork")
    for other in ("antegrade", "retrograde"):
        assert not TUTORIAL_RECORDS[PURKINJE_RECORDS[other]].workflow_variants


def test_the_graph_only_command_names_the_conduction_domain_the_monodomain_dictionary_declares():
    declared = re.findall(
        r"conductionNetworkDomains\s*\{\s*(\w+)", (PURKINJE_2D / "constant" / "electroProperties.monodomain").read_text(),
    )
    assert declared == ["purkinjeNetwork"]


@pytest.mark.parametrize("record", sorted(PURKINJE_RECORDS.values()))
def test_a_purkinje_record_plans_clean(record, tmp_path):
    report = _plan(record, tmp_path)
    assert report.status == "ok", [d.message for d in report.plugin_diagnostics if d.level == "error"]
