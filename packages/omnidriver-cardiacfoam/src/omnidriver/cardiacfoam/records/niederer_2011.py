"""The Niederer et al. (2011) N-version slab benchmark: ``niederer2011`` runs it with ``monodomainSolver`` on a hex
(blockMesh) and a tet (gmsh) route, ``niederer2011Bidomain`` with ``bidomainSolver`` on the hex route."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, ProducedPath, TutorialRecord, TutorialRecordError,
    WorkflowStep,
)
from omnidriver.openfoam.axes import block_mesh_resolution_axis
from omnidriver.openfoam.case_planning import cell_counts_from_dx, read_hex_block_extent_m

from ..activation_probes import ACTIVATION_PROBES_FORMAT
from .case_outputs import ELECTRO_PROPERTIES, WITH_DEFAULT_VALUES, electro_slot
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

_SOLVE = solve_step((WITH_DEFAULT_VALUES,), consumes=("system/Niedererpoints", "system/Niedererlines"))
_SAMPLE_POINTS = WorkflowStep(
    step_id="samplePoints",
    command=("postProcess", "-func", _POINTS_FUNCTION, "-latestTime"),
    produces=(ProducedPath(POINTS_PATH, format=ACTIVATION_PROBES_FORMAT),),
)
_SAMPLE_LINES = WorkflowStep(
    step_id="sampleLines",
    command=("postProcess", "-func", "Niedererlines", "-latestTime"),
    produces=("postProcessing/Niedererlines/0/activationTime",),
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
        _SOLVE,
        redistribute_restart_state_step(),
        _SAMPLE_POINTS,
        _SAMPLE_LINES,
    ),
)


_CONTROL_DICT_DOCUMENT = "system/controlDict"
_BIDOMAIN = "bidomainSolverCoeffs"
#: ``Allrun -conductivity published``: Niederer et al. (2011)'s sigma_i and sigma_e, S/m. equal is the case's own.
_PUBLISHED_CONDUCTIVITIES = {
    "conductivityIntracellular": [0.17, 0.0, 0.0, 0.019, 0.0, 0.019],
    "conductivityExtracellular": [0.62, 0.0, 0.0, 0.24, 0.0, 0.24],
}
_CONDUCTIVITY_DIMENSIONS = [-1, -3, 3, 0, 0, 2, 0]
_CONDUCTIVITY_SETS = ("equal", "published")


def _bidomain_dx_axis(name: str) -> AxisContract:
    """``Allrun -dx``: the case variables ``_nx _ny _nz`` the blockMeshDict's one block counts its cells by."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        extents = read_hex_block_extent_m(Path(staged_case_root) / _BLOCK_MESH_DICT_DOCUMENT)
        if extents is None:
            raise TutorialRecordError(f"dx axis {name!r}: {_BLOCK_MESH_DICT_DOCUMENT} has no vertices to read the slab from", code="axis_rule")
        try:
            counts = cell_counts_from_dx(float(value), extents)
        except ValueError as exc:
            raise TutorialRecordError(f"dx axis {name!r}: {exc}", code="axis_rule") from exc
        return AxisResult(patches=tuple(
            AxisPatch(document=_BLOCK_MESH_DICT_DOCUMENT, key_path=(key,), value=count, value_kind="integer")
            for key, count in zip(("_nx", "_ny", "_nz"), counts, strict=True)
        ))

    return AxisContract(
        name=name, value_kind="scalar", unit="m", exclusive_minimum=0, resolve=resolve,
        description=(
            "Isotropic cell size (Allrun -dx): system/blockMeshDict's _nx, _ny and _nz are the slab's extent along each "
            "direction over dx, which must divide it evenly."
        ),
    )


def _control_dict_axis(name: str, keys: tuple[str, ...], description: str) -> AxisContract:
    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        return AxisResult(patches=tuple(
            AxisPatch(document=_CONTROL_DICT_DOCUMENT, key_path=(key,), value=value, value_kind="scalar") for key in keys
        ))

    return AxisContract(name=name, value_kind="scalar", unit="s", exclusive_minimum=0, resolve=resolve, description=description)


def _bidomain_conductivity_axis(name: str) -> AxisContract:
    """``Allrun -conductivity``: equal, the case's own tensors, or published."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value not in _CONDUCTIVITY_SETS:
            raise TutorialRecordError(f"conductivity axis {name!r}: {value!r} is not one of {list(_CONDUCTIVITY_SETS)}", code="axis_rule")
        if value == "equal":
            return AxisResult()
        return AxisResult(patches=tuple(
            AxisPatch(
                document=ELECTRO_PROPERTIES, key_path=(_BIDOMAIN, key),
                value={"value": tensor, "dimensions": _CONDUCTIVITY_DIMENSIONS}, value_kind="dimensioned_tensor",
            )
            for key, tensor in _PUBLISHED_CONDUCTIVITIES.items()
        ))

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The conductivity set, one of {list(_CONDUCTIVITY_SETS)} (Allrun -conductivity). equal, the case's own: "
            "intracellular and extracellular tensors with one anisotropy ratio, whose harmonic combination is the "
            "monodomain benchmark's tensor. published: Niederer et al. (2011)'s sigma_i (0.17, 0.019) and sigma_e "
            "(0.62, 0.24) S/m."
        ),
    )


BIDOMAIN_SIGNATURE = CaseSignature(
    selections={
        electro_slot("myocardiumSolver"): "bidomainSolver",
        electro_slot("bidomainSolverCoeffs.ionicModel"): "TNNPcompactBatched",
    },
    regression=True,
)

BIDOMAIN_RECORD = TutorialRecord(
    name="niederer2011Bidomain",
    native_case_relpath="benchmarks/NiedererEtAl2011verification/bidomain",
    signature=BIDOMAIN_SIGNATURE,
    axes=(
        _bidomain_dx_axis(DX_AXIS_NAME),
        _control_dict_axis("dt", ("deltaT",), "Time step (Allrun -dt): system/controlDict's deltaT."),
        _control_dict_axis(
            "endTime", ("endTime", "writeInterval"),
            "End time (Allrun -endTime): system/controlDict's endTime, and its writeInterval, so the run writes once.",
        ),
        _bidomain_conductivity_axis("conductivity"),
    ),
    workflow_steps=(
        block_mesh_step((_BLOCK_MESH_DICT_DOCUMENT,)),
        _SOLVE,
        redistribute_restart_state_step(),
        _SAMPLE_POINTS,
        _SAMPLE_LINES,
    ),
)
