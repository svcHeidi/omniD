"""``idealizedTorso``: the bidomain ventricles in the idealized torso, with the ECG through lead fields
(``Allrun leadField``).

The ``Allrun`` writes its options into ``local/``, which ``system/fvSchemes`` ``#include``s (not ``IfPresent``) inside
``gradSchemes`` and ``laplacianSchemes``. A staged case holds no ``local/``, so the record writes each of the two
blocks whole, its own entries and the option's, which drops the include.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, Derivation, RecordInput, TutorialRecord, TutorialRecordError,
    WorkflowStep,
)

from .case_outputs import (
    CONDUCTION_SYSTEM_PROPERTIES, ECG_PROPERTIES, ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES, REACTION_DIFFUSION_FILES,
    TORSO_PROPERTIES, electro_slot, with_default_values,
)
from .idealized_heart import purkinje_graphs_input
from .manufactured_solution_axes import control_dict_axis
from .routes import build_lead_fields_step, redistribute_restart_state_step, solve_step

_FV_SCHEMES = "system/fvSchemes"
_POLY_MESH = "constant/polyMesh"
_HEART_CONDUCTIVITY = "constant/heartConductivity"
_CONDUCTIVITY_SCRIPT = "setup/heartConductivity.py"

#: ``Allrun sealed|stock``: the gradient entries each writes to ``local/gradSchemes``, and stock's ``local/wall``.
_SEALED_GRADIENTS = {
    name: "sealedWallLeastSquares" for name in ("grad(Vm)", "grad(Vm.component(0))", "grad(phiE)", "grad(phiE.component(0))")
}
_WALLS = {"sealed": _SEALED_GRADIENTS, "stock": {}}
_SEALED_HEART_BOUNDARY = ("sealedHeartBoundary",)
#: The files the lead-field case reads.
_READS = (*REACTION_DIFFUSION_FILES, CONDUCTION_SYSTEM_PROPERTIES, TORSO_PROPERTIES, ECG_PROPERTIES)

#: ``Allrun -laplacian corrected|bounded``: the entry each writes to ``local/laplacianSchemes``.
_LAPLACIANS = {
    "corrected": {},
    "bounded": {
        "laplacian(interpolate(conductivityIntracellular),Vm)": "boundedCorrectionGauss linear corrected MC 0.1",
    },
}
_ALLRUN_WALL = "sealed"
_ALLRUN_LAPLACIAN = "corrected"


def _block(staged_case_root: Path, block: str, entries: Mapping[str, str], *, yields: bool = False) -> AxisPatch:
    """``block`` of ``system/fvSchemes`` written whole: the case's own entries without its ``#include``, then
    ``entries``."""
    from foamlib import FoamFile

    try:
        own = FoamFile(Path(staged_case_root) / _FV_SCHEMES)[block]
    except (OSError, KeyError, ValueError) as exc:
        raise TutorialRecordError(f"{_FV_SCHEMES} holds no {block} block: {exc}", code="axis_rule") from exc

    def word(value: Any) -> str:
        return " ".join(str(item) for item in value) if isinstance(value, (list, tuple)) else str(value)

    whole = {str(key): word(own[key]) for key in own.keys() if key is not None and not str(key).startswith("#")}
    return AxisPatch(
        document=_FV_SCHEMES, key_path=(block,), value={**whole, **entries}, value_kind="mapping", yields=yields,
    )


def wall_axis(name: str) -> AxisContract:
    """``Allrun sealed|stock``: the wall treatment of the heart."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _WALLS:
            raise TutorialRecordError(f"wall axis {name!r}: {value!r} is not one of {list(_WALLS)}", code="axis_rule")
        patches = (_block(staged_case_root, "gradSchemes", _WALLS[value]),)
        if value == "stock":
            patches += (AxisPatch(
                document=MYOCARDIUM_PROPERTIES, key_path=_SEALED_HEART_BOUNDARY, value=False, value_kind="boolean",
            ),)
        return AxisResult(patches=patches)

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The heart wall, one of {list(_WALLS)} (Allrun sealed|stock). sealed, the default: sealedHeartBoundary "
            "true and sealedWallLeastSquares for grad(Vm) and grad(phiE). stock: sealedHeartBoundary false and the "
            "case's leastSquares. Written into system/fvSchemes' gradSchemes, which the Allrun's local/gradSchemes "
            "fills."
        ),
    )


def laplacian_axis(name: str) -> AxisContract:
    """``Allrun -laplacian corrected|bounded``: the Laplacian of Vm in the heart."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _LAPLACIANS:
            raise TutorialRecordError(
                f"laplacian axis {name!r}: {value!r} is not one of {list(_LAPLACIANS)}", code="axis_rule",
            )
        return AxisResult(patches=(_block(staged_case_root, "laplacianSchemes", _LAPLACIANS[value]),))

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The Laplacian of Vm in the heart, laplacian(Gi,Vm), one of {list(_LAPLACIANS)} (Allrun -laplacian): "
            "the case's Gauss linear corrected (corrected, the default), or boundedCorrectionGauss linear corrected "
            "MC 0.1 (bounded). Written into system/fvSchemes' laplacianSchemes, which the Allrun's "
            "local/laplacianSchemes fills."
        ),
    )


def _allrun_schemes(stated: Mapping[str, Any], staged_case_root: Path) -> tuple[AxisPatch, ...]:
    return (
        _block(staged_case_root, "gradSchemes", _WALLS[_ALLRUN_WALL], yields=True),
        _block(staged_case_root, "laplacianSchemes", _LAPLACIANS[_ALLRUN_LAPLACIAN], yields=True),
    )


ALLRUN_SCHEMES = Derivation(
    name="allrunSchemes", derive=_allrun_schemes,
    description=(
        f"The gradSchemes and laplacianSchemes blocks the Allrun's defaults ({_ALLRUN_WALL}, -laplacian "
        f"{_ALLRUN_LAPLACIAN}) complete through local/: written whole, since the staged case has no local/ to "
        "include. The wall and laplacian axes replace them."
    ),
)

SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(ELECTRO_PROPERTIES, "torsoCoupling"): "leadField",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "bidomain",
        electro_slot(ECG_PROPERTIES, "ECG.ecgSolver"): "torsoECG",
    },
    regression=True,
    documents=(_HEART_CONDUCTIVITY,),
)

#: ``mesh/heartTorso``: the heart/torso mesh and every field of its ``0/``, as the ``Allrun`` copies them.
HEART_TORSO_INPUT = RecordInput(
    name="heartTorso", native_relpath="idealizedHeart/mesh/heartTorso",
    files=((_POLY_MESH, _POLY_MESH), ("0", "0")),
)

RECORD = TutorialRecord(
    name="idealizedTorso",
    native_case_relpath="idealizedHeart/idealizedTorso/leadField",
    signature=SIGNATURE,
    inputs=(HEART_TORSO_INPUT, purkinje_graphs_input("purkinjeGraph")),
    axes=(
        wall_axis("wall"),
        laplacian_axis("laplacian"),
        control_dict_axis("endTime", ("endTime",), "End time (Allrun -endTime): system/controlDict's endTime."),
    ),
    derivations=(ALLRUN_SCHEMES,),
    workflow_steps=(
        WorkflowStep(
            # G = sigmaCross I + (sigmaFibre - sigmaCross) f f from constant/heartConductivity and 0/fiber.
            step_id="heartConductivity", command=(f"./{_CONDUCTIVITY_SCRIPT}",),
            consumes=(_CONDUCTIVITY_SCRIPT, _HEART_CONDUCTIVITY, "0/fiber"),
            produces=("0/ConductivityIntracellular", "0/ConductivityExtracellular"),
        ),
        WorkflowStep(step_id="checkMesh", command=("checkMesh",), consumes=(_POLY_MESH,)),
        build_lead_fields_step(_READS),
        solve_step(
            with_default_values(*_READS), reads=_READS,
            consumes=("constant/prePacingProperties", _POLY_MESH, "0", "constant/purkinjeGraph"),
        ),
        redistribute_restart_state_step(),
        WorkflowStep(
            step_id="myocardiumVmMin",
            command=("postProcess", "-dict", "system/myocardiumVmMin", "-fields", "(Vm)", "-noZero"),
            consumes=("system/myocardiumVmMin",),
            produces=("postProcessing/myocardiumVmMin/*/volFieldValue.dat",),
        ),
    ),
)
