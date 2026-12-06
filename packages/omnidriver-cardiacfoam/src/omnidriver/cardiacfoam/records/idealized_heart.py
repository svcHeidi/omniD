"""The idealized-heart records: ``electroHeart`` and ``pathos/ionicPathology``, one record per ``Allrun`` variant word.

Each ``Allrun`` links ``electroProperties.<word>`` to the name the solver reads, copies the heart mesh and its fields
from ``../mesh`` (which ``../prepareHeartMesh`` writes from ``mesh/heartTorso``) and a Purkinje graph from
``../mesh/constant``, derives ``t = 1 - tm`` with ``setExprFields`` and runs ``cardiacFoam``. The records take the
variant file, the mesh and the graphs as inputs; the mesh is generated, so it resolves once ``prepareHeartMesh`` has
written it, or when supplied (``--input heartMesh=<dir>``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, RecordInput, TutorialRecord, TutorialRecordError,
    WorkflowStep,
)

from .case_outputs import ELECTRO_PROPERTIES, WITH_DEFAULT_VALUES, electro_slot
from .routes import redistribute_restart_state_step, solve_step

_ELECTRO_HEART = "idealizedHeart/electroHeart"
_IONIC_PATHOLOGY = "idealizedHeart/pathos/ionicPathology"

HEART_MESH_INPUT_NAME = "heartMesh"
PURKINJE_GRAPHS_INPUT_NAME = "purkinjeGraphs"
VARIANT_INPUT_NAME = "variant"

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


def _variant_input(case: str, word: str) -> RecordInput:
    return RecordInput(
        name=VARIANT_INPUT_NAME, native_relpath=case,
        files=((f"{ELECTRO_PROPERTIES}.{word}", ELECTRO_PROPERTIES),),
    )


#: ``Allrun human|pig``: the graph file each tree is, in ``constant/``.
PURKINJE_TREES = {"human": "purkinjeGraph", "pig": "purkinjeGraphPig"}


def _graph_file_key(coefficients: str) -> tuple[str, ...]:
    return (coefficients, "conductionNetworkDomains", "purkinjeNetwork", "purkinjeGraphModelCoeffs", "graphFile")


def purkinje_tree_axis(name: str, *, coefficients: str) -> AxisContract:
    """``Allrun human|pig``: the Purkinje tree, as the graph file ``graphFile`` names."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # the graphs are an input; the axis names one of them
        if value not in PURKINJE_TREES:
            raise TutorialRecordError(
                f"purkinjeTree axis {name!r}: {value!r} is not one of {sorted(PURKINJE_TREES)}", code="axis_rule",
            )
        return AxisResult(patches=(AxisPatch(
            document=ELECTRO_PROPERTIES, key_path=_graph_file_key(coefficients), value=PURKINJE_TREES[value],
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


def _variant_signature(word: str, myocardium: str, network: str, coupler: str, ecg: str, *, regression: bool):
    document = f"{ELECTRO_PROPERTIES}.{word}"
    coefficients = f"{myocardium}Coeffs"
    return CaseSignature(
        selections={
            electro_slot("myocardiumSolver", document=document): myocardium,
            electro_slot(
                ".".join(_graph_file_key(coefficients)[:-1] + ("conductionSystemSolver",)), document=document,
            ): network,
            electro_slot(f"{coefficients}.domainCouplings.purkinjeToMyocardium.electroDomainCoupler", document=document): (
                coupler
            ),
            electro_slot("ecgDomains.ECG.ecgSolver", document=document): ecg,
        },
        regression=regression,
    )


#: ``electroHeart``'s variants: the myocardium solver, the network solver, the coupler and the ECG each selects.
_ELECTRO_HEART_VARIANTS = {
    "monodomain": ("monodomainSolver", "monodomain1DSolver", "reactionDiffusionPvjCoupler", "pseudoECG"),
    "eikonal": ("eikonalSolver", "eikonalSolver1D", "eikonalPvjCoupler", "eikonalECG"),
    "hybrid": ("monodomainSolver", "restitutionEikonalSolver1D", "eikonalMonodomainPvjCoupler", "pseudoECG"),
}

#: The junction probe (``system/injectionProbe``), which the regression reads.
_INJECTION_PROBE = "postProcessing/injectionProbe/0/activationTime"

#: The stack predicts ``pseudoECG.dat`` from ``ecgDomains``; the eikonal ECG's file the step declares itself.
_DECLARED_ECG_OUTPUTS = {"eikonalECG": ("postProcessing/eikonalECG.dat",)}


def _electro_heart_record(word: str) -> TutorialRecord:
    myocardium, network, coupler, ecg = _ELECTRO_HEART_VARIANTS[word]
    return TutorialRecord(
        name=f"electroHeart{word[0].upper()}{word[1:]}",
        native_case_relpath=_ELECTRO_HEART,
        signature=_variant_signature(word, myocardium, network, coupler, ecg, regression=True),
        inputs=(
            _variant_input(_ELECTRO_HEART, word),
            heart_mesh_input(ELECTRO_HEART_FIELDS),
            purkinje_graphs_input("purkinjeGraph", "purkinjeGraphPig"),
        ),
        axes=(purkinje_tree_axis("purkinjeTree", coefficients=f"{myocardium}Coeffs"),),
        workflow_steps=(
            _set_expr_fields_step(),
            solve_step(
                (WITH_DEFAULT_VALUES, _INJECTION_PROBE, *_DECLARED_ECG_OUTPUTS.get(ecg, ())),
                consumes=(
                    "system/injectionProbe", _PRE_PACING, _POLY_MESH, "0", _PURKINJE_GRAPH, _PIG_PURKINJE_GRAPH,
                ),
            ),
            redistribute_restart_state_step(),
        ),
    )


ELECTRO_HEART_RECORDS = tuple(_electro_heart_record(word) for word in _ELECTRO_HEART_VARIANTS)


def _ionic_pathology_record(word: str) -> TutorialRecord:
    return TutorialRecord(
        name=f"ionicPathology{word[0].upper()}{word[1:]}",
        native_case_relpath=_IONIC_PATHOLOGY,
        signature=_variant_signature(
            word, "monodomainSolver", "monodomain1DSolver", "reactionDiffusionPvjCoupler", "pseudoECG",
            regression=False,
        ),
        inputs=(
            _variant_input(_IONIC_PATHOLOGY, word),
            heart_mesh_input(PATHOLOGY_FIELDS),
            purkinje_graphs_input("purkinjeGraph"),
        ),
        workflow_steps=(
            _set_expr_fields_step(),
            solve_step(
                (WITH_DEFAULT_VALUES,),
                consumes=(_POLY_MESH, "0", _PURKINJE_GRAPH),
            ),
            redistribute_restart_state_step(),
        ),
    )


IONIC_PATHOLOGY_RECORDS = tuple(_ionic_pathology_record(word) for word in ("ischemia", "brugada"))

RECORDS = ELECTRO_HEART_RECORDS + IONIC_PATHOLOGY_RECORDS
