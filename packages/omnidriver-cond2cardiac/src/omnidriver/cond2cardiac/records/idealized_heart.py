"""The idealized-heart records: three variants under ``idealizedHeart`` in the tutorials root on its one shared mesh (Git LFS), needing no ``--input``.
The mesh is the native ``mesh`` input, overlaid onto the staged variant as each variant's ``Allrun`` copies it. They use the ``fiberfoam`` convention, so steps declare their own field paths instead of ``anatomy.py``'s ``uvc_*``.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import CaseSignature, RecordInput, TutorialRecord
from omnidriver.openfoam.polymesh import POLY_MESH_FILES

from .anatomy import CONV, step

#: The face sets setCardiacAnatomy and generatePurkinjeTree each build, by the same code (``src/endocardialSurfaces``).
FACE_SETS = tuple(
    f"constant/polyMesh/sets/{name}" for name in ("LVEndoFaces", "RVEndoFaces", "EpiFaces", "RVSeptalEndoFaces")
)

#: The idealized mesh's coordinate fields, as its own ``coordinatesConventionDict`` names and orients them.
PER_CHAMBER = ("0/tm", "0/tv", "0/apicobasal")

#: This mesh's polyMesh in full: it also carries `cellZones`/`faceZones`/`pointZones`.
IDEALIZED_MESH = POLY_MESH_FILES + tuple(
    f"constant/polyMesh/{name}" for name in ("cellZones", "faceZones", "pointZones")
)

#: The variants' shared mesh and fields: a variant folder has none until its
#: `Allrun` copies `../mesh` in, so the record reads it from the native
#: location, as a supplied input would be read.
MESH_INPUT = RecordInput(
    name="mesh",
    files=tuple((path, path) for path in (*IDEALIZED_MESH, "0/fiber", "0/sheet", *PER_CHAMBER)),
    native_relpath="idealizedHeart/mesh",
)

#: What the steps write only under some settings, so no step declares it: the two-domain conductivity tensors, and
#: setCardiacAnatomy's auxiliary fields and valve-area mask.
WRITTEN_UNDER_SOME_SETTINGS = (
    "0/ConductivityIntracellular", "0/ConductivityExtracellular", "0/phiRV", "0/groove_interface", "0/AHA_ValveArea",
)

CONDUCTIVITY = step(
    "conductivity", "setCardiacConductivity",
    # All eight mesh files: native `createMesh.H` reads the full mesh as one `fvMesh`.
    consumes=(*IDEALIZED_MESH, "0/fiber", "0/sheet"),
    produces=("0/Conductivity",),
)

ANATOMY_STEP = step(
    "anatomy", "setCardiacAnatomy",
    consumes=(CONV, "0/apicobasal", "0/tv"),
    produces=("0/AHA_Segment", "0/aha_angle", "0/aha_z", *FACE_SETS),
)

#: Its AHA fields are ANATOMY_STEP's `produces`, not authored inputs.
MORPHOMETRY = step(
    "purkinje_morphometry", "setPurkinjeMorphometry",
    consumes=(CONV,),
    produces=tuple(
        f"0/Purkinje{name}" for name in (
            "LongitudinalRegion", "CircumferentialRegion", "MorphometrySegment",
            "TerminalWeightSubendocardial", "TerminalWeightIntramural",
        )
    ),
)

#: The tree and the parameters it was grown with.
PURKINJE_TREE = step(
    "purkinje_tree", "generatePurkinjeTree",
    consumes=(CONV, *PER_CHAMBER),
    produces=(
        *FACE_SETS,
        *(f"postProcessing/generatePurkinjeTree/{name}" for name in (
            "purkinje.vtk", "lv-purkinje.vtk", "rv-purkinje.vtk", "generation_params.txt",
        )),
    ),
)

_TREE = "system/generatePurkinjeTreeDict"
_VENTRICLES = ("lv", "rv")


def _convention(key: str) -> str:
    return f"{CONV}:{key}"


def _per_ventricle(key: str, value: str) -> dict[str, str]:
    return {f"{_TREE}:{ventricle}.{key}": value for ventricle in _VENTRICLES}


#: All three variants run on the shared mesh in the `fiberfoam` convention, which is what their steps' `0/tm`,
#: `0/tv` and `0/apicobasal` rest on. The slab variant selects no model a signature can name: its Purkinje network
#: is the slab dictionary, whose keys are numeric parameters, so it is told from its siblings by holding that
#: dictionary.
SLAB_SIGNATURE = CaseSignature(
    selections={_convention("coordinateSystem"): "fiberfoam"},
    regression=True,
    documents=("system/setPurkinjeSlabDict",),
)

#: The tree dictionary's model selections (the catalogue's enums) tell the two tree variants apart.
ENDOCARDIAL_SIGNATURE = CaseSignature(
    selections={
        _convention("coordinateSystem"): "fiberfoam",
        f"{_TREE}:growthModel": "surfaceFollow",
        **_per_ventricle("terminalSelectionModel", "allLeaves"),
        **_per_ventricle("terminalModel", "endocardial"),
    },
    regression=True,
)

PIG_TRANSMURAL_SIGNATURE = CaseSignature(
    selections={
        _convention("coordinateSystem"): "fiberfoam",
        f"{_TREE}:growthModel": "surfaceFollow",
        f"{_TREE}:lv.terminalSelectionModel": "weightedField",
        f"{_TREE}:rv.terminalSelectionModel": "allLeaves",
        **_per_ventricle("terminalModel", "transmural"),
        **_per_ventricle("extension.type", "gradientFollow"),
    },
    regression=True,
)

#: Mirrors the native humanSlab variant's workflow (conductivity, anatomy, slab). The morphometry weights serve only
#: weightedField tree terminals, so the slab route has no morphometry step.
IDEALIZED_HEART = TutorialRecord(
    name="idealizedHeart",
    native_case_relpath="idealizedHeart/humanSlab",
    signature=SLAB_SIGNATURE,
    inputs=(MESH_INPUT,),
    workflow_steps=(
        CONDUCTIVITY,
        ANATOMY_STEP,
        step(
            "purkinje_slab", "setPurkinjeSlab",
            consumes=(CONV, "0/tm"),
            # It rewrites `0/Conductivity`, and the two-domain tensors when the case has them.
            produces=("0/PurkinjeLayer", "0/Conductivity"),
        ),
    ),
)

#: Mirrors humanEndocardial's workflow (conductivity, anatomy,
#: generatePurkinjeTree with LV/RV allLeaves+endocardial); the graph conversion
#: its Allrun ends with is not a step.
IDEALIZED_HEART_ENDOCARDIAL = TutorialRecord(
    name="idealizedHeartEndocardial",
    native_case_relpath="idealizedHeart/humanEndocardial",
    signature=ENDOCARDIAL_SIGNATURE,
    inputs=(MESH_INPUT,),
    workflow_steps=(
        CONDUCTIVITY,
        ANATOMY_STEP,
        PURKINJE_TREE,
    ),
)

#: Mirrors pigMorphometricTransmural's workflow (conductivity, anatomy,
#: morphometry, generatePurkinjeTree).
IDEALIZED_HEART_PIG_TRANSMURAL = TutorialRecord(
    name="idealizedHeartPigTransmural",
    native_case_relpath="idealizedHeart/pigMorphometricTransmural",
    signature=PIG_TRANSMURAL_SIGNATURE,
    inputs=(MESH_INPUT,),
    workflow_steps=(
        CONDUCTIVITY,
        ANATOMY_STEP,
        MORPHOMETRY,
        # `0/PurkinjeTerminalWeight{Subendocardial,Intramural}` are
        # MORPHOMETRY's `produces`, not authored inputs, so they are not
        # consumed here.
        PURKINJE_TREE,
    ),
)
