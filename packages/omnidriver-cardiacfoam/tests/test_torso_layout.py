"""The torso, its coupling and the ECG domains at electroProperties' root, judged by ``case_diagnostics`` on the
lead-field case's own electroProperties, verbatim from cardiacFOAM."""

from __future__ import annotations

import shutil
from pathlib import Path

from omnidriver.cardiacfoam.validation import case_diagnostics
from omnidriver.openfoam.mutators import remove_foam_entry, update_foam_entry

_NATIVE = (
    Path(__file__).parent / "fixtures" / "tutorials" / "manufacturedSolutions" / "leadFieldECG" / "constant"
    / "electroProperties"
)


def _case(tmp_path: Path) -> Path:
    (tmp_path / "constant").mkdir()
    shutil.copy(_NATIVE, tmp_path / "constant" / "electroProperties")
    return tmp_path / "constant" / "electroProperties"


def _errors(tmp_path: Path) -> dict[str, str]:
    return {item.field: item.message for item in case_diagnostics(tmp_path) if item.level == "error"}


def test_the_native_lead_field_case_breaks_no_rule(tmp_path):
    _case(tmp_path)
    assert _errors(tmp_path) == {}


def test_a_torso_without_its_coupling_is_refused(tmp_path):
    remove_foam_entry(_case(tmp_path), "torsoCoupling")
    assert "torsoCoupling" in _errors(tmp_path)


def test_a_bidomain_heart_refuses_the_ecg_domains_own_conductivities(tmp_path):
    update_foam_entry(_case(tmp_path), "myocardiumSolver", "bidomainSolver")
    errors = _errors(tmp_path)
    assert {"ecgDomains.ECG.conductivitySource", "ecgDomains.ECG.conductivityIntracellular"} <= set(errors)
