"""A study key (``document:dotted.key``) in each of the files cardiacFOAM's electro model reads, through
``plan --strict`` on a record's fixture case: it is written to its file in the staged case, and a key in the wrong
file, a misspelled key and a key the case's model does not read are refused before anything runs. Nothing runs a
solver."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records.manufactured_solution_axes import case_value
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError
from cardiacfoam_tutorials import TUTORIALS

ELECTRO, MYOCARDIUM, IONIC, CONDUCTION, TORSO, ECG, ACTIVE_TENSION = (
    f"constant/{name}Properties"
    for name in ("electro", "myocardium", "ionic", "conductionSystem", "torso", "ecg", "activeTension")
)


def _plan(record: str, study: dict, tmp_path):
    report = strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **study},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    return report, tmp_path / "scratch" / "records" / record


def _refused(record: str, study: dict, tmp_path) -> TutorialRecordError:
    with pytest.raises(TutorialRecordError) as caught:
        _plan(record, study, tmp_path)
    return caught.value


def _warnings(report) -> list[tuple[str, str]]:
    return [(d.code, d.field) for d in report.plugin_diagnostics if d.level == "warning"]


@pytest.mark.parametrize(("record", "document", "key", "value"), [
    ("singleCell", ELECTRO, "writeFrequency", 0.002),
    ("singleCell", ACTIVE_TENSION, "ODESolver.maxSteps", 5000),
    ("singleCell", IONIC, "tissue", "mCells"),
    ("niederer2011", MYOCARDIUM, "sealedHeartBoundary", True),
    ("niederer2011", IONIC, "tissue", "endocardialCells"),
    ("purkinjeRestitution2DAntegrade", CONDUCTION, "purkinjeNetwork.coupling.rPvj", 6000),
    ("manufacturedBathBidomainShell", TORSO, "interfaceConductivityInterpolation", "distanceWeightedHarmonic"),
    ("manufacturedMonodomainPseudoECG", ECG, "ECG.verificationModel.referenceQuadratureOrder", 48),
], ids=lambda value: Path(value).name if isinstance(value, str) and value.startswith("constant/") else None)
def test_a_key_of_each_file_is_written_to_that_file_of_the_staged_case(record, document, key, value, tmp_path):
    report, case = _plan(record, {f"{document}:{key}": value}, tmp_path)

    assert _warnings(report) == []
    assert case_value(case, document, tuple(key.split("."))) == value


def test_a_key_of_a_linked_file_leaves_the_native_variant_as_it_was(tmp_path):
    _report, case = _plan("manufacturedBathBidomainShell", {f"{TORSO}:phiEReferenceValue": 0.25}, tmp_path)

    assert os.readlink(case / TORSO) == "torsoProperties.insulated"
    native = TUTORIALS / "manufacturedSolutions/bathBidomain/sphericalShell" / TORSO
    assert case_value(native.parent.parent, TORSO, ("phiEReferenceValue",)) == 0


@pytest.mark.parametrize(("document", "key", "value", "belongs_in"), [
    (ELECTRO, "conductivity", [1, 0, 0, 1, 0, 1], "myocardiumProperties"),
    (MYOCARDIUM, "torsoCoupling", "bath", "electroProperties"),
    (IONIC, "timeCouplingScheme", "godunov", "myocardiumProperties"),
    (MYOCARDIUM, "purkinjeNetwork.coupling.rPvj", 5000, "conductionSystemProperties"),
], ids=lambda value: Path(value).name if isinstance(value, str) and value.startswith("constant/") else None)
def test_a_key_in_the_wrong_file_is_refused_naming_the_file_it_belongs_in(document, key, value, belongs_in, tmp_path):
    refused = _refused("niederer2011", {f"{document}:{key}": value}, tmp_path)

    assert refused.code == "unknown_key"
    assert belongs_in in str(refused)


def test_a_misspelled_key_is_refused(tmp_path):
    refused = _refused("niederer2011", {f"{MYOCARDIUM}:conductivty": [1, 0, 0, 1, 0, 1]}, tmp_path)

    assert refused.code == "unknown_key"
    assert "constant/myocardiumProperties:conductivty" in str(refused)


@pytest.mark.parametrize(("record", "document", "key", "value"), [
    # A monodomain myocardium solves no eikonal equation.
    ("niederer2011", MYOCARDIUM, "eikonalNonlinearSolver", "newton"),
    # An eikonal myocardium advances no reaction-diffusion equation in time.
    ("niederer2011Eikonal", MYOCARDIUM, "solutionAlgorithm", "implicit"),
    # A tissue run has no single cell to stimulate.
    ("niederer2011", IONIC, "singleCellStimulus.stim_amplitude", 60),
])
def test_a_key_the_cases_model_does_not_read_is_refused(record, document, key, value, tmp_path):
    refused = _refused(record, {f"{document}:{key}": value}, tmp_path)

    assert refused.code == "key_ruled_out"
    assert f"{document}:{key}" in str(refused)


@pytest.mark.parametrize(("record", "owner"), [("niederer2011", MYOCARDIUM), ("singleCell", ELECTRO)])
def test_a_cell_model_key_in_the_owner_file_too_is_accepted_and_said_to_lose_to_ionic_properties(record, owner, tmp_path):
    report, case = _plan(record, {f"{owner}:tissue": "mCells"}, tmp_path)

    assert _warnings(report) == [("cell_model_key_in_both", "tissue")]
    assert case_value(case, owner, ("tissue",)) == "mCells"


def test_a_key_of_a_file_the_case_does_not_read_is_refused(tmp_path):
    refused = _refused("niederer2011", {f"{ECG}:ECG.ecgSolver": "pseudoECG"}, tmp_path)

    assert "constant/ecgProperties" in str(refused)
