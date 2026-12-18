"""Every record, on its native case kept as a fixture (``fixtures/tutorials``, copied from cardiacFOAM): the case as
authored breaks no rule and draws no warning, and each route of the record plans ``--strict`` clean with no study.
Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.cardiacfoam.validation import case_diagnostics
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import RecordInputError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
RECORDS = sorted(TUTORIAL_RECORDS)
#: A record's case reads a mesh the tutorial generates, so it is supplied (``--input``) and no fixture holds it.
TAKES_INPUTS = sorted(name for name in RECORDS if TUTORIAL_RECORDS[name].inputs)
ROUTES = [
    pytest.param(name, route, id=f"{name}-{route}" if route else name)
    for name in RECORDS if name not in TAKES_INPUTS
    for route in (sorted(TUTORIAL_RECORDS[name].workflow_variants) or [None])
]


def _plan(record: str, tmp_path, study: dict | None = None):
    return strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **(study or {})},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )


#: The Allrun of this case writes keys its dictionaries include from ``local/``, which the record derives; as
#: authored the case lacks them, so only its plan is judged.
COMPLETED_BY_ITS_ALLRUN = {"manufacturedEikonal1D3DSphere"}


@pytest.mark.parametrize("record", [name for name in RECORDS if name not in COMPLETED_BY_ITS_ALLRUN])
def test_the_native_case_breaks_no_rule_and_draws_no_warning(record):
    found = case_diagnostics(TUTORIALS / TUTORIAL_RECORDS[record].native_case_relpath)
    assert [(d.level, d.code, d.source, d.field, d.message) for d in found if d.level != "info"] == []


def _findings(report, level: str) -> list[tuple[str, str, str]]:
    """The plan's diagnostics at ``level``. A fixture is a case folder with no repository around it, so the
    utilities its repository builds are unknown commands here (``test_command_authorization`` supplies one)."""
    groups = (
        report.workflow_diagnostics, report.command_diagnostics, report.plugin_diagnostics,
        report.configuration_diagnostics,
    )
    return [
        (d.code, d.field, d.message) for group in groups for d in group
        if d.level == level and d.code != "unknown_workflow_command"
    ]


@pytest.mark.parametrize(("record", "route"), ROUTES)
def test_each_route_of_a_record_plans_clean_with_no_study(record, route, tmp_path):
    selector = TUTORIAL_RECORDS[record].variant_selector
    report = _plan(record, tmp_path, {selector: route} if route else None)
    assert _findings(report, "error") == []
    assert _findings(report, "warning") == []


@pytest.mark.parametrize("record", TAKES_INPUTS)
def test_a_record_that_takes_a_mesh_is_refused_by_name_without_it(record, tmp_path):
    with pytest.raises(RecordInputError, match=TUTORIAL_RECORDS[record].inputs[0].name):
        _plan(record, tmp_path)
