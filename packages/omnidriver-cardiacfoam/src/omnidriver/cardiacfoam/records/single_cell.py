"""``singleCell``, the single-cell tutorial record.
``blockMesh`` then ``cardiacFoam`` (``singleCellSolver``); ``ionicModel`` is the only axis.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import CaseSignature, TutorialRecord

from .case_outputs import ACTIVE_TENSION_PROPERTIES, ELECTRO_PROPERTIES, IONIC_PROPERTIES, electro_slot
from .ionic_model_axis import ionic_model_axis
from .routes import block_mesh_step, solve_step

IONIC_MODEL_AXIS_NAME = "ionicModel"

_BLOCK_MESH_DICT_DOCUMENT = "system/blockMeshDict"

AXES = (
    ionic_model_axis(IONIC_MODEL_AXIS_NAME, stimulus_document=ELECTRO_PROPERTIES),
)

#: The ``ionicModel`` axis switches the ionic model, so it is no part of the signature; the active-tension model is
#: what this tutorial alone selects among the single-cell cases.
SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "singleCell",
        electro_slot(ACTIVE_TENSION_PROPERTIES, "activeTensionModel"): "LandNiedererTWorld",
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
        solve_step(
            ("postProcessing/*.txt",), reads=(ELECTRO_PROPERTIES, IONIC_PROPERTIES, ACTIVE_TENSION_PROPERTIES),
        ),
    ),
    serial_only=True,
)
