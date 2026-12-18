"""``purkinjeRestitution2DAntegrade``, ``...Retrograde`` and ``...Monodomain``: one record per sibling case of
``electrophysiologyProtocols/purkinjeRestitution2D``.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import ABSENT, CaseSignature, TutorialRecord, WorkflowStep

from .case_outputs import (
    CONDUCTION_SYSTEM_PROPERTIES, ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES, REACTION_DIFFUSION_FILES, electro_slot,
    with_default_values,
)
from .routes import block_mesh_step, redistribute_restart_state_step, solve_step

_NATIVE_CASES = "electrophysiologyProtocols/purkinjeRestitution2D"
_CONTROL_DICT = "system/controlDict"
_PURKINJE_GRAPH = "constant/purkinjeGraph"
_NETWORK = "purkinjeNetwork"
_READS = (*REACTION_DIFFUSION_FILES, CONDUCTION_SYSTEM_PROPERTIES)

#: Written by the network solver of every case, and by `runPurkinjeGraph`.
_NETWORK_OUTPUTS = ("postProcessing/purkinjeNetwork.dat", "postProcessing/purkinjeNetworkVTK/*")

SOLVER_SELECTOR_NAME = "solver"
COUPLED_VARIANT = "coupled"
GRAPH_ONLY_VARIANT = "graphOnly"
_SOLVE_STEP_ID = "solve"
_GRAPH_ONLY_STEP_ID = "solveGraphOnly"


def _signature(network_solver: str, *, coupling: dict, stimulus: dict) -> CaseSignature:
    """What one case selects: the network solver, the Purkinje-myocardium coupling and where it is stimulated."""
    return CaseSignature(
        selections={
            electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
            electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "monodomain",
            electro_slot(CONDUCTION_SYSTEM_PROPERTIES, f"{_NETWORK}.conductionSystemSolver"): network_solver,
            **{
                electro_slot(CONDUCTION_SYSTEM_PROPERTIES, f"{_NETWORK}.coupling.{key}"): value
                for key, value in coupling.items()
            },
            **stimulus,
        },
        regression=True,
    )


def _mesh_and_solve() -> tuple[WorkflowStep, ...]:
    return (
        block_mesh_step(("system/blockMeshDict", _CONTROL_DICT)),
        solve_step((*with_default_values(*_READS), *_NETWORK_OUTPUTS), reads=_READS, consumes=(_PURKINJE_GRAPH,)),
        redistribute_restart_state_step(),
    )


#: The eikonal-network cases: the network solved by ``restitutionEikonalSolver1D``, coupled both ways. Antegrade
#: stimulates the network's root, retrograde the tissue.
_EIKONAL_COUPLING = {"type": "eikonalMonodomainPvjCoupler", "couplingMode": "bidirectional"}

ANTEGRADE_RECORD = TutorialRecord(
    name="purkinjeRestitution2DAntegrade", native_case_relpath=f"{_NATIVE_CASES}/antegrade",
    signature=_signature(
        "restitutionEikonalSolver1D", coupling=_EIKONAL_COUPLING,
        stimulus={electro_slot(MYOCARDIUM_PROPERTIES, "externalStimulus"): ABSENT},
    ),
    workflow_steps=_mesh_and_solve(),
)
RETROGRADE_RECORD = TutorialRecord(
    name="purkinjeRestitution2DRetrograde", native_case_relpath=f"{_NATIVE_CASES}/retrograde",
    signature=_signature(
        "restitutionEikonalSolver1D", coupling=_EIKONAL_COUPLING,
        stimulus={electro_slot(CONDUCTION_SYSTEM_PROPERTIES, f"{_NETWORK}.rootStimulus"): ABSENT},
    ),
    workflow_steps=_mesh_and_solve(),
)

#: The case's README and regression also advance the network alone on the same
#: mesh, with `runPurkinjeGraph` on its one network.
MONODOMAIN_RECORD = TutorialRecord(
    name="purkinjeRestitution2DMonodomain",
    native_case_relpath=f"{_NATIVE_CASES}/monodomain",
    signature=_signature(
        "monodomain1DSolver",
        coupling={"type": "reactionDiffusionPvjCoupler", "pvjCouplingScheme": "implicit", "couplingMode": "unidirectional"},
        stimulus={},
    ),
    workflow_steps=(
        *_mesh_and_solve(),
        WorkflowStep(
            step_id=_GRAPH_ONLY_STEP_ID,
            command=("runPurkinjeGraph", "-network", _NETWORK),
            consumes=(_CONTROL_DICT, *_READS, _PURKINJE_GRAPH),
            produces=_NETWORK_OUTPUTS,
        ),
    ),
    workflow_variants={
        COUPLED_VARIANT: ("mesh", _SOLVE_STEP_ID, "redistributeRestartState"),
        GRAPH_ONLY_VARIANT: ("mesh", _GRAPH_ONLY_STEP_ID),
    },
    variant_selector=SOLVER_SELECTOR_NAME,
    default_variant=COUPLED_VARIANT,
)

RECORDS = (ANTEGRADE_RECORD, RETROGRADE_RECORD, MONODOMAIN_RECORD)
