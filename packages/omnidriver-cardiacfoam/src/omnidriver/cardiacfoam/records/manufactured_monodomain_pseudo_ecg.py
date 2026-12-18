"""``manufacturedMonodomainPseudoECG``, the monodomain manufactured-solution record with pseudo-ECG output, and
``manufacturedMonodomainShell``, the same solver on a sealed spherical shell. Hex and tet routes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, TutorialRecord, TutorialRecordError,
)

from .case_outputs import (
    ECG_PROPERTIES, ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES, REACTION_DIFFUSION_FILES,
    electro_slot, with_default_values,
)
from .manufactured_shell_axes import (
    ecg_axis, mesh_steps, shell_number_cells_axis, time_axes, time_controls, variants, verifier_n, wall_gradient_axis,
)
from .manufactured_solution_axes import (
    BLOCK_MESH_DICT_DOCUMENTS, TET_IS_3D_ONLY, allrun_time_controls, dimension_axis, gmsh_seed_axis, number_cells_axis,
    tet_number_cells_axis,
)
from .variant_axis import variant
from .routes import (
    block_mesh_step, gmsh_route, redistribute_restart_state_step, set_manufactured_fields_step, solve_step,
)

#: The pseudo-ECG verifier of the case's one ECG domain.
_ECG_VERIFICATION_MODEL = ("ECG", "verificationModel")

_TET_TEMPLATE = "box.geo.template"
_TET_MESH = "box.msh"

#: ``Allrun`` meshes the hex box with ``blockMesh -dict system/blockMeshDict.<dim>D``, 3D by default.
_MESH_DICT_DEFAULT = "system/blockMeshDict.3D"
#: The N ``Allrun`` meshes at when given no ``-N``, hex and tet alike.
_ALLRUN_N = 20
#: The seed ``Allrun -mesh tet`` passes gmsh when given no ``-seed``.
_ALLRUN_SEED = 1

#: The time step the native Allrun takes at N = 10; it scales it with the cell size squared.
_ALLRUN_STEP_AT_TEN = 0.00892857

#: ``Allrun -field``: each manufactured field's tissue verifier, and whether the pseudo-ECG reference is the anisotropic
#: one; the field's conductivity and verifier are the case's myocardiumProperties.<field>.
_FIELDS: dict[str, tuple[str, bool]] = {
    "anisotropic": ("manufacturedAnisotropicMonodomainVerifier", True),
    "fda": ("manufacturedFDAMonodomainVerifier", False),
}


def field_axis(name: str) -> AxisContract:
    """``Allrun -field``: the ``myocardiumProperties.<field>`` the record links (its conductivity and tissue verifier);
    the axis sets the pseudo-ECG reference to match, as the Allrun's ``local/ecgVerification`` does. The anisotropic field is 3D
    only; a plan at another dimension is refused by the case rules, as the Allrun refuses."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value not in _FIELDS:
            raise TutorialRecordError(f"field axis {name!r}: {value!r} is not one of {sorted(_FIELDS)}", code="axis_rule")
        return AxisResult(patches=(AxisPatch(
            document=ECG_PROPERTIES, key_path=_ECG_VERIFICATION_MODEL + ("anisotropic",),
            value=_FIELDS[value][1], value_kind="boolean",
        ),))

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The manufactured field, one of {sorted(_FIELDS)} (Allrun -field): myocardiumProperties.<field>, its "
            "conductivity and tissue verifier, and the pseudo-ECG's anisotropic switch. anisotropic is the rotated "
            "sin^2 field, 3D only; fda is the FDA cosine field with the diagonal conductivity."
        ),
    )


AXES = (
    field_axis("field"),
    dimension_axis(
        "dimension", mesh_step_id="mesh", dimension_keys=((IONIC_PROPERTIES, ("dimension",)),),
        note="The ECG runs in 3D only: electroProperties links to electroProperties.pseudoECG in 3D and to noECG otherwise.",
    ),
    number_cells_axis("numberCells"),
    tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
    gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
)

#: The ECG and its files run in 3D only (the `dimension` axis links the ECG out below it), so the predictor names them
#: from the resolved case rather than the step.
_SOLVE_OUTPUTS = (*with_default_values(*REACTION_DIFFUSION_FILES), "postProcessing/*_cells.dat")


#: The tissue verifier is either field's, since the ``field`` axis switches it; the dimension is no part of the
#: signature, since the ``dimension`` axis switches it.
SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "monodomain",
        electro_slot(IONIC_PROPERTIES, "ionicModel"): "monodomainFDAManufactured",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): tuple(verifier for verifier, _ in _FIELDS.values()),
        electro_slot(ECG_PROPERTIES, "ECG.ecgSolver"): "pseudoECG",
        electro_slot(ECG_PROPERTIES, "ECG.verificationModel.type"): "manufacturedPseudoECGVerifier",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="manufacturedMonodomainPseudoECG",
    variant_links=lambda stated: {
        **variant(MYOCARDIUM_PROPERTIES, stated.get("field", "anisotropic")),
        **variant(ELECTRO_PROPERTIES, "pseudoECG" if stated.get("dimension", "3D") == "3D" else "noECG"),
    },
    native_case_relpath="manufacturedSolutions/monodomain/cube",
    signature=SIGNATURE,
    axes=AXES,
    derivations=(allrun_time_controls(_ALLRUN_STEP_AT_TEN), TET_IS_3D_ONLY),
    workflow_steps=(
        block_mesh_step(
            BLOCK_MESH_DICT_DOCUMENTS + ("system/controlDict",), default_dict=_MESH_DICT_DEFAULT,
        ),
        *gmsh_route(_TET_TEMPLATE, _TET_MESH, "internal", allrun_n=_ALLRUN_N, allrun_seed=_ALLRUN_SEED),
        solve_step(_SOLVE_OUTPUTS),
        redistribute_restart_state_step(),
    ),
    workflow_variants={
        "hex": ("mesh", "checkMesh", "solve", "redistributeRestartState"),
        "tet": ("gmsh", "gmshToFoam", "checkMesh", "solve", "redistributeRestartState"),
    },
    variant_selector="mesh",
    default_variant="hex",
)


#: The ECG is no part of the signature: the shell's default electroProperties declares none, and only the ``ecg`` axis
#: links in the one that does.
SHELL_SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "monodomain",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedShellMonodomainVerifier",
        # The coupled 1D-3D shell holds the same tissue verifier and a conduction network.
        electro_slot(ELECTRO_PROPERTIES, "conductionSystem"): False,
    },
    regression=True,
)

SHELL_RECORD = TutorialRecord(
    name="manufacturedMonodomainShell",
    variant_links=lambda stated: variant(ELECTRO_PROPERTIES, "pseudoECG" if stated.get("ecg") else "noECG"),
    native_case_relpath="manufacturedSolutions/monodomain/sphericalShell",
    signature=SHELL_SIGNATURE,
    axes=(
        shell_number_cells_axis("numberCells"),
        tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
        gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
        wall_gradient_axis("wallGradient"),
        *time_axes(),
        ecg_axis("ecg", with_ecg="pseudoECG"),
    ),
    derivations=(time_controls(), verifier_n(MYOCARDIUM_PROPERTIES)),
    workflow_steps=(
        *mesh_steps("myocardium"),
        set_manufactured_fields_step("0", "0/Conductivity"),
        solve_step(_SOLVE_OUTPUTS),
    ),
    workflow_variants=variants("solve"),
    variant_selector="mesh",
    default_variant="hex",
)
