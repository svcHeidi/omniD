"""``manufacturedMonodomain1D3D``, the coupled 1D-3D monodomain manufactured-solution record on the box
(a ``coupled`` and a ``graphOnly`` variant), and ``manufacturedMonodomain1D3DShell``, the same junction on gmsh
tetrahedra of a sealed spherical shell."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, Derivation, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from .case_outputs import (
    CONDUCTION_SYSTEM_PROPERTIES, ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES,
    REACTION_DIFFUSION_FILES, electro_slot, with_default_values,
)
from .manufactured_solution_axes import (
    allrun_time_controls, control_dict_axis, gmsh_seed_axis, number_cells_axis, tet_number_cells_axis,
)
from .routes import block_mesh_step, gmsh_route, solve_step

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


_SHELL_TEMPLATE = "shell.geo.template"
_SHELL_MESH = "shell.msh"
_COUPLING = _NETWORK + ("coupling",)
_SHELL_VERIFIER = ("verificationModel",)

#: A study that names no ``numberCells`` meshes at the ``N`` the case's dictionary gives the verifier, which names its
#: output (the ``Allrun``'s own default is 10).
_SHELL_N = 12
_SHELL_SEED = 1
#: The time step the ``Allrun`` takes at N = 10, which it scales with the cell size squared.
_SHELL_STEP_AT_TEN = 0.00892857

_COUPLING_MODES = ("unidirectional", "bidirectional")
_KERNELS = ("uniform", "linear", "gaussian", "cosine")


def _shell_number_cells_axis(name: str) -> AxisContract:
    """``Allrun -N``: the gmsh element size 1/N (:func:`tet_number_cells_axis`) and the tissue verifier's ``N``, which
    the Allrun writes together."""
    cells = tet_number_cells_axis(name, gmsh_step_id="gmsh")

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        meshing = cells.resolve(value, staged_case_root)
        return AxisResult(
            patches=(AxisPatch(
                document=MYOCARDIUM_PROPERTIES, key_path=_SHELL_VERIFIER + ("N",), value=value, value_kind="integer",
            ),),
            command_arguments=meshing.command_arguments,
        )

    return AxisContract(
        name=name, value_kind="integer", unit=None, exclusive_minimum=0, resolve=resolve,
        description=(
            "Cells N along the shell's unit radius (Allrun -N): the gmsh step gets -setnumber lc 1/N and the tissue "
            f"verifier's N is N. Unset, {_SHELL_N}. With no dt, deltaT follows N and endTime. The graph, "
            "constant/purkinjeGraph, is the case folder's: the Allrun writes it from N, this record does not."
        ),
    )


def _coupling_axis(
    name: str, key: str, description: str, *, choices: tuple[str, ...] | None = None, unit: str | None = None,
) -> AxisContract:
    """An ``Allrun`` option the network's ``coupling`` holds as ``key``: a word among ``choices``, or a positive
    number."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if choices is not None and value not in choices:
            raise TutorialRecordError(f"{name} axis: {value!r} is not one of {list(choices)}", code="axis_rule")
        return AxisResult(patches=(AxisPatch(
            document=CONDUCTION_SYSTEM_PROPERTIES, key_path=_COUPLING + (key,), value=value,
            value_kind="enum" if choices else "scalar",
        ),))

    if choices:
        return AxisContract(name=name, value_kind="enum", unit=None, resolve=resolve, description=description)
    return AxisContract(
        name=name, value_kind="scalar", unit=unit, exclusive_minimum=0, resolve=resolve, description=description,
    )


def _continuum_reference() -> Derivation:
    """The junction verifier's reference, which the shell's ``Allrun`` always writes: the dictionary holds none, and the
    verifier refuses its default, discrete, on a shell field."""

    def derive(stated: Mapping[str, Any], staged_case_root: Path) -> tuple[AxisPatch, ...]:
        del stated, staged_case_root  # what the Allrun writes does not depend on its options
        return (AxisPatch(
            document=CONDUCTION_SYSTEM_PROPERTIES, key_path=_COUPLING + ("verificationModel", "reference"), value="continuum",
            value_kind="enum", yields=True,
        ),)

    return Derivation(
        name="continuumReference", derive=derive,
        description=(
            "The junction verifier's reference, continuum, which the shell's Allrun always writes: the case holds "
            "none, and the verifier refuses its default, discrete, on the shell's tissue field. A study's own value "
            "replaces it."
        ),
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

SHELL_RECORD = TutorialRecord(
    name="manufacturedMonodomain1D3DShell",
    native_case_relpath="manufacturedSolutions/monodomain/coupled1D3DShell",
    signature=SHELL_SIGNATURE,
    axes=(
        _shell_number_cells_axis("numberCells"),
        gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
        _coupling_axis(
            "coupling", "couplingMode",
            f"The junction's transfer, one of {list(_COUPLING_MODES)} (Allrun -coupling): purkinjeNetwork.coupling.couplingMode.",
            choices=_COUPLING_MODES,
        ),
        _coupling_axis("rPvj", "rPvj", "The junction resistance (Allrun -rPvj): purkinjeNetwork.coupling.rPvj."),
        _coupling_axis(
            "kernel", "pvjKernel",
            f"The junction's kernel, one of {list(_KERNELS)} (Allrun -kernel): purkinjeNetwork.coupling.pvjKernel.", choices=_KERNELS,
        ),
        _coupling_axis(
            "radius", "pvjRadius", "The junction's support radius (Allrun -radius): purkinjeNetwork.coupling.pvjRadius.", unit="m",
        ),
        control_dict_axis(
            "dt", ("deltaT",),
            "Time step (Allrun -dt): system/controlDict's deltaT. Without it, deltaT follows numberCells and endTime.",
        ),
        control_dict_axis(
            "endTime", ("endTime",),
            "End time (Allrun -endTime): system/controlDict's endTime; writeInterval is the same, and without dt "
            "deltaT follows it.",
        ),
    ),
    derivations=(allrun_time_controls(_SHELL_STEP_AT_TEN, allrun_n=_SHELL_N), _continuum_reference()),
    workflow_steps=(
        *gmsh_route(_SHELL_TEMPLATE, _SHELL_MESH, "myocardium", allrun_n=_SHELL_N, allrun_seed=_SHELL_SEED),
        WorkflowStep(
            # The shell verifier's conductivity tensor at the cell centres.
            step_id="setManufacturedFields", command=("setManufacturedFields",), consumes=_READS,
            produces=("0", "0/Conductivity"),
        ),
        solve_step(
            (
                *with_default_values(*_READS), "postProcessing/*_cells.dat", *_GRAPH_VERIFIER_OUTPUTS,
                # The directory too: staging does not drop `verification/`, so a restage would carry it forward.
                "verification", "verification/coupled1D3DMonodomain_map.csv",
                "verification/coupled1D3DMonodomain_steps.csv", "verification/coupled1D3DMonodomain_local.csv",
            ),
            reads=_READS, consumes=("0/Conductivity",),
        ),
    ),
)
