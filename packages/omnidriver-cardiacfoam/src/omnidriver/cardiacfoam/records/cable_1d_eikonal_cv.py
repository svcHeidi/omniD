"""``cable1DEikonalCV``, the eikonal conduction-velocity record on the 1D cable.
``blockMesh``, ``cardiacFoam``, then the case's own ``setup/extract_cv.py``.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import ABSENT, CaseSignature, TutorialRecord

from .cable_axes import cable_dx_axis
from .case_outputs import EIKONAL_FILES, ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES, electro_slot, with_default_values
from .routes import block_mesh_step, cable_cv_summary_step, redistribute_restart_state_step, solve_step

DX_AXIS_NAME = "dx"

AXES = (
    cable_dx_axis(DX_AXIS_NAME),
)

#: A plain eikonal tissue solve: no verifier (``verificationModel::selectedType`` reads an empty word when the block is
#: missing, and ``::New`` builds nothing for it or for ``none``), no ECG and no conduction network. The eikonal case
#: ``configurationChecks`` generates with the same dictionary is told apart only by being a configuration check.
SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "eikonal",
        electro_slot(MYOCARDIUM_PROPERTIES, "conductivitySource"): "uniform",
        electro_slot(MYOCARDIUM_PROPERTIES, "eikonalAdvectionDiffusionApproach"): True,
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): (ABSENT, "none"),
        electro_slot(ELECTRO_PROPERTIES, "ecg"): False,
        electro_slot(ELECTRO_PROPERTIES, "conductionSystem"): False,
    },
)

RECORD = TutorialRecord(
    name="cable1DEikonalCV",
    native_case_relpath="electrophysiologyProtocols/cableProtocol/eikonal1DCableCV",
    signature=SIGNATURE,
    axes=AXES,
    workflow_steps=(
        block_mesh_step(("system/blockMeshDict", "system/controlDict")),
        solve_step(
            (
                *with_default_values(*EIKONAL_FILES),
                "postProcessing/cableProbes/*/Vm",
                "postProcessing/cableProbes/*/activationTime",
            ),
            reads=EIKONAL_FILES, consumes=("0/activationTime", "system/cableProbes"),
        ),
        redistribute_restart_state_step(),
        cable_cv_summary_step(),
    ),
)
