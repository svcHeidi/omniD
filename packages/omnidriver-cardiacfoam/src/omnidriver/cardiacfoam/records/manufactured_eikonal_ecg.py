"""``manufacturedEikonalECG``, the eikonal activation-time and template ECG manufactured-solution record (hex, tet and
the tet route with the error field), and ``manufacturedEikonalShell``, the same solver on a sealed spherical shell."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, Derivation, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from .case_outputs import (
    ECG_PROPERTIES, EIKONAL_FILES, ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES, electro_slot, with_default_values,
)
from .manufactured_shell_axes import (
    FV_SOLUTION, ecg_axis, key_axis, mesh_steps, shell_number_cells_axis, verifier_n, variants, wall_gradient_axis,
)
from .manufactured_solution_axes import (
    BLOCK_MESH_DICT_DOCUMENTS, case_value, dimension_axis, gmsh_seed_axis, number_cells_axis, tet_number_cells_axis,
)
from .routes import block_mesh_step, gmsh_route, set_manufactured_fields_step, solve_step
from .variant_axis import variant, variant_axis

_TET_TEMPLATE_RELPATH = "box.geo.template"
_TET_MESH = "box.msh"
#: The N ``Allrun`` meshes at when given no ``-N``, hex and tet alike.
_ALLRUN_N = 20
#: The seed ``Allrun -mesh tet`` passes gmsh when given no ``-seed``.
_ALLRUN_SEED = 1

#: The case's one ECG domain.
_ECG = ("ECG",)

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

def template_axis(name: str, *, sine_extras: tuple[tuple[tuple[str, ...], Any, str], ...] = ()) -> AxisContract:
    """``Allrun -template``: the manufactured ECG template and the sampling window it is read over.
    ``sine_extras`` are keys sine sets besides, in :data:`_TEMPLATES`' form."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value not in _TEMPLATES:
            raise TutorialRecordError(f"template axis {name!r}: {value!r} is not one of {sorted(_TEMPLATES)}", code="axis_rule")
        return AxisResult(patches=tuple(
            AxisPatch(document=ECG_PROPERTIES, key_path=_ECG + key_path, value=item, value_kind=kind)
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


#: The eikonal model reads no dimension key, so the dimension axis sets the mesh step's `-dict` argument and links the
#: 3D-only ECG in or out.
AXES = (
    dimension_axis(
        "dimension", mesh_step_id="mesh",
        note="The ECG runs in 3D only: electroProperties links to electroProperties.eikonalECG in 3D and to noECG otherwise.",
    ),
    number_cells_axis("numberCells"),
    tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
    gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
    template_axis("template"),
    variant_axis(
        "electrodes", variants=("five", "all"),
        description=(
            "The ECG electrodes (Allrun -electrodes), ecgProperties.<electrodes>: five, the case's default, E1-E5; "
            "all, E1-E5 and R1-R156."
        ),
    ),
    variant_axis(
        "conductivity", variants=("rotated", "axis"),
        description=(
            "The conductivity tensor (Allrun -conductivity), myocardiumProperties.<conductivity>: rotated, the case's "
            "default, the full tensor; axis, its diagonal."
        ),
    ),
)

#: The ECG and its files run in 3D only (the `dimension` axis links the ECG out below it), so the predictor names
#: them from the resolved case rather than the step.
_SOLVE_OUTPUTS = (*with_default_values(*EIKONAL_FILES), "postProcessing/manufacturedEikonalActivationTime.dat")

# The native Allrun meshes with `blockMesh -dict system/blockMeshDict.3D`.
_MESH_STEP = block_mesh_step(
    BLOCK_MESH_DICT_DOCUMENTS + ("system/controlDict",), default_dict="system/blockMeshDict.3D",
)
_SOLVE_STEP = solve_step(_SOLVE_OUTPUTS, reads=EIKONAL_FILES, consumes=("0/activationTime",))
_WRITE_CELL_CENTRES_STEP = WorkflowStep(
    step_id="writeCellCentres",
    command=("postProcess", "-func", "writeCellCentres", "-latestTime"),
    # No `produces`: its output lands in a time directory, which cannot be
    # declared (`WorkflowStep` refuses `{`/`}`, and there is no other literal
    # path for a time-varying instance), and staging drops it regardless.
)

#: The ``dimension`` axis links the ECG out below 3D, so the signature reads the case as it stands.
SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "eikonal",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedEikonalVerifier",
        electro_slot(ECG_PROPERTIES, "ECG.ecgSolver"): "eikonalECG",
        electro_slot(ECG_PROPERTIES, "ECG.verificationModel.type"): "manufacturedEikonalECGVerifier",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="manufacturedEikonalECG",
    variant_links=lambda stated: {
        **variant(MYOCARDIUM_PROPERTIES, stated.get("conductivity", "rotated")),
        **variant(ELECTRO_PROPERTIES, "eikonalECG" if stated.get("dimension", "3D") == "3D" else "noECG"),
        **variant(ECG_PROPERTIES, stated.get("electrodes", "five")),
    },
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


_SHELL_VERIFIER = ("verificationModel",)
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
            "The equation relaxation of activationTime, a positive number or none, as text: \"0.5\" (Allrun -relaxation): system/fvSolution "
            "relaxationFactors.equations.\"activationTime.*\"; none removes the relaxationFactors block."
        ),
    )


def c0_axis(name: str) -> AxisContract:
    """``Allrun -c0``: the eikonal ``c0``, written with the dimensions the case gives it."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        written = case_value(staged_case_root, MYOCARDIUM_PROPERTIES, ("c0",))
        dimensions = getattr(written, "dimensions", None)
        if dimensions is None:
            raise TutorialRecordError(f"c0 axis {name!r}: {MYOCARDIUM_PROPERTIES} holds no dimensioned c0", code="axis_rule")
        return AxisResult(patches=(AxisPatch(
            document=MYOCARDIUM_PROPERTIES, key_path=("c0",),
            value={"value": value, "dimensions": list(dimensions)}, value_kind="dimensioned_scalar",
        ),))

    return AxisContract(
        name=name, value_kind="scalar", unit=None, exclusive_minimum=0, resolve=resolve,
        description="The eikonal c0 (Allrun -c0): myocardiumProperties' c0, with the dimensions the case gives it.",
    )


def fibre_angles_axis(name: str) -> AxisContract:
    """``Allrun -fibreAngles "a b"``: the verifier's fibre angle at the inner wall and its rotation across the wall, in
    degrees, with the third angle the Allrun writes: 0."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if len(value) != 2:
            raise TutorialRecordError(f"fibreAngles axis {name!r}: takes two angles, not {len(value)}", code="axis_rule")
        return AxisResult(patches=(AxisPatch(
            document=MYOCARDIUM_PROPERTIES, key_path=_SHELL_VERIFIER + ("fibreAngles",), value=[*value, 0],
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
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "eikonal",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedShellEikonalVerifier",
    },
    regression=True,
)

SHELL_RECORD = TutorialRecord(
    name="manufacturedEikonalShell",
    variant_links=lambda stated: variant(ELECTRO_PROPERTIES, "eikonalECG" if stated.get("ecg") else "noECG"),
    native_case_relpath="manufacturedSolutions/eikonal/sphericalShell",
    signature=SHELL_SIGNATURE,
    axes=(
        shell_number_cells_axis("numberCells"),
        tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
        gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
        wall_gradient_axis("wallGradient"),
        key_axis(
            "formulation", MYOCARDIUM_PROPERTIES, ("eikonalAdvectionDiffusionApproach",),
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
            "exactStart", MYOCARDIUM_PROPERTIES, _SHELL_VERIFIER + ("initialiseExact",),
            "Start the iteration from the exact field outside the pinned cells (Allrun -exactStart): the verifier's "
            "initialiseExact.",
            kind="boolean",
        ),
        c0_axis("c0"),
        key_axis(
            "conormalStabilisation", MYOCARDIUM_PROPERTIES, ("eikonalConormalStabilisation",),
            "The conormal magnitude as the implicit diffusion coefficient (Allrun -conormalStabilisation): "
            "eikonalConormalStabilisation.",
            kind="boolean",
        ),
        relaxation_axis("relaxation"),
        key_axis(
            "eigenvalues", MYOCARDIUM_PROPERTIES, _SHELL_VERIFIER + ("conductivityEigenvalues",),
            "The conductivity eigenvalues in place of the default tensor (Allrun -eigenvalues): the verifier's "
            "conductivityEigenvalues. Not with ecg.",
            kind="vector3",
        ),
        fibre_angles_axis("fibreAngles"),
        key_axis(
            "pinnedRadius", MYOCARDIUM_PROPERTIES, _SHELL_VERIFIER + ("pinnedRadius",),
            "The radius of the ball of pinned cells around the stimulus point (Allrun -pinnedRadius): the verifier's "
            "pinnedRadius.",
            kind="scalar", exclusive_minimum=0,
        ),
        ecg_axis("ecg", with_ecg="eikonalECG"),
        template_axis("template", sine_extras=_SHELL_SINE_QUADRATURE),
    ),
    derivations=(verifier_n(MYOCARDIUM_PROPERTIES), SHELL_ALLRUN_RULES),
    workflow_steps=(
        *mesh_steps("myocardium"),
        set_manufactured_fields_step("0/Conductivity", reads=EIKONAL_FILES),
        solve_step(
            (*with_default_values(*EIKONAL_FILES), "postProcessing/*_cells.dat"), reads=EIKONAL_FILES,
            consumes=("0/activationTime",),
        ),
    ),
    workflow_variants=variants("solve"),
    variant_selector="mesh",
    default_variant="hex",
)
