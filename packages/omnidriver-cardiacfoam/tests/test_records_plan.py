"""Every record, on its native case in the supplied cardiacFOAM checkout: the case as
authored breaks no rule and draws no warning, and each route of the record plans ``--strict`` clean with no study. Every
other case of the checkout with an Allrun of its own plans clean as a ``--case`` folder, keys set, so a tutorial
cardiacFOAM adds is checked with no change here, as is a variant its configuration checks add. Nothing runs a solver."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.cardiacfoam.validation import case_diagnostics
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime.record_surface import record_key_partition
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import RecordInputError, case_folder_record
from cardiacfoam_tutorials import TUTORIALS

RECORDS = sorted(TUTORIAL_RECORDS)
#: A record whose input the checkout lacks reads a mesh its tutorial generates, so it is supplied (``--input``).
TAKES_INPUTS = sorted(
    name for name in RECORDS if (inputs := TUTORIAL_RECORDS[name].inputs)
    and any(not (TUTORIALS / inputs[0].native_relpath / source).exists() for source, _ in inputs[0].files)
)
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


CHECKS = TUTORIALS / "configurationChecks"
#: The (base, variant) cases cardiacFOAM's own configuration checks run unedited to completion.
PASSING_VARIANTS = sorted({
    (base, variant)
    for _, base, variant, expected, *edits in (
        line.split() for line in (CHECKS / "checks").read_text().splitlines() if line.strip() and not line.startswith("#")
    )
    if expected == "pass" and all(edit.startswith(("np=", "post=", "skip=", "needs=")) for edit in edits)
})


@pytest.mark.parametrize(("base", "variant"), PASSING_VARIANTS)
def test_a_case_cardiacfoam_checks_as_passing_breaks_no_rule(base, variant, tmp_path):
    shutil.copytree(CHECKS / "base" / base, tmp_path, dirs_exist_ok=True)
    shutil.copytree(CHECKS / "variants" / variant, tmp_path, dirs_exist_ok=True)
    assert [(d.level, d.code, d.source, d.field, d.message) for d in case_diagnostics(tmp_path) if d.level != "info"] == []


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


#: The case folders of the checkout that run an Allrun of their own and that no record serves.
UNRECORDED = sorted(
    str(folder.relative_to(TUTORIALS)) for folder in (path.parent.parent for path in TUTORIALS.glob("**/system/controlDict"))
    if (folder / "Allrun").is_file()
    and str(folder.relative_to(TUTORIALS)) not in {TUTORIAL_RECORDS[name].native_case_relpath for name in RECORDS}
)


@pytest.mark.parametrize("case", UNRECORDED)
def test_every_other_tutorial_plans_clean_as_a_case_folder(case, tmp_path):
    context = load_plugin_context("cardiacfoam")
    record, cases_root = case_folder_record(TUTORIALS / case, driver_context=context)
    # One word the case sets in each constant/ document, set again: the route a sweep's key takes.
    held = {
        item["document"]: (f"{item['document']}:{item['key']}", item["value"])
        for item in record_key_partition(TUTORIALS / case, driver_context=context).active
        if item["document"].startswith("constant/") and item.get("value") and item["value_kind"] in ("enum", "word")
        and "<" not in item["key"]
    }
    report = strict_plan(
        record, overrides={"cases_root": str(cases_root), **dict(held.values())},
        scratch_root=tmp_path / "scratch", driver_context=context,
    )
    assert _findings(report, "error") == []
    assert _findings(report, "warning") == []
