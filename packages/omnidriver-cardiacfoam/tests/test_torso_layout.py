"""The torso, its coupling and the ECG domains, judged by ``case_diagnostics`` on the lead-field case's own
per-topic files, verbatim from cardiacFOAM."""

from __future__ import annotations

import shutil
from pathlib import Path

from omnidriver.cardiacfoam.validation import case_diagnostics
from omnidriver.openfoam.mutators import remove_foam_entry, update_foam_entry

_NATIVE = Path(__file__).parent / "fixtures" / "tutorials" / "manufacturedSolutions" / "leadFieldECG" / "constant"
_READ = ("electroProperties", "myocardiumProperties", "ionicProperties", "torsoProperties", "ecgProperties")


def _case(tmp_path: Path) -> Path:
    (tmp_path / "constant").mkdir()
    for name in _READ:
        shutil.copy(_NATIVE / name, tmp_path / "constant" / name)
    return tmp_path / "constant"


def _errors(tmp_path: Path) -> dict[str, str]:
    return {item.field: item.message for item in case_diagnostics(tmp_path) if item.level == "error"}


def test_the_native_lead_field_case_breaks_no_rule(tmp_path):
    _case(tmp_path)
    assert _errors(tmp_path) == {}


def test_a_torso_without_its_coupling_is_refused(tmp_path):
    remove_foam_entry(_case(tmp_path) / "electroProperties", "torsoCoupling")
    assert "torsoCoupling" in _errors(tmp_path)


def test_a_bidomain_heart_under_lead_fields_requires_its_own_conductivities(tmp_path):
    constant = _case(tmp_path)
    update_foam_entry(constant / "myocardiumProperties", "myocardiumModel", "bidomain")
    for key in ("conductivityIntracellular", "conductivityExtracellular"):
        remove_foam_entry(constant / "myocardiumProperties", key)
    errors = _errors(tmp_path)
    assert {"conductivityIntracellular", "conductivityExtracellular"} <= set(errors)
