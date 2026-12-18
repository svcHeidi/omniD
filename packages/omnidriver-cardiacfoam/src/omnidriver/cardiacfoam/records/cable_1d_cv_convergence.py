"""``cable1DCVConvergence``, the ``dx`` convergence record on the same case as ``cable1DRestitution``.
Runs ``blockMesh``, ``cardiacFoam``, then the case's own ``setup/extract_cv.py``, which ``Allrun`` leaves to a manual
call.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import TutorialRecord

from .cable_axes import MONODOMAIN_CABLE_CASE, MONODOMAIN_CABLE_SIGNATURE, cable_dx_axis
from .case_outputs import REACTION_DIFFUSION_FILES, with_default_values
from .routes import block_mesh_step, cable_cv_summary_step, redistribute_restart_state_step, solve_step

DX_AXIS_NAME = "dx"

AXES = (
    cable_dx_axis(DX_AXIS_NAME),
)

RECORD = TutorialRecord(
    name="cable1DCVConvergence",
    native_case_relpath=MONODOMAIN_CABLE_CASE,
    signature=MONODOMAIN_CABLE_SIGNATURE,
    axes=AXES,
    workflow_steps=(
        block_mesh_step(("system/blockMeshDict", "system/controlDict")),
        solve_step(
            (
                *with_default_values(*REACTION_DIFFUSION_FILES),
                "postProcessing/cableProbes/*/Vm", "postProcessing/cableProbes/*/activationTime",
            ),
            consumes=("system/cableProbes",),
        ),
        redistribute_restart_state_step(),
        cable_cv_summary_step(),
    ),
)
