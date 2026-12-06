"""``manufacturedEikonalECG``, the eikonal activation-time and template ECG manufactured-solution record (hex, tet and
the tet route with the error field), and ``manufacturedEikonalShell``, the same solver on a sealed spherical shell."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, Derivation, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from .case_outputs import ELECTRO_PROPERTIES, WITH_DEFAULT_VALUES, electro_slot
from .manufactured_shell_axes import (
    FV_SOLUTION, ecg_axis, key_axis, mesh_steps, shell_number_cells_axis, verifier_n, variants, wall_gradient_axis,
)
from .manufactured_solution_axes import (
    BLOCK_MESH_DICT_DOCUMENTS, case_value, dimension_axis, gmsh_seed_axis, number_cells_axis, tet_number_cells_axis,
)
from .routes import block_mesh_step, gmsh_route, set_manufactured_fields_step, solve_step

_TET_TEMPLATE_RELPATH = "box.geo.template"
_TET_MESH = "box.msh"
#: The N ``Allrun`` meshes at when given no ``-N``, hex and tet alike.
_ALLRUN_N = 20
#: The seed ``Allrun -mesh tet`` passes gmsh when given no ``-seed``.
_ALLRUN_SEED = 1

_ECG_DOMAINS = ("ecgDomains",)
_ECG = _ECG_DOMAINS + ("ECG",)

#: ``Allrun -template``: what each manufactured template writes beneath the ECG domain. singleEvent is the case's own
#: sampling (-6 to 92 by 0.25), so it sets the template word alone.
_TEMPLATES: dict[str, tuple[tuple[tuple[str, ...], Any, str], ...]] = {
    "singleEvent": ((("verificationModel", "template"), "singleEvent", "enum"),),
    "sine": (
        (("sampling", "start"), 0.0, "scalar"),
        (("sampling", "end"), 2.0, "scalar"),
        (("sampling", "deltaT"), 0.01, "scalar"),
        (("verificationModel", "template"), "sine", "enum"),
    ),
}

#: ``Allrun -electrodes five`` writes ``#remove "R.*"`` into the electrode positions: only E1-E5 stay.
_FIVE_ELECTRODES_REMOVE = re.compile("R.*")
_ELECTRODES = ("five", "all")


def template_axis(name: str, *, sine_extras: tuple[tuple[tuple[str, ...], Any, str], ...] = ()) -> AxisContract:
    """``Allrun -template``: the manufactured ECG template and the sampling window it is read over.
    ``sine_extras`` are keys sine sets besides, in :data:`_TEMPLATES`' form."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value not in _TEMPLATES:
            raise TutorialRecordError(f"template axis {name!r}: {value!r} is not one of {sorted(_TEMPLATES)}", code="axis_rule")
        return AxisResult(patches=tuple(
            AxisPatch(document=ELECTRO_PROPERTIES, key_path=_ECG + key_path, value=item, value_kind=kind)
            for key_path, item, kind in _TEMPLATES[value] + (sine_extras if value == "sine" else ())
        ))

    extras = "".join(f", and its {'.'.join(key_path)}" for key_path, _item, _kind in sine_extras)
    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The manufactured ECG template, one of {sorted(_TEMPLATES)} (Allrun -template): singleEvent, the case's "
            "own, one action-potential-like event sampled from -6 to 92 by 0.25; sine, sin(2 pi s) sampled from 0 to 2 "
            f"by 0.01 (the ECG domain's sampling start, end and deltaT, and verificationModel.template{extras})."
        ),
    )


def electrodes_axis(name: str) -> AxisContract:
    """``Allrun -electrodes``: five removes every electrode the case names ``R.*``, as the Allrun's ``#remove "R.*"``
    does; all keeps the case's electrodes."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _ELECTRODES:
            raise TutorialRecordError(f"electrodes axis {name!r}: {value!r} is not one of {list(_ELECTRODES)}", code="axis_rule")
        if value == "all":
            return AxisResult()
        from foamlib import FoamFile

        positions = FoamFile(Path(staged_case_root) / ELECTRO_PROPERTIES).get(_ECG + ("electrodePositions",))
        if not hasattr(positions, "keys"):
            raise TutorialRecordError(
                f"electrodes axis {name!r}: {ELECTRO_PROPERTIES} holds no {'.'.join(_ECG)}.electrodePositions "
                "dictionary to keep five electrodes of", code="axis_rule",
            )
        names = [str(key) for key in positions.keys() if key is not None]
        return AxisResult(patches=tuple(
            AxisPatch(
                document=ELECTRO_PROPERTIES, key_path=_ECG + ("electrodePositions", electrode),
                value=None, value_kind="vector3", removes=True,
            )
            for electrode in names if _FIVE_ELECTRODES_REMOVE.fullmatch(electrode)
        ))

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The ECG electrodes, one of {list(_ELECTRODES)} (Allrun -electrodes): five keeps E1-E5 and removes every "
            "electrode named R.*; all keeps the case's 161. Unset, the case's own electrodes stay."
        ),
    )


#: The dimension axis takes no `solver_coefficients`: `eikonalSolverCoeffs` has
#: no `dimension` key (unlike bidomain's and bath's), so it sets the mesh step's
#: `-dict` argument and, in 1D and 2D, removes the 3D-only ECG.
AXES = (
    dimension_axis("dimension", mesh_step_id="mesh", ecg_domains=(ELECTRO_PROPERTIES, _ECG_DOMAINS)),
    number_cells_axis("numberCells"),
    tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
    gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
    template_axis("template"),
    electrodes_axis("electrodes"),
)

#: `eikonalMyocardiumDomain` does not override `electroModel::end()`, so the
#: solve writes `.withDefaultValues` (unlike `singleCellSolver`). The ECG files
#: are written in 3D only (the `dimension` axis removes the ECG below it), so the
#: predictor names them from the resolved case rather than the step.
_SOLVE_OUTPUTS = (WITH_DEFAULT_VALUES, "postProcessing/manufacturedEikonalActivationTime.dat")

# The native Allrun meshes with `blockMesh -dict system/blockMeshDict.3D`.
_MESH_STEP = block_mesh_step(
    BLOCK_MESH_DICT_DOCUMENTS + ("system/controlDict",), default_dict="system/blockMeshDict.3D",
)
_SOLVE_STEP = solve_step(_SOLVE_OUTPUTS, consumes=("0/activationTime",))
_WRITE_CELL_CENTRES_STEP = WorkflowStep(
    step_id="writeCellCentres",
    command=("postProcess", "-func", "writeCellCentres", "-latestTime"),
    # No `produces`: its output lands in a time directory, which cannot be
    # declared (`WorkflowStep` refuses `{`/`}`, and there is no other literal
    # path for a time-varying instance), and staging drops it regardless.
)

#: The ``dimension`` axis removes the ECG domain below 3D, so the signature reads the case as it stands.
SIGNATURE = CaseSignature(
    selections={
        electro_slot("myocardiumSolver"): "eikonalSolver",
        electro_slot("eikonalSolverCoeffs.verificationModel.type"): "manufacturedEikonalVerifier",
        electro_slot("ecgDomains.ECG.ecgSolver"): "eikonalECG",
        electro_slot("ecgDomains.ECG.verificationModel.type"): "manufacturedEikonalECGVerifier",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="manufacturedEikonalECG",
    native_case_relpath="manufacturedSolutions/eikonal/cube",
    signature=SIGNATURE,
    axes=AXES,
    workflow_steps=(
        _MESH_STEP, _SOLVE_STEP,
        *gmsh_route(_TET_TEMPLATE_RELPATH, _TET_MESH, "internal", allrun_n=_ALLRUN_N, allrun_seed=_ALLRUN_SEED),
        _WRITE_CELL_CENTRES_STEP,
    ),
    variant_selector="mesh",
    default_variant="hex",
    workflow_variants={
        "hex": ("mesh", "checkMesh", "solve"),
        "tet": ("gmsh", "gmshToFoam", "checkMesh", "solve"),
        "tet-errorLocalisation": ("gmsh", "gmshToFoam", "checkMesh", "solve", "writeCellCentres"),
    },
)


_SHELL_COEFFS = ("eikonalSolverCoeffs",)
_SHELL_VERIFIER = _SHELL_COEFFS + ("verificationModel",)
#: ``Allrun -template sine`` on the shell also raises the quadrature orders: the template's wavelength in space is shorter.
_SHELL_SINE_QUADRATURE = (
    (("verificationModel", "referenceQuadratureOrder"), 192, "integer"),
    (("verificationModel", "checkQuadratureOrders"), [48, 96, 128], "integer_list"),
)
_RELAXED_EQUATIONS = ("relaxationFactors", "equations", '"activationTime.*"')


def relaxation_axis(name: str) -> AxisContract:
    """``Allrun -relaxation``: the equation relaxation of ``activationTime``; none removes the ``relaxationFactors``
    block, as the Allrun's ``#remove relaxationFactors`` does."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value == "none":
            return AxisResult(patches=(AxisPatch(
                document=FV_SOLUTION, key_path=("relaxationFactors",), value=None, value_kind="mapping", removes=True,
            ),))
        try:
            factor = float(value)
        except ValueError:
            factor = math.nan
        if not (math.isfinite(factor) and factor > 0):
            raise TutorialRecordError(
                f"relaxation axis {name!r}: {value!r} is neither a positive number nor none", code="axis_rule",
            )
        return AxisResult(patches=(AxisPatch(
            document=FV_SOLUTION, key_path=_RELAXED_EQUATIONS, value=factor, value_kind="scalar",
        ),))

    return AxisContract(
        name=name, value_kind="string", unit=None, resolve=resolve,
        description=(
            "The equation relaxation of activationTime, a positive number or none (Allrun -relaxation): system/fvSolution "
            "relaxationFactors.equations.\"activationTime.*\"; none removes the relaxationFactors block."
        ),
    )


def c0_axis(name: str) -> AxisContract:
    """``Allrun -c0``: the eikonal ``c0``, written with the dimensions the case gives it."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        written = case_value(staged_case_root, ELECTRO_PROPERTIES, _SHELL_COEFFS + ("c0",))
        dimensions = getattr(written, "dimensions", None)
        if dimensions is None:
            raise TutorialRecordError(f"c0 axis {name!r}: {ELECTRO_PROPERTIES} holds no dimensioned c0", code="axis_rule")
        return AxisResult(patches=(AxisPatch(
            document=ELECTRO_PROPERTIES, key_path=_SHELL_COEFFS + ("c0",),
            value={"value": value, "dimensions": list(dimensions)}, value_kind="dimensioned_scalar",
        ),))

    return AxisContract(
        name=name, value_kind="scalar", unit=None, exclusive_minimum=0, resolve=resolve,
        description="The eikonal c0 (Allrun -c0): eikonalSolverCoeffs.c0, with the dimensions the case gives it.",
    )


def fibre_angles_axis(name: str) -> AxisContract:
    """``Allrun -fibreAngles "a b"``: the verifier's fibre angle at the inner wall and its rotation across the wall, in
    degrees, with the third angle the Allrun writes: 0."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if len(value) != 2:
            raise TutorialRecordError(f"fibreAngles axis {name!r}: takes two angles, not {len(value)}", code="axis_rule")
        return AxisResult(patches=(AxisPatch(
            document=ELECTRO_PROPERTIES, key_path=_SHELL_VERIFIER + ("fibreAngles",), value=[*value, 0],
            value_kind="vector3",
        ),))

    return AxisContract(
        name=name, value_kind="scalar_list", unit="deg", resolve=resolve,
        description=(
            "The fibre angle at the inner wall and its rotation across the wall (Allrun -fibreAngles): the verifier's "
            "fibreAngles (a b 0). Needs eigenvalues."
        ),
    )


def _shell_allrun_rules(stated: Mapping[str, Any], staged_case_root: Path) -> tuple[AxisPatch, ...]:
    del staged_case_root  # this derivation reads nothing from the staged case
    if "fibreAngles" in stated and "eigenvalues" not in stated:
        raise TutorialRecordError("fibreAngles needs eigenvalues, as Allrun -fibreAngles does", code="axis_rule")
    if "eigenvalues" in stated and stated.get("ecg"):
        raise TutorialRecordError(
            "eigenvalues does not apply to the ECG reference, which uses the default tensor, as Allrun -eigenvalues "
            "refuses with -ecg", code="axis_rule",
        )
    if "template" in stated and not stated.get("ecg"):
        raise TutorialRecordError("template needs ecg, as Allrun -template does", code="axis_rule")
    return ()


SHELL_ALLRUN_RULES = Derivation(
    name="shellAllrunRules", derive=_shell_allrun_rules,
    description=(
        "What the shell's Allrun refuses: fibreAngles without eigenvalues, eigenvalues with ecg, and template without "
        "ecg. It derives nothing."
    ),
)

SHELL_SIGNATURE = CaseSignature(
    selections={
        electro_slot("myocardiumSolver"): "eikonalSolver",
        electro_slot("eikonalSolverCoeffs.verificationModel.type"): "manufacturedShellEikonalVerifier",
    },
    regression=True,
)

SHELL_RECORD = TutorialRecord(
    name="manufacturedEikonalShell",
    native_case_relpath="manufacturedSolutions/eikonal/sphericalShell",
    signature=SHELL_SIGNATURE,
    axes=(
        shell_number_cells_axis("numberCells"),
        tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
        gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
        wall_gradient_axis("wallGradient"),
        key_axis(
            "formulation", ELECTRO_PROPERTIES, _SHELL_COEFFS + ("eikonalAdvectionDiffusionApproach",),
            "The metric term, one of ['explicit', 'advectionDiffusion'] (Allrun -formulation): "
            "eikonalAdvectionDiffusionApproach false or true.",
            kind="enum", words={"explicit": False, "advectionDiffusion": True},
        ),
        key_axis(
            "iterations", FV_SOLUTION, ("PIMPLE", "nOuterCorrectors"),
            "At most this many outer iterations (Allrun -iterations): system/fvSolution's PIMPLE nOuterCorrectors.",
            kind="integer", exclusive_minimum=0,
        ),
        key_axis(
            "exactStart", ELECTRO_PROPERTIES, _SHELL_VERIFIER + ("initialiseExact",),
            "Start the iteration from the exact field outside the pinned cells (Allrun -exactStart): the verifier's "
            "initialiseExact.",
            kind="boolean",
        ),
        c0_axis("c0"),
        key_axis(
            "conormalStabilisation", ELECTRO_PROPERTIES, _SHELL_COEFFS + ("eikonalConormalStabilisation",),
            "The conormal magnitude as the implicit diffusion coefficient (Allrun -conormalStabilisation): "
            "eikonalConormalStabilisation.",
            kind="boolean",
        ),
        relaxation_axis("relaxation"),
        key_axis(
            "eigenvalues", ELECTRO_PROPERTIES, _SHELL_VERIFIER + ("conductivityEigenvalues",),
            "The conductivity eigenvalues in place of the default tensor (Allrun -eigenvalues): the verifier's "
            "conductivityEigenvalues. Not with ecg.",
            kind="vector3",
        ),
        fibre_angles_axis("fibreAngles"),
        key_axis(
            "pinnedRadius", ELECTRO_PROPERTIES, _SHELL_VERIFIER + ("pinnedRadius",),
            "The radius of the ball of pinned cells around the stimulus point (Allrun -pinnedRadius): the verifier's "
            "pinnedRadius.",
            kind="scalar", exclusive_minimum=0,
        ),
        ecg_axis("ecg"),
        template_axis("template", sine_extras=_SHELL_SINE_QUADRATURE),
    ),
    derivations=(verifier_n(_SHELL_VERIFIER), SHELL_ALLRUN_RULES),
    workflow_steps=(
        *mesh_steps("myocardium"),
        set_manufactured_fields_step("0/Conductivity"),
        solve_step((WITH_DEFAULT_VALUES, "postProcessing/*_cells.dat"), consumes=("0/activationTime",)),
    ),
    workflow_variants=variants("solve"),
    variant_selector="mesh",
    default_variant="hex",
)
