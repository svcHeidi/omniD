"""The idealized-heart records: one per sibling case of ``electroHeart`` and ``pathos/ionicPathology``.

Each case's ``Allrun`` copies the heart mesh and its fields from ``idealizedHeart/mesh`` (which ``prepareHeartMesh``
writes from ``mesh/heartTorso``) and a Purkinje graph from its ``constant/``, derives ``t = 1 - tm`` with
``setExprFields`` and runs ``cardiacFoam``. The records take the mesh and the graphs as inputs; the mesh is generated,
so it resolves once ``prepareHeartMesh`` has written it, or when supplied (``--input heartMesh=<dir>``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import (
    PRESENT, AxisContract, AxisPatch, AxisResult, CaseSignature, RecordInput, TutorialRecord, TutorialRecordError,
    WorkflowStep,
)

from .case_outputs import (
    CONDUCTION_SYSTEM_PROPERTIES, ECG_PROPERTIES, ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES,
    electro_slot, with_default_values,
)
from .routes import redistribute_restart_state_step, solve_step

_ELECTRO_HEART = "idealizedHeart/electroHeart"
_IONIC_PATHOLOGY = "idealizedHeart/pathos/ionicPathology"

HEART_MESH_INPUT_NAME = "heartMesh"
PURKINJE_GRAPHS_INPUT_NAME = "purkinjeGraphs"

_POLY_MESH = "constant/polyMesh"
_PURKINJE_GRAPH = "constant/purkinjeGraph"
_PIG_PURKINJE_GRAPH = "constant/purkinjeGraphPig"
_PRE_PACING = "constant/prePacingProperties"

#: The heart fields each ``Allrun`` copies from ``../mesh/0``.
ELECTRO_HEART_FIELDS = ("fiber", "sheet", "sheetNormal", "tm", "tv", "apicobasal", "Conductivity")
PATHOLOGY_FIELDS = ("tm", "Conductivity")


def heart_mesh_input(fields: tuple[str, ...]) -> RecordInput:
    """The heart mesh and ``fields`` as ``prepareHeartMesh`` writes them under ``idealizedHeart/mesh``."""
    return RecordInput(
        name=HEART_MESH_INPUT_NAME, native_relpath="idealizedHeart/mesh",
        files=((_POLY_MESH, _POLY_MESH), *((f"0/{field}", f"0/{field}") for field in fields)),
    )


def purkinje_graphs_input(*graphs: str) -> RecordInput:
    """The Purkinje graphs ``idealizedHeart/mesh/constant`` holds, each under its own name in ``constant/``."""
    return RecordInput(
        name=PURKINJE_GRAPHS_INPUT_NAME, native_relpath="idealizedHeart/mesh/constant",
        files=tuple((graph, f"constant/{graph}") for graph in graphs),
    )


#: ``Allrun human|pig``: the graph file each tree is, in ``constant/``.
PURKINJE_TREES = {"human": "purkinjeGraph", "pig": "purkinjeGraphPig"}


#: The one network of each case.
_NETWORK = "purkinjeNetwork"


def purkinje_tree_axis(name: str) -> AxisContract:
    """``Allrun human|pig``: the Purkinje tree, as the graph file ``graphFile`` names."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # the graphs are an input; the axis names one of them
        if value not in PURKINJE_TREES:
            raise TutorialRecordError(
                f"purkinjeTree axis {name!r}: {value!r} is not one of {sorted(PURKINJE_TREES)}", code="axis_rule",
            )
        return AxisResult(patches=(AxisPatch(
            document=CONDUCTION_SYSTEM_PROPERTIES, key_path=(_NETWORK, "graphFile"), value=PURKINJE_TREES[value],
            value_kind="word",
        ),))

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The Purkinje tree, one of {sorted(PURKINJE_TREES)} (Allrun human|pig): graphFile names "
            "constant/purkinjeGraph (human, every terminal on the endocardium) or constant/purkinjeGraphPig (pig, "
            "transmural terminals), both from idealizedHeart/mesh/constant. Unset, the case's own purkinjeGraph."
        ),
    )


def _set_expr_fields_step() -> WorkflowStep:
    """``setExprFields``: ``t = 1 - tm``, the orientation the ionic-heterogeneity bands read."""
    return WorkflowStep(
        step_id="setExprFields", command=("setExprFields",),
        consumes=("system/setExprFieldsDict", "system/controlDict", _POLY_MESH, "0/tm"), produces=("0/t",),
    )


def _signature(
    myocardium: str, network: str, coupler: str, ecg: str, *, regression: bool, override: str | None = None,
) -> CaseSignature:
    """``override`` is an ``ionicConstantOverrides`` key only this case sets, which tells it from its siblings."""
    return CaseSignature(
        selections={
            **({electro_slot(IONIC_PROPERTIES, f"ionicConstantOverrides.{override}"): PRESENT} if override else {}),
            electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
            electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): myocardium,
            electro_slot(CONDUCTION_SYSTEM_PROPERTIES, f"{_NETWORK}.conductionSystemSolver"): network,
            electro_slot(CONDUCTION_SYSTEM_PROPERTIES, f"{_NETWORK}.coupling.type"): coupler,
            electro_slot(ECG_PROPERTIES, "ECG.ecgSolver"): ecg,
        },
        regression=regression,
    )


#: ``electroHeart``'s sibling cases: the myocardium model, the network solver, the coupler and the ECG each selects.
_ELECTRO_HEART_VARIANTS = {
    "monodomain": ("monodomain", "monodomain1DSolver", "reactionDiffusionPvjCoupler", "pseudoECG"),
    "eikonal": ("eikonal", "eikonalSolver1D", "eikonalPvjCoupler", "eikonalECG"),
    "hybrid": ("monodomain", "restitutionEikonalSolver1D", "eikonalMonodomainPvjCoupler", "pseudoECG"),
}


def _reads(myocardium: str) -> tuple[str, ...]:
    cell_model = () if myocardium == "eikonal" else (IONIC_PROPERTIES,)
    return (ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES, *cell_model, CONDUCTION_SYSTEM_PROPERTIES, ECG_PROPERTIES)

#: The junction probe (``system/injectionProbe``), which the regression reads.
_INJECTION_PROBE = "postProcessing/injectionProbe/0/activationTime"

#: The stack predicts ``pseudoECG.dat`` from ecgProperties; the eikonal ECG's file the step declares itself.
_DECLARED_ECG_OUTPUTS = {"eikonalECG": ("postProcessing/eikonalECG.dat",)}


def _electro_heart_record(word: str) -> TutorialRecord:
    myocardium, network, coupler, ecg = _ELECTRO_HEART_VARIANTS[word]
    reads = _reads(myocardium)
    # The eikonal case reads no pre-pacing: its model integrates no cell model.
    pre_pacing = () if myocardium == "eikonal" else (_PRE_PACING,)
    return TutorialRecord(
        name=f"electroHeart{word[0].upper()}{word[1:]}",
        native_case_relpath=f"{_ELECTRO_HEART}/{word}",
        signature=_signature(myocardium, network, coupler, ecg, regression=True),
        inputs=(
            heart_mesh_input(ELECTRO_HEART_FIELDS),
            purkinje_graphs_input("purkinjeGraph", "purkinjeGraphPig"),
        ),
        axes=(purkinje_tree_axis("purkinjeTree"),),
        workflow_steps=(
            _set_expr_fields_step(),
            solve_step(
                (*with_default_values(*reads), _INJECTION_PROBE, *_DECLARED_ECG_OUTPUTS.get(ecg, ())),
                reads=reads,
                consumes=(
                    "system/injectionProbe", *pre_pacing, _POLY_MESH, "0", _PURKINJE_GRAPH, _PIG_PURKINJE_GRAPH,
                ),
            ),
            redistribute_restart_state_step(),
        ),
    )


ELECTRO_HEART_RECORDS = tuple(_electro_heart_record(word) for word in _ELECTRO_HEART_VARIANTS)


#: The override each pathology case alone carries: ischemia raises the extracellular potassium everywhere, Brugada
#: scales the epicardial transient outward current.
_PATHOLOGY_OVERRIDE = {"ischemia": "global.set.K_o", "brugada": "epicardialCells.scale.g_to"}


def _ionic_pathology_record(word: str) -> TutorialRecord:
    return TutorialRecord(
        name=f"ionicPathology{word[0].upper()}{word[1:]}",
        native_case_relpath=f"{_IONIC_PATHOLOGY}/{word}",
        signature=_signature(
            "monodomain", "monodomain1DSolver", "reactionDiffusionPvjCoupler", "pseudoECG", regression=False,
            override=_PATHOLOGY_OVERRIDE[word],
        ),
        inputs=(
            heart_mesh_input(PATHOLOGY_FIELDS),
            purkinje_graphs_input("purkinjeGraph"),
        ),
        workflow_steps=(
            _set_expr_fields_step(),
            solve_step(
                with_default_values(*_reads("monodomain")), reads=_reads("monodomain"),
                consumes=(_POLY_MESH, "0", _PURKINJE_GRAPH),
            ),
            redistribute_restart_state_step(),
        ),
    )


IONIC_PATHOLOGY_RECORDS = tuple(_ionic_pathology_record(word) for word in ("ischemia", "brugada"))

RECORDS = ELECTRO_HEART_RECORDS + IONIC_PATHOLOGY_RECORDS
