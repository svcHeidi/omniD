"""The ECG runs in 3D only: below 3D the Allrun links the root without it, so neither a record's step nor the plan's
predicted artifacts may expect an ECG file from that run. Planned on the fixture of cardiacFOAM's monodomain
manufactured-solution cube."""

from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"


def _is_ecg(path: str) -> bool:
    return "ECG" in path or path.endswith("pseudoECG.dat")


@pytest.mark.parametrize("record_name", ["manufacturedMonodomainPseudoECG", "manufacturedEikonalECG"])
def test_no_step_declares_an_ecg_file(record_name):
    record = TUTORIAL_RECORDS[record_name]
    assert not [path for step in record.workflow_steps for path in step.produces if _is_ecg(path)]


@pytest.mark.parametrize(("study", "predicted"), [
    ({}, ["postProcessing/pseudoECG.dat"]),
    # The anisotropic field is 3D only too, so a 2D run takes the FDA one.
    ({"dimension": "2D", "field": "fda"}, []),
])
def test_the_ecg_file_is_predicted_only_for_a_run_that_has_the_ecg(study, predicted, tmp_path):
    report = strict_plan(
        "manufacturedMonodomainPseudoECG", overrides={"cases_root": str(TUTORIALS), **study},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    assert [a.path_pattern for a in report.expected_artifacts if _is_ecg(a.path_pattern)] == predicted
