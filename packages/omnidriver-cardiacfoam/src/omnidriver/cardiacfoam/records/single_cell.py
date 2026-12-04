"""``singleCell``, the single-cell tutorial record: ``electrophysiologyProtocols/singleCell``.
``blockMesh`` then ``cardiacFoam`` (``singleCellSolver``); ``ionicModel`` is the only axis.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import CaseSignature, TutorialRecord

from .case_outputs import ELECTRO_PROPERTIES, electro_slot
from .ionic_model_axis import ionic_model_axis
from .routes import block_mesh_step, solve_step

_SINGLE_CELL_SOLVER_COEFFS = ("singleCellSolverCoeffs",)

IONIC_MODEL_AXIS_NAME = "ionicModel"

_BLOCK_MESH_DICT_DOCUMENT = "system/blockMeshDict"

AXES = (
    ionic_model_axis(
        IONIC_MODEL_AXIS_NAME,
        document=ELECTRO_PROPERTIES, scope=_SINGLE_CELL_SOLVER_COEFFS,
    ),
)

#: The ``ionicModel`` axis switches the ionic model, so it is no part of the signature; the active-tension model is
#: what this tutorial alone selects among the single-cell cases.
SIGNATURE = CaseSignature(
    selections={
        electro_slot("myocardiumSolver"): "singleCellSolver",
        electro_slot("singleCellSolverCoeffs.activeTensionModel"): "LandNiedererTWorld",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="singleCell",
    native_case_relpath="electrophysiologyProtocols/singleCell",
    signature=SIGNATURE,
    axes=AXES,
    workflow_steps=(
        block_mesh_step((_BLOCK_MESH_DICT_DOCUMENT, "system/controlDict")),
        solve_step(("postProcessing/*.txt",)),
    ),
    serial_only=True,
)
