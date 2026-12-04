"""``niederer2011``, the Niederer et al. (2011) N-version slab benchmark, run with ``monodomainSolver``.
Native case: ``benchmarks/NiedererEtAl2011verification/monodomain``; a hex (blockMesh) and a tet (gmsh) route."""

from __future__ import annotations

from typing import Any

from omnidriver.core.tutorial_records import (
    AxisContract, AxisResult, CaseSignature, ProducedPath, TutorialRecord, WorkflowStep,
)
from omnidriver.openfoam.axes import block_mesh_resolution_axis
from omnidriver.openfoam.case_planning import cell_counts_from_dx

from ..activation_probes import ACTIVATION_PROBES_FORMAT
from .case_outputs import WITH_DEFAULT_VALUES, electro_slot
from .manufactured_solution_axes import GMSH_LC_KEY
from .routes import block_mesh_step, gmsh_route, redistribute_restart_state_step, solve_step

_PHYSICS_DOCUMENT = "constant/physicsProperties"
_BLOCK_MESH_DICT_DOCUMENT = "system/blockMeshDict"
_TET_GEO_TEMPLATE_RELPATH = "setup/studies/tetConvergence/slab.geo.template"
_TET_MSH_RELPATH = "slab.msh"
#: The native case's `probes` function (`system/Niedererpoints`) and the file
#: it writes last. `postProcess -latestTime` numbers its own instance from the
#: case's `startTime`, so the directory is `0`, not the evaluated time. Each
#: probe path is declared on the step that writes it last, since staging
#: excludes a step's own `produces` from the next step's input.
_POINTS_FUNCTION = "Niedererpoints"
POINTS_PATH = "postProcessing/Niedererpoints/0/activationTime"

DX_AXIS_NAME = "dx"
TET_DX_AXIS_NAME = "tetDx"

MESH_SELECTOR_NAME = "mesh"
HEX_VARIANT = "hex"
TET_VARIANT = "tet"

def _hex_cell_counts_from_dx(
    dx_m: Any, current: tuple[int, int, int],
    extents: tuple[float, float, float] | None,
) -> tuple[int, int, int]:
    """``dx`` (metres) to the slab's hex cell counts, over the extent read live from ``blockMeshDict``."""
    del current
    if extents is None:
        raise ValueError(
            f"dx-axis {DX_AXIS_NAME!r}: {_BLOCK_MESH_DICT_DOCUMENT!r} has no "
            "parseable vertices/scale to read a physical extent from"
        )
    return cell_counts_from_dx(float(dx_m), extents)


def _tet_dx_axis(name: str) -> AxisContract:
    """The tet route's axis: ``-setnumber lc <dx>`` on the ``gmsh`` step, in metres, with no template rendering."""

    def resolve(value: Any, staged_case_root) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        return AxisResult(command_arguments={"gmsh": GMSH_LC_KEY + (str(float(value)),)})

    return AxisContract(
        name=name, value_kind="scalar", unit="m", exclusive_minimum=0, resolve=resolve,
        description=(
            f"The tet route's mesh size: the characteristic length lc of {_TET_GEO_TEMPLATE_RELPATH} "
            "(-setnumber lc on the gmsh step); unset, the template's default 0.0005 applies."
        ),
    )


#: This record's own axes (``TutorialRecord.axes``).
AXES = (
    block_mesh_resolution_axis(
        DX_AXIS_NAME,
        documents=(_BLOCK_MESH_DICT_DOCUMENT,),
        resolution=_hex_cell_counts_from_dx,
        unit="m",
        description=(
            "The hex route's isotropic cell size: each blockMesh cell count is the slab's extent along that "
            "direction (system/blockMeshDict's vertices times its scale) over dx, which must divide it evenly."
        ),
        expected_blocks=1,
        value_kind="scalar",
        exclusive_minimum=0,
    ),
    _tet_dx_axis(TET_DX_AXIS_NAME),
)

#: The gmsh step passes no default `-setnumber lc`: with no `tetDx`, gmsh
#: uses `slab.geo.template`'s own `DefineConstant` default.

#: The benchmark has one case per solver; this record runs the monodomain one.
SIGNATURE = CaseSignature(
    selections={
        electro_slot("myocardiumSolver"): "monodomainSolver",
        electro_slot("monodomainSolverCoeffs.ionicModel"): "TNNPcompactBatched",
        electro_slot("monodomainSolverCoeffs.batchedIntegrator"): "rushLarsen",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="niederer2011",
    native_case_relpath="benchmarks/NiedererEtAl2011verification/monodomain",
    signature=SIGNATURE,
    axes=AXES,
    variant_selector=MESH_SELECTOR_NAME,
    default_variant=HEX_VARIANT,
    workflow_variants={
        HEX_VARIANT: ("mesh", "solve", "redistributeRestartState", "samplePoints", "sampleLines"),
        TET_VARIANT: (
            "gmsh", "gmshToFoam", "checkMesh", "solve", "redistributeRestartState", "samplePoints", "sampleLines",
        ),
    },
    workflow_steps=(
        block_mesh_step((_BLOCK_MESH_DICT_DOCUMENT,)),
        # The tet route has no native Allrun; it is declared from slab.geo.template.
        *gmsh_route(_TET_GEO_TEMPLATE_RELPATH, _TET_MSH_RELPATH, "internal"),
        # electroModel::end() writes electroProperties.withDefaultValues for this solver.
        solve_step((WITH_DEFAULT_VALUES,), consumes=("system/Niedererpoints", "system/Niedererlines")),
        redistribute_restart_state_step(),
        WorkflowStep(
            step_id="samplePoints",
            command=("postProcess", "-func", _POINTS_FUNCTION, "-latestTime"),
            produces=(ProducedPath(POINTS_PATH, format=ACTIVATION_PROBES_FORMAT),),
        ),
        WorkflowStep(
            step_id="sampleLines",
            command=("postProcess", "-func", "Niedererlines", "-latestTime"),
            produces=("postProcessing/Niedererlines/0/activationTime",),
        ),
    ),
)
