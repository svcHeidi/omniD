"""``manufacturedEikonalECG``, the eikonal activation-time and template ECG manufactured-solution record (hex, tet and
the tet route with the error field), and ``manufacturedEikonalShell``, the same solver on a sealed spherical shell."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from .allrun import allrun_record
from .case_outputs import (
    ECG_PROPERTIES, EIKONAL_FILES, ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES, electro_slot, with_default_values,
)
from .manufactured_solution_axes import (
    BLOCK_MESH_DICT_DOCUMENTS, dimension_axis, gmsh_seed_axis, number_cells_axis, tet_number_cells_axis,
)
from .routes import block_mesh_step, gmsh_route, solve_step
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


SHELL_SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "eikonal",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedShellEikonalVerifier",
    },
    regression=True,
)

SHELL_RECORD = allrun_record(
    "manufacturedEikonalShell", "manufacturedSolutions/eikonal/sphericalShell",
    signature=SHELL_SIGNATURE,
    options=(
        ("mesh", "-mesh", "enum"),
        ("numberCells", "-N", "integer"),
        ("seed", "-seed", "integer"),
        ("wallGradient", "-wallGradient", "enum"),
        ("formulation", "-formulation", "enum"),
        ("iterations", "-iterations", "integer"),
        ("exactStart", "-exactStart", "boolean"),
        ("c0", "-c0", "scalar"),
        ("conormalStabilisation", "-conormalStabilisation", "boolean"),
        ("nonlinearSolver", "-nonlinearSolver", "enum"),
        ("relaxation", "-relaxation", "string"),
        ("eigenvalues", "-eigenvalues", "vector3"),
        ("fibreAngles", "-fibreAngles", "scalar_list"),
        ("pinnedRadius", "-pinnedRadius", "scalar"),
        ("ecg", "-ecg", "boolean"),
        ("template", "-template", "enum"),
    ),
    produces=("postProcessing/*_cells.dat",),
)
