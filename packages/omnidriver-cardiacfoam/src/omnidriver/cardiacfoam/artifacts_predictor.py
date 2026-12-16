from __future__ import annotations
from pathlib import Path
from typing import Callable, Iterable

from omnidriver.core.runtime.models import DataArtifact, TutorialSpec
from omnidriver.cardiacfoam.command_authorization import CARDIAC_SOLVER_COMMANDS
from omnidriver.cardiacfoam.ionic_model_catalog import IONIC_MODEL_CATALOG
from omnidriver.cardiacfoam.detection import (
    active_tension_export_list,
    active_tension_model_name,
    ionic_export_list,
    ionic_model_names,
    model_of,
    verification_model_type,
)
from omnidriver.cardiacfoam.electro_files import CONDUCTION_SYSTEM, ECG, ElectroCase, read_electro_case

SolverHandler = Callable[[ElectroCase, TutorialSpec, "str | None"], tuple[DataArtifact, ...]]

# The solver writes an ionic or active-tension variable only when the case's
# ``outputVariables`` lists it; with no list it exports none.
def _exported_ionic_variables(case: ElectroCase, ionic_model: str | None) -> tuple[str, ...]:
    declared = ionic_export_list(case)
    entry = IONIC_MODEL_CATALOG.get(ionic_model) if ionic_model is not None else None
    if declared is None or entry is None:
        return ()
    # The solver filters the requested list before allocating AUTO_WRITE
    # fields (ionicModelIO::exportedFieldNamesRef), so a raw dictionary token
    # is not output evidence: predict only names the selected model can export.
    accepted = {"Vm", *entry.states, *entry.algebraic}
    return tuple(name for name in declared if name in accepted)

def _exported_active_tension_variables(case: ElectroCase) -> tuple[str, ...]:
    if active_tension_model_name(case) is None:
        return ()
    return active_tension_export_list(case) or ()

def _instance_indexed_field_artifact(*, solver: str, field_name: str, description: str) -> DataArtifact:
    artifact_id = f"{solver}_{field_name.lower()}_series"
    produced_by = {
        "monodomain": "monodomainSolver",
        "bidomain": "bidomainSolver",
        "eikonal": "eikonalSolver",
        "single_cell": "singleCellSolver",
    }[solver]
    return DataArtifact(
        artifact_id=artifact_id,
        path_pattern=f"{{instance}}/{field_name}",
        format="openfoam_time_dirs",
        variables=(field_name,),
        description=description,
        produced_by=produced_by,
        instance_indexed=True,
    )

def _predict_single_cell(case: ElectroCase, spec: TutorialSpec, ionic_model: str | None) -> tuple[DataArtifact, ...]:
    if ionic_model is None:
        return ()
    return (
        DataArtifact(
            artifact_id="single_cell_trace",
            path_pattern="postProcessing/*.txt",
            format="csv_sweep",
            variables=_exported_ionic_variables(case, ionic_model) + _exported_active_tension_variables(case),
            description=f"Per-case time series produced by singleCellSolver (ionicModel={ionic_model})",
            produced_by="singleCellSolver",
            instance_indexed=False,
        ),
    )

def _predict_monodomain(case: ElectroCase, spec: TutorialSpec, ionic_model: str | None) -> tuple[DataArtifact, ...]:
    if ionic_model is None:
        return ()
    artifacts: list[DataArtifact] = []
    artifacts.append(_instance_indexed_field_artifact(
        solver="monodomain",
        field_name="Vm",
        description=f"Membrane voltage Vm (monodomainSolver, ionicModel={ionic_model})",
    ))
    for var in _exported_ionic_variables(case, ionic_model):
        if var == "Vm":
            continue
        artifacts.append(_instance_indexed_field_artifact(
            solver="monodomain",
            field_name=var,
            description=f"Ionic export {var} (monodomainSolver)",
        ))
    return tuple(artifacts)

def _predict_bidomain(case: ElectroCase, spec: TutorialSpec, ionic_model: str | None) -> tuple[DataArtifact, ...]:
    if ionic_model is None:
        return ()
    artifacts: list[DataArtifact] = []
    for field_name, description in (
        ("Vm", f"Membrane voltage Vm (bidomainSolver, ionicModel={ionic_model})"),
        ("phiE", "Extracellular potential phiE (bidomainSolver)"),
        ("phiI", "Intracellular potential phiI (bidomainSolver)"),
    ):
        artifacts.append(_instance_indexed_field_artifact(
            solver="bidomain",
            field_name=field_name,
            description=description,
        ))
    for var in _exported_ionic_variables(case, ionic_model):
        if var == "Vm":
            continue
        artifacts.append(_instance_indexed_field_artifact(
            solver="bidomain",
            field_name=var,
            description=f"Ionic export {var} (bidomainSolver)",
        ))
    return tuple(artifacts)

def _predict_eikonal(case: ElectroCase, spec: TutorialSpec, ionic_model: str | None) -> tuple[DataArtifact, ...]:
    return (
        _instance_indexed_field_artifact(
            solver="eikonal",
            field_name="activationTime",
            description="Activation time (eikonalSolver)",
        ),
    )

def _predict_ecg(case: ElectroCase) -> tuple[DataArtifact, ...]:
    solvers = {str(value) for key, value in case.leaves.get(ECG, {}).items() if key.endswith(".ecgSolver")}
    artifacts: list[DataArtifact] = []
    if "pseudoECG" in solvers:
        artifacts.append(DataArtifact(
            artifact_id="ecg_pseudo_ecg",
            path_pattern="postProcessing/pseudoECG.dat",
            format="csv_probe",
            description="Pseudo-ECG time series at the declared electrodes",
            produced_by="pseudoECG",
            instance_indexed=False,
        ))
    if "torsoECG" in solvers:
        artifacts.append(DataArtifact(
            artifact_id="ecg_torso_ecg",
            path_pattern="postProcessing/torsoECG.dat",
            format="csv_probe",
            description="Torso-ECG time series at the declared electrodes",
            produced_by="torsoECG",
            instance_indexed=False,
        ))
    return tuple(artifacts)

def _predict_purkinje(case: ElectroCase) -> tuple[DataArtifact, ...]:
    if not case.leaves.get(CONDUCTION_SYSTEM):
        return ()
    return (
        DataArtifact(
            artifact_id="purkinje_network_time_series",
            path_pattern="postProcessing/purkinjeNetwork.dat",
            format="csv_probe",
            description="Purkinje network time-series — node Vm, activation times, PVJ coupling currents (one row per writeInterval)",
            produced_by="conductionSystemDomain",
            instance_indexed=False,
        ),
        DataArtifact(
            artifact_id="purkinje_network_vtk_series",
            path_pattern="postProcessing/purkinjeNetworkVTK/purkinjeNetwork_*.vtk",
            format="vtk_sequence",
            description="Per-timestep Purkinje network VTK — one file per write step named purkinjeNetwork_<6-digit-timeIndex>.vtk",
            produced_by="conductionSystemDomain",
            instance_indexed=False,
        ),
    )

def _predict_verification(case: ElectroCase) -> tuple[DataArtifact, ...]:
    verifier_type = verification_model_type(case)
    if verifier_type is None:
        return ()
    return (
        DataArtifact(
            artifact_id="verification_error_summary",
            # Every non-Eikonal verifier writes "<...>_<N>_cells.dat" with nothing
            # after "cells" but the extension:
            #   3D_19_cells.dat                   (manufacturedFDAMonodomainVerifier)
            #   rotatedAnisotropy_3D_19_cells.dat (manufacturedAnisotropicMonodomainVerifier)
            #   bathBidomain_3D_19_cells.dat      (manufacturedFDABathBidomainVerifier)
            #   <dimension>_19_cells.dat          (manufacturedFDABidomainVerifier)
            # manufacturedEikonalVerifier writes its own file; an ECG verifier's summary exists only with the ECG.
            path_pattern=(
                "postProcessing/manufacturedEikonalActivationTime.dat" if verifier_type == "manufacturedEikonalVerifier"
                else "postProcessing/*_cells.dat"
            ),
            format="csv_probe",
            description=f"Manufactured-solution L1/L2/Linf error norms emitted by {verifier_type}",
            produced_by=verifier_type,
            instance_indexed=False,
        ),
    )

def _predict_active_tension(case: ElectroCase, model: str) -> tuple[DataArtifact, ...]:
    if model == "singleCell":
        return ()
    at_model = active_tension_model_name(case)
    if at_model is None:
        return ()
    variables = _exported_active_tension_variables(case)
    return tuple(
        DataArtifact(
            artifact_id=f"active_tension_{var}_series",
            path_pattern=f"{{instance}}/{var}",
            format="openfoam_time_dirs",
            variables=(var,),
            description=f"Active tension {var} (activeTensionModel={at_model})",
            produced_by="sequentialElectroMechanical",
            instance_indexed=True,
        )
        for var in variables
    )

_MODEL_HANDLERS: dict[str, SolverHandler] = {
    "singleCell": _predict_single_cell,
    "monodomain": _predict_monodomain,
    "bidomain": _predict_bidomain,
    "eikonal": _predict_eikonal,
}

def _workflow_runs_a_solver(spec: TutorialSpec | None) -> bool:
    """False for a workflow that states its steps and runs no solver command: the electro files then only configure a utility, as for ``ionicHeterogeneityProbe``. A parallel solve is ``mpirun`` with the solver among its arguments."""
    dag = spec.metadata.get("workflow_dag") if spec is not None and spec.metadata else None
    steps = dag.get("steps") if dag else None
    if not steps:
        return True
    return any(
        token in CARDIAC_SOLVER_COMMANDS for step in steps for token in (step.get("command"), *step.get("args", ()))
    )

def predict_cardiac_artifacts(case_root: Path, spec: TutorialSpec | None) -> tuple[DataArtifact, ...]:
    if not _workflow_runs_a_solver(spec):
        return ()
    try:
        case = read_electro_case(case_root)
    except (OSError, ValueError, KeyError):
        return ()
    model = None if case is None else model_of(case)
    if model is None:
        return ()
    ionic_model = next(iter(ionic_model_names(case)), None)
    handler = _MODEL_HANDLERS.get(model)
    solver_derived = handler(case, spec, ionic_model) if handler is not None else ()
    return (
        solver_derived
        + _predict_ecg(case)
        + _predict_purkinje(case)
        + _predict_verification(case)
        + _predict_active_tension(case, model)
    )
