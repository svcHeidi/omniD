"""``manufacturedMonodomain1D3D``, the coupled 1D-3D monodomain manufactured-solution record on the box
(a ``coupled`` and a ``graphOnly`` variant), and ``manufacturedMonodomain1D3DShell``, the same junction on gmsh
tetrahedra of a sealed spherical shell."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, Derivation, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from .allrun import allrun_record
from .case_outputs import (
    CONDUCTION_SYSTEM_PROPERTIES, ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES,
    REACTION_DIFFUSION_FILES, electro_slot, with_default_values,
)
from .manufactured_solution_axes import allrun_time_controls, number_cells_axis
from .routes import block_mesh_step

GRAPH_FILE_AXIS_NAME = "graphFile"
NUMBER_CELLS_AXIS_NAME = "numberCells"

_BLOCK_MESH_DICT_DOCUMENT = "system/blockMeshDict.3D"
_CONTROL_DICT_DOCUMENT = "system/controlDict"

#: The native case's one network, and the files a coupled run reads.
_NETWORK = ("purkinjeNetwork",)
_READS = (*REACTION_DIFFUSION_FILES, CONDUCTION_SYSTEM_PROPERTIES)

#: Every graph file the native case ships, so the solve steps' `consumes`
#: covers whichever one a study names.
GRAPH_FILES: tuple[str, ...] = tuple(
    f"purkinjeGraph.nodes{k:03d}" for k in (3, 11, 17, 21, 25, 33, 41, 49, 65, 81, 97, 161)
)

COUPLED_SOLVE_STEP_ID = "solve"
GRAPH_ONLY_SOLVE_STEP_ID = "solveGraphOnly"
VARIANT_SELECTOR_NAME = "solver"
COUPLED_VARIANT = "coupled"
GRAPH_ONLY_VARIANT = "graphOnly"


def _graph_file_axis(name: str) -> AxisContract:
    """The study value must name a file under the staged case's ``constant/``; it is patched unquoted onto ``graphFile``."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        graph_file = str(value)
        candidate = Path(staged_case_root) / "constant" / graph_file
        if not candidate.is_file():
            raise TutorialRecordError(
                f"graph-file axis {name!r}: no constant/{graph_file!r} in the staged case"
            )
        return AxisResult(patches=(
            AxisPatch(
                document=CONDUCTION_SYSTEM_PROPERTIES,
                key_path=_NETWORK + ("graphFile",),
                value=graph_file, value_kind="word",
            ),
        ))

    return AxisContract(
        name=name, value_kind="word", unit=None, resolve=resolve,
        description="The Purkinje graph file under constant/ that the network's graphFile names.",
    )


#: The time step this case's native Allrun takes at N = 10, scaled with the cell size squared.
_ALLRUN_STEP_AT_TEN = 0.008971136


def _graph_for_n() -> Derivation:
    """``Allrun -N`` with no ``-graph`` takes the graph whose edge length is 1/N, ``purkinjeGraph.nodes<N+1>``."""

    def derive(stated: Any, staged_case_root: Path) -> tuple[AxisPatch, ...]:
        n = stated.get(NUMBER_CELLS_AXIS_NAME)
        if n is None or GRAPH_FILE_AXIS_NAME in stated:
            return ()
        graph_file = f"purkinjeGraph.nodes{n + 1:03d}"
        if not (Path(staged_case_root) / "constant" / graph_file).is_file():
            raise TutorialRecordError(
                f"{NUMBER_CELLS_AXIS_NAME} {n} takes constant/{graph_file}, which the case does not ship; "
                f"state {GRAPH_FILE_AXIS_NAME!r}"
            )
        return (AxisPatch(
            document=CONDUCTION_SYSTEM_PROPERTIES, key_path=_NETWORK + ("graphFile",),
            value=graph_file, value_kind="word", yields=True,
        ),)

    return Derivation(
        name="allrunGraph", derive=derive,
        description=(
            f"When the study states {NUMBER_CELLS_AXIS_NAME} N and no {GRAPH_FILE_AXIS_NAME}, the graph is the native "
            "Allrun's purkinjeGraph.nodes<N+1> (edge length 1/N), refused by name when the case ships no such graph."
        ),
    )


AXES = (
    _graph_file_axis(GRAPH_FILE_AXIS_NAME),
    number_cells_axis(NUMBER_CELLS_AXIS_NAME, documents=(_BLOCK_MESH_DICT_DOCUMENT,)),
)

#: `GRAPH_FILES` as case-relative paths, which `consumes` requires; the native
#: `graphFile` word stays a bare filename.
_GRAPH_FILE_PATHS: tuple[str, ...] = tuple(f"constant/{name}" for name in GRAPH_FILES)

#: `cardiacFoam` (coupled) reads the myocardium solver's usual set, plus
#: whichever graph file `graphFile` names. `runPurkinjeGraph` (graphOnly)
#: reads `controlDict`, the electro files it builds `electroDictionaries` from and the graph files.
_COUPLED_SOLVE_CONSUMES = (
    _CONTROL_DICT_DOCUMENT, "system/fvSchemes", "system/fvSolution", "constant/physicsProperties", *_READS,
) + _GRAPH_FILE_PATHS
_GRAPH_ONLY_SOLVE_CONSUMES = (_CONTROL_DICT_DOCUMENT, *_READS) + _GRAPH_FILE_PATHS

#: Written by both solve routes.
_GRAPH_VERIFIER_OUTPUTS = (
    "postProcessing/graph_1D_*_nodes.dat",
    "postProcessing/purkinjeNetwork.dat",
    "postProcessing/purkinjeNetworkVTK/*",
)

#: The coupled and graph-only variants are two routes through one case, so there is one signature.
SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "monodomain",
        electro_slot(IONIC_PROPERTIES, "ionicModel"): "monodomainFDAManufactured",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedFDAMonodomainVerifier",
        electro_slot(CONDUCTION_SYSTEM_PROPERTIES, "purkinjeNetwork.conductionSystemSolver"): "monodomain1DSolver",
        electro_slot(CONDUCTION_SYSTEM_PROPERTIES, "purkinjeNetwork.coupling.verificationModel.type"): (
            "coupled1D3DMonodomainVerifier"
        ),
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="manufacturedMonodomain1D3D",
    native_case_relpath="manufacturedSolutions/monodomain/coupled1D3DCube",
    signature=SIGNATURE,
    axes=AXES,
    workflow_steps=(
        block_mesh_step(
            (_BLOCK_MESH_DICT_DOCUMENT, _CONTROL_DICT_DOCUMENT), default_dict=_BLOCK_MESH_DICT_DOCUMENT,
        ),
        WorkflowStep(
            step_id=COUPLED_SOLVE_STEP_ID, command=("cardiacFoam",),
            consumes=_COUPLED_SOLVE_CONSUMES,
            produces=(
                *with_default_values(*_READS),
                "postProcessing/*_cells.dat",
            ) + _GRAPH_VERIFIER_OUTPUTS + (
                # Both the directory and the file: staging does not drop
                # `verification/` wholesale like `postProcessing/`, so
                # restaging would carry the now-empty directory forward even
                # once its file is excluded.
                "verification",
                "verification/coupled1D3DMonodomain_diagnostics.csv",
            ),
        ),
        WorkflowStep(
            step_id=GRAPH_ONLY_SOLVE_STEP_ID, command=("runPurkinjeGraph",),
            consumes=_GRAPH_ONLY_SOLVE_CONSUMES,
            produces=_GRAPH_VERIFIER_OUTPUTS,
        ),
    ),
    workflow_variants={
        COUPLED_VARIANT: ("mesh", COUPLED_SOLVE_STEP_ID),
        GRAPH_ONLY_VARIANT: ("mesh", GRAPH_ONLY_SOLVE_STEP_ID),
    },
    variant_selector=VARIANT_SELECTOR_NAME,
    default_variant=COUPLED_VARIANT,
    derivations=(allrun_time_controls(_ALLRUN_STEP_AT_TEN), _graph_for_n()),
)


SHELL_SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "monodomain",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedShellMonodomainVerifier",
        electro_slot(CONDUCTION_SYSTEM_PROPERTIES, "purkinjeNetwork.conductionSystemSolver"): "monodomain1DSolver",
        electro_slot(CONDUCTION_SYSTEM_PROPERTIES, "purkinjeNetwork.coupling.verificationModel.type"): (
            "coupled1D3DMonodomainVerifier"
        ),
    },
    regression=True,
)

SHELL_RECORD = allrun_record(
    "manufacturedMonodomain1D3DShell", "manufacturedSolutions/monodomain/coupled1D3DShell",
    signature=SHELL_SIGNATURE,
    options=(
        ("numberCells", "-N", "integer"),
        ("seed", "-seed", "integer"),
        ("coupling", "-coupling", "enum"),
        ("rPvj", "-rPvj", "scalar"),
        ("kernel", "-kernel", "enum"),
        ("radius", "-radius", "scalar"),
        ("graphY", "-graphY", "scalar"),
        ("graphY2", "-graphY2", "scalar"),
        ("dt", "-dt", "scalar"),
        ("endTime", "-endTime", "scalar"),
    ),
    produces=("postProcessing/*_cells.dat",),
)
