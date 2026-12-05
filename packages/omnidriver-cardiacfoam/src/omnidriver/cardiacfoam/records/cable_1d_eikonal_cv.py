"""``cable1DEikonalCV``, the eikonal conduction-velocity record on the 1D cable.
``blockMesh``, ``cardiacFoam``, then the case's own ``setup/extract_cv.py``.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import ABSENT, CaseSignature, TutorialRecord

from .cable_axes import cable_dx_axis
from .case_outputs import WITH_DEFAULT_VALUES, electro_slot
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
        electro_slot("myocardiumSolver"): "eikonalSolver",
        electro_slot("eikonalSolverCoeffs.conductivitySource"): "uniform",
        electro_slot("eikonalSolverCoeffs.eikonalAdvectionDiffusionApproach"): True,
        electro_slot("eikonalSolverCoeffs.verificationModel.type"): (ABSENT, "none"),
        electro_slot("ecgDomains"): ABSENT,
        electro_slot("eikonalSolverCoeffs.conductionNetworkDomains"): ABSENT,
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
                WITH_DEFAULT_VALUES,
                "postProcessing/cableProbes/*/Vm",
                "postProcessing/cableProbes/*/activationTime",
            ),
            consumes=("0/activationTime", "system/cableProbes"),
        ),
        redistribute_restart_state_step(),
        cable_cv_summary_step(),
    ),
)
