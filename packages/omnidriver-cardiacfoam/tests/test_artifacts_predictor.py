"""What the cardiacFOAM stack predicts for a case no record plans: one the case rules refuse, the catalogue cannot
read or that is not yet complete, two ECG domains, and an electromechanical run (no fixture holds one). Each case is a
fixture copied with one edit; the pipeline over every record is ``test_record_artifacts``."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.artifacts_predictor import predict_cardiac_artifacts

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
SINGLE_CELL = TUTORIALS / "electrophysiologyProtocols" / "singleCell"
ROTOR = TUTORIALS / "electrophysiologyProtocols" / "rotorInstability"


def _copy(case: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(case, tmp_path / case.name, symlinks=True))


def _edit(path: Path, pattern: str, replacement: str) -> None:
    text = path.read_text()
    edited = re.sub(pattern, replacement, text, count=1)
    assert edited != text, f"{pattern!r} not in {path}"
    path.write_text(edited)


def _trace_variables(case: Path) -> tuple[str, ...]:
    (trace,) = [a for a in predict_cardiac_artifacts(case, None) if a.artifact_id == "single_cell_trace"]
    return trace.variables


def test_a_name_the_ionic_model_cannot_export_is_not_predicted(tmp_path):
    """The solver filters the export list (ionicModelIO::exportedFieldNamesRef); the case rules refuse such a case
    before a plan, so only the predictor sees it."""
    case = _copy(SINGLE_CELL, tmp_path)
    _edit(case / "constant" / "ionicProperties", r"export \(Vm cai\);", "export (Vm cai notAState);")
    assert _trace_variables(case) == ("Vm", "cai", "AV_Ta")


def test_an_ionic_model_the_catalogue_lacks_predicts_the_trace_with_no_ionic_variable(tmp_path):
    """A model the supplied C++ registers and the catalogue lacks passes a plan; its exports cannot be vouched for."""
    case = _copy(SINGLE_CELL, tmp_path)
    _edit(case / "constant" / "ionicProperties", r"ionicModel\s+TWorld;", "ionicModel NotARealModel;")
    assert _trace_variables(case) == ("AV_Ta",)


@pytest.mark.parametrize("edit", [
    pytest.param(lambda case: (case / "constant" / "electroProperties").unlink(), id="no-root-yet"),
    pytest.param(
        lambda case: _edit(case / "constant" / "myocardiumProperties", r"myocardiumModel\s+monodomain;",
                           "myocardiumModel totallyMadeUp;"),
        id="an-unknown-myocardium-model",
    ),
])
def test_a_case_the_predictor_cannot_read_predicts_nothing_and_never_raises(edit, tmp_path):
    case = _copy(ROTOR, tmp_path)
    edit(case)
    assert predict_cardiac_artifacts(case, None) == ()


def test_each_ecg_domain_predicts_its_solvers_file(tmp_path):
    case = _copy(TUTORIALS / "manufacturedSolutions" / "leadFieldECG", tmp_path)
    ecg = case / "constant" / "ecgProperties"
    ecg.write_text(ecg.read_text() + "\nsecond\n{\n    ecgSolver pseudoECG;\n}\n")
    predicted = {a.path_pattern for a in predict_cardiac_artifacts(case, None)}
    assert {"postProcessing/torsoECG.dat", "postProcessing/pseudoECG.dat"} <= predicted


def _electromechanical(tmp_path: Path, *, exports: bool) -> Path:
    """The bidomain benchmark's electro files in an ``electro`` region, the single cell's active-tension model."""
    case = tmp_path / "case"
    shutil.copytree(TUTORIALS / "benchmarks" / "NiedererEtAl2011verification" / "bidomain" / "constant",
                    case / "constant" / "electro", symlinks=True)
    shutil.copy(SINGLE_CELL / "constant" / "activeTensionProperties", case / "constant")
    if not exports:
        _edit(case / "constant" / "activeTensionProperties", r"outputVariables\s*\{[^}]*\}", "")
    (case / "constant" / "physicsProperties").write_text("type electroMechanicalModel;\n")
    (case / "constant" / "electroMechanicalProperties").write_text(
        "electroMechanicalModel sequentialElectroMechanical;\nelectroRegion electro;\nsolidRegion solid;\n"
    )
    return case


def test_an_electromechanical_run_predicts_each_active_tension_export_as_a_field(tmp_path):
    (tension,) = [
        a for a in predict_cardiac_artifacts(_electromechanical(tmp_path, exports=True), None)
        if a.path_pattern == "{instance}/AV_Ta"
    ]
    assert (tension.format, tension.instance_indexed) == ("openfoam_time_dirs", True)


def test_an_active_tension_model_with_no_export_list_predicts_no_active_tension_field(tmp_path):
    predicted = {a.path_pattern for a in predict_cardiac_artifacts(_electromechanical(tmp_path, exports=False), None)}
    assert "{instance}/Vm" in predicted
    assert "{instance}/AV_Ta" not in predicted
