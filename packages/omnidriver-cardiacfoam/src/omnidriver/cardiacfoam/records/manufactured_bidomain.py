"""``manufacturedBidomain``, the bidomain manufactured-solution record on the box, and ``manufacturedBidomainShell``,
the same solver on a sealed spherical shell. Hex and tet routes."""

from __future__ import annotations

from omnidriver.core.tutorial_records import CaseSignature, TutorialRecord

from .case_outputs import (
    ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES, REACTION_DIFFUSION_FILES, electro_slot,
    with_default_values,
)
from .manufactured_shell_axes import (
    FV_SOLUTION, key_axis, mesh_steps, shell_number_cells_axis, time_axes, time_controls, variants, verifier_n,
    wall_gradient_axis,
)
from .manufactured_solution_axes import (
    BLOCK_MESH_DICT_DOCUMENTS, TET_IS_3D_ONLY, allrun_time_controls, dimension_axis, gmsh_seed_axis, number_cells_axis,
    tet_number_cells_axis,
)
from .routes import (
    block_mesh_step, gmsh_route, redistribute_restart_state_step, set_manufactured_fields_step, solve_step,
)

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

# `blockMesh` writes the five `polyMesh` files; `gmshToFoam` adds the zone and
# set files for the template's single Physical Volume. The solve writes exactly
# one `<dim>_<N>_cells.dat`, whose name the verifier derives from the resolved
# mesh, so it is declared as a glob.
AXES = (
    dimension_axis("dimension", mesh_step_id="mesh", dimension_keys=((IONIC_PROPERTIES, ("dimension",)),)),
    number_cells_axis("numberCells"),
    tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
    gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
)

#: The dimension is no part of the signature: the ``dimension`` axis switches it.
SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "bidomain",
        electro_slot(IONIC_PROPERTIES, "ionicModel"): "bidomainFDAManufactured",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedFDABidomainVerifier",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="manufacturedBidomain",
    native_case_relpath="manufacturedSolutions/bidomain/cube",
    signature=SIGNATURE,
    axes=AXES,
    derivations=(allrun_time_controls(_ALLRUN_STEP_AT_TEN), TET_IS_3D_ONLY),
    workflow_steps=(
        block_mesh_step(
            BLOCK_MESH_DICT_DOCUMENTS + ("system/controlDict",), default_dict=_MESH_DICT_DEFAULT,
        ),
        *gmsh_route(_TET_TEMPLATE, _TET_MESH, "internal", allrun_n=_ALLRUN_N, allrun_seed=_ALLRUN_SEED),
        solve_step((*with_default_values(*REACTION_DIFFUSION_FILES), "postProcessing/*_cells.dat")),
        redistribute_restart_state_step(),
    ),
    workflow_variants={
        "hex": ("mesh", "checkMesh", "solve", "redistributeRestartState"),
        "tet": ("gmsh", "gmshToFoam", "checkMesh", "solve", "redistributeRestartState"),
    },
    variant_selector="mesh",
    default_variant="hex",
)


SHELL_SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "bidomain",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedShellBidomainVerifier",
    },
    regression=True,
)

SHELL_RECORD = TutorialRecord(
    name="manufacturedBidomainShell",
    native_case_relpath="manufacturedSolutions/bidomain/sphericalShell",
    signature=SHELL_SIGNATURE,
    axes=(
        shell_number_cells_axis("numberCells"),
        tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
        gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
        wall_gradient_axis("wallGradient"),
        *time_axes(),
        key_axis(
            "phiTolerance", FV_SOLUTION, ("solvers", '"phiE|phiEFinal"', "tolerance"),
            "Absolute tolerance of the phiE solve (Allrun -phiTolerance): system/fvSolution's phiE solver tolerance.",
            kind="scalar", exclusive_minimum=0,
        ),
    ),
    derivations=(time_controls(), verifier_n(MYOCARDIUM_PROPERTIES)),
    workflow_steps=(
        *mesh_steps("myocardium"),
        set_manufactured_fields_step("0", "0/ConductivityIntracellular", "0/ConductivityExtracellular"),
        solve_step((*with_default_values(*REACTION_DIFFUSION_FILES), "postProcessing/*_cells.dat")),
    ),
    workflow_variants=variants("solve"),
    variant_selector="mesh",
    default_variant="hex",
)
