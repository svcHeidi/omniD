"""``manufacturedBathBidomain``, the FDA bidomain-with-bath manufactured-solution record, and
``manufacturedBathBidomainShell``, the bidomain heart shell coupled to a bath ball and an outer bath.
Hex and tet routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from .allrun import allrun_record
from .case_outputs import (
    ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES, REACTION_DIFFUSION_FILES, TORSO_PROPERTIES,
    electro_slot, with_default_values,
)
from .manufactured_solution_axes import (
    BLOCK_MESH_DICT_DOCUMENTS, TET_IS_3D_ONLY, allrun_time_controls, dimension_axis, gmsh_seed_axis, number_cells_axis, tet_number_cells_axis,
)
from .variant_axis import variant
from .routes import block_mesh_step, gmsh_route, redistribute_restart_state_step, solve_step

_TET_TEMPLATE = "three_domain_box.geo.template"
_TET_MESH = "three_domain_box.msh"
#: The N ``Allrun`` meshes at when given no ``-N``, hex and tet alike.
_ALLRUN_N = 20
#: The seed ``Allrun -mesh tet`` passes gmsh when given no ``-seed``.
_ALLRUN_SEED = 1

#: The time step the native Allrun takes at N = 10; it scales it with the cell size squared.
_ALLRUN_STEP_AT_TEN = 0.00892857

#: The files a bath run reads, and what its ``electroDictionaries::write`` leaves.
_READS = (*REACTION_DIFFUSION_FILES, TORSO_PROPERTIES)


def _torso_variant_axis(
    name: str, verifier_key: str, variants: tuple[str, ...], description: str,
) -> AxisContract:
    """The ``Allrun`` option naming the ``torsoProperties.<value>`` the record links; the axis writes the value to
    the verifier's ``verifier_key``, the boundary the verifier's reference assumes."""
    menu = {"menu": list(variants)}

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value not in variants:
            raise TutorialRecordError(f"{name} axis: {value!r} is not one of {list(variants)}", code="axis_rule", rule=menu)
        return AxisResult(patches=(AxisPatch(
            document=MYOCARDIUM_PROPERTIES, key_path=("verificationModel", verifier_key), value=value,
            value_kind="enum",
        ),))

    return AxisContract(name=name, value_kind="word", unit=None, resolve=resolve, description=description)


# Each `blockMeshDict.<dim>` has three hex blocks (left bath, myocardium, right bath).
AXES = (
    dimension_axis("dimension", mesh_step_id="mesh", dimension_keys=((IONIC_PROPERTIES, ("dimension",)),)),
    _torso_variant_axis(
        "variant", "fdaBathVariant", ("groundElectrode", "electrodePair"),
        "The bath boundary, one of ['groundElectrode', 'electrodePair'] (Allrun -variant): torsoProperties."
        "<variant> and the verifier's fdaBathVariant. groundElectrode, the case's default: phiE = 0 on xMin, current "
        "alpha on xMax; electrodePair: currents -alpha on xMin and alpha on xMax, phiE pinned at phiERefPoint.",
    ),
    number_cells_axis("numberCells"),
    tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
    gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
)

#: The bath variant and the dimension are the axes', so neither is in the signature.
SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(ELECTRO_PROPERTIES, "torsoCoupling"): "bath",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "bidomain",
        electro_slot(IONIC_PROPERTIES, "ionicModel"): "bathBidomainFDAManufactured",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedFDABathBidomainVerifier",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="manufacturedBathBidomain",
    variant_links=lambda stated: variant(TORSO_PROPERTIES, stated.get("variant", "groundElectrode")),
    native_case_relpath="manufacturedSolutions/bathBidomain/slab",
    signature=SIGNATURE,
    axes=AXES,
    derivations=(allrun_time_controls(_ALLRUN_STEP_AT_TEN), TET_IS_3D_ONLY),
    workflow_steps=(
        # A file an earlier step writes is that step's `produces`, not a
        # `consumes`: it does not exist when the case is planned.
        # The native Allrun's default dimension is 3D, which the case's own
        # `dimension "3D"` states.
        block_mesh_step(
            BLOCK_MESH_DICT_DOCUMENTS + ("system/controlDict",), default_dict="system/blockMeshDict.3D",
        ),
        *gmsh_route(_TET_TEMPLATE, _TET_MESH, "myocardium", "bath", allrun_n=_ALLRUN_N, allrun_seed=_ALLRUN_SEED),
        WorkflowStep(
            # The cellZones file and the four sets topoSetDict names. Both
            # routes run it, as the native Allrun does: on the tet mesh it
            # rebuilds the zones the template's Physical Volumes named.
            step_id="topoSet", command=("topoSet",),
            consumes=("system/topoSetDict",),
            produces=(
                "constant/polyMesh/cellZones",
                "constant/polyMesh/sets/bath",
                "constant/polyMesh/sets/bathCells",
                "constant/polyMesh/sets/myocardium",
                "constant/polyMesh/sets/myocardiumCells",
            ),
        ),
        WorkflowStep(
            # The one field it writes, and the `0/` it creates to hold it
            # (the native case has no `0/`).
            step_id="setConductivity", command=("setTorsoOrganConductivityField",),
            consumes=("system/setTorsoOrganConductivityFieldDict",),
            produces=("0", "0/bodyAndOrgansConductivity"),
        ),
        # The verifier's `<dim>_<N>_cells.dat`, whose N the verifier derives
        # from the resolved mesh (`3D_17_cells.dat` at tet lc=0.1).
        solve_step((*with_default_values(*_READS), "postProcessing/*_cells.dat"), reads=_READS),
        redistribute_restart_state_step(),
        # The interface diagnostics of the solved field, then of the
        # manufactured field in its place, each with the per-face errors.
        WorkflowStep(
            step_id="interfaceMetrics",
            command=("bathBidomainInterfaceMetrics", "-latestTime", "-writeFaceErrors"),
            produces=("postProcessing/bathBidomainInterfaceMetrics.csv", "postProcessing/bathBidomainFaceErrors.csv"),
        ),
        WorkflowStep(
            step_id="interfaceMetricsExact",
            command=("bathBidomainInterfaceMetrics", "-latestTime", "-exactFields", "-writeFaceErrors"),
            produces=(
                "postProcessing/bathBidomainInterfaceMetricsExactField.csv",
                "postProcessing/bathBidomainFaceErrorsExactField.csv",
            ),
        ),
    ),
    workflow_variants={
        "hex": (
            "mesh", "checkMesh", "topoSet", "setConductivity", "solve", "redistributeRestartState",
            "interfaceMetrics", "interfaceMetricsExact",
        ),
        "tet": (
            "gmsh", "gmshToFoam", "checkMesh", "topoSet", "setConductivity", "solve", "redistributeRestartState",
            "interfaceMetrics", "interfaceMetricsExact",
        ),
    },
    variant_selector="mesh",
    default_variant="hex",
)


SHELL_SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(ELECTRO_PROPERTIES, "torsoCoupling"): "bath",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "bidomain",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedShellBathBidomainVerifier",
    },
    regression=True,
)

SHELL_RECORD = allrun_record(
    "manufacturedBathBidomainShell", "manufacturedSolutions/bathBidomain/sphericalShell",
    signature=SHELL_SIGNATURE,
    options=(
        ("mesh", "-mesh", "enum"),
        ("numberCells", "-N", "integer"),
        ("seed", "-seed", "integer"),
        ("outer", "-outer", "enum"),
        ("parameterSet", "-parameterSet", "enum"),
        ("interface", "-interface", "enum"),
        ("trace", "-trace", "enum"),
        ("wallGradient", "-wallGradient", "enum"),
        ("predictorCorrector", "-predictorCorrector", "enum"),
        ("outerCorrectors", "-outerCorrectors", "integer"),
        ("dt", "-dt", "scalar"),
        ("endTime", "-endTime", "scalar"),
    ),
    produces=("postProcessing/*_cells.dat",),
)
