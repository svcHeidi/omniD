"""``rotorInstability``, the self-sustained rotor tutorial record.
``blockMesh``, ``cardiacFoam``, then the ``postProcess`` that samples the probe points.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import CaseSignature, TutorialRecord, WorkflowStep

from .case_outputs import (
    ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES, REACTION_DIFFUSION_FILES, electro_slot,
    with_default_values,
)
from .routes import block_mesh_step, redistribute_restart_state_step, solve_step

#: `controlDict` runs the `rotorpoints` function during the solve too; the
#: probe file is declared on the step that rewrites it last.
_ROTOR_POINTS_FUNCTION = "rotorpoints"

SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(ELECTRO_PROPERTIES, "conductionSystem"): False,
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "monodomain",
        electro_slot(IONIC_PROPERTIES, "ionicModel"): "BuenoOrovio",
        electro_slot(MYOCARDIUM_PROPERTIES, "solutionAlgorithm"): "explicit",
        electro_slot(MYOCARDIUM_PROPERTIES, "conductivitySource"): "uniform",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="rotorInstability",
    native_case_relpath="electrophysiologyProtocols/rotorInstability",
    signature=SIGNATURE,
    workflow_steps=(
        block_mesh_step(("system/blockMeshDict", "system/controlDict")),
        solve_step(with_default_values(*REACTION_DIFFUSION_FILES), consumes=("system/rotorpoints",)),
        redistribute_restart_state_step(),
        WorkflowStep(
            step_id="samplePoints",
            command=("postProcess", "-func", _ROTOR_POINTS_FUNCTION, "-latestTime"),
            produces=("postProcessing/rotorpoints/*/activationTime",),
        ),
    ),
)
