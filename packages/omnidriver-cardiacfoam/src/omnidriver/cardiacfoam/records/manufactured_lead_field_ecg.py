"""``manufacturedLeadFieldECG`` and ``manufacturedLeadFieldECGShell``, the torso ECG of precomputed lead fields
(``torsoCoupling leadField``) against an exact passive solution: the box (hex and tet routes; the slab, wallCurrent
and layered problems) and its spherical shell."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, Derivation, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from .case_outputs import ELECTRO_PROPERTIES, WITH_DEFAULT_VALUES, electro_slot
from .manufactured_solution_axes import (
    GMSH_TEMPLATE_KEY, MESH_DICT_KEY, gmsh_seed_axis, number_cells_axis, tet_number_cells_axis,
)
from .routes import block_mesh_step, gmsh_route, solve_step

_BLOCK_MESH_DICT = "system/blockMeshDict"
_LAYERED_BLOCK_MESH_DICT = "system/blockMeshDict.layered"
_TOPO_SET_DICT = "system/topoSetDict"
_LAYERED_TOPO_SET_DICT = "system/topoSetDict.layered"
_CONDUCTIVITY_DICT = "system/setTorsoOrganConductivityFieldDict"
_LAYERED_CONDUCTIVITY_DICT = "system/setTorsoOrganConductivityFieldDict.layered"
_SLAB_TEMPLATE = "three_domain_box.geo.template"
_LAYERED_TEMPLATE = "layered_box.geo.template"
_TET_MESH = "box.msh"

#: What ``Allrun`` meshes at when given no ``-N`` or ``-seed``.
_ALLRUN_N = 10
_ALLRUN_SEED = 1

#: ``Allrun -problem layered``: the torso's two layer cellZones, and the surface current it passes when given no -alpha.
_LAYER_ZONES = ["torsoInner", "torsoOuter"]
_ALLRUN_ALPHA = 0.01
_PROBLEMS = ("slab", "layered", "wallCurrent")

#: The case variable the ECG domain's verificationModel expands (``{ $:_leadFieldVerifier; }``), into which the
#: Allrun includes its reference (``local/reference``).
_VERIFIER = ("_leadFieldVerifier",)
_SURFACE_CURRENTS = ("torso", "surfaceCurrentPatches")

#: The torso layer interfaces in ``system/blockMeshDict.layered``, and the cells across each torso layer it holds:
#: the layer from ``a`` to ``b`` of each.
_INTERFACES = ("xLeft", "xRight")
_LAYER_CELLS = (("nOuterLeft", -1.0, "xLeft"), ("nInnerLeft", "xLeft", 0.0), ("nInnerRight", 1.0, "xRight"),
                ("nOuterRight", "xRight", 2.0))

#: ``Allrun -conductivity``: anisotropic is the set the case writes; the others are its ``_conductivities``.
_CONDUCTIVITY_SETS = ("anisotropic", "isotropic", "unequal")
#: Each entry a set fills, and the member of ``_conductivities.<set>`` it takes.
_HEART_CONDUCTIVITIES = (
    (("monodomainSolverCoeffs", "conductivity"), "_monodomainG"),
    (("bidomainSolverCoeffs", "conductivityIntracellular"), "_bidomainGi"),
    (("bidomainSolverCoeffs", "conductivityExtracellular"), "_bidomainGe"),
)
_ECG_CONDUCTIVITIES = (("conductivityIntracellular", "_monodomainGi"), ("conductivityExtracellular", "_monodomainGe"))
#: What an ECG domain holds for a monodomain heart only: the C++ refuses each with a bidomain one.
_MONODOMAIN_ECG_KEYS = ("conductivitySource", "conductivityIntracellular", "conductivityExtracellular")
_MYOCARDIA = ("monodomain", "bidomain")


def _read(staged_case_root: Path, document: str, key_path: tuple[str, ...]) -> Any:
    from foamlib import FoamFile

    try:
        return FoamFile(Path(staged_case_root) / document).get(key_path)
    except (OSError, ValueError):
        return None


def _ecg_domains(staged_case_root: Path) -> dict[str, Any]:
    domains = _read(staged_case_root, ELECTRO_PROPERTIES, ("ecgDomains",))
    if not hasattr(domains, "keys"):
        return {}
    return {str(name): domains[name] for name in domains.keys() if name is not None and hasattr(domains[name], "keys")}


def _interfaces(staged_case_root: Path) -> dict[str, float]:
    found = {name: _read(staged_case_root, _LAYERED_BLOCK_MESH_DICT, (name,)) for name in _INTERFACES}
    for name, value in found.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TutorialRecordError(
                f"{_LAYERED_BLOCK_MESH_DICT} holds no number {name} to place the torso layer interface at "
                f"(found {value!r})", code="axis_rule",
            )
    return {name: float(value) for name, value in found.items()}


def problem_axis(name: str) -> AxisContract:
    """``Allrun -problem``: the verifier's reference. layered also meshes and zones the layered torso from the
    ``.layered`` dictionaries and template, gives the torso the two layer cellZones and the verifier the layer
    interfaces of ``system/blockMeshDict.layered``."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _PROBLEMS:
            raise TutorialRecordError(f"problem axis {name!r}: {value!r} is not one of {list(_PROBLEMS)}", code="axis_rule")
        reference = AxisPatch(document=ELECTRO_PROPERTIES, key_path=_VERIFIER + ("reference",), value=value, value_kind="word")
        if value != "layered":
            return AxisResult(patches=(reference,))
        interfaces = _interfaces(staged_case_root)
        verifier = _read(staged_case_root, ELECTRO_PROPERTIES, _VERIFIER)
        if not hasattr(verifier, "keys"):
            raise TutorialRecordError(f"{ELECTRO_PROPERTIES} holds no {_VERIFIER[0]} block to set the reference in", code="axis_rule")
        # The case writer adds no key the case lacks, and layerInterfaces is the Allrun's (local/reference), so the
        # block is written whole: its own entries, the reference and the interfaces. Its #includeIfPresent goes.
        layered = {
            **{str(key): verifier[key] for key in verifier.keys() if key is not None and not str(key).startswith("#")},
            "reference": "layered", "layerInterfaces": [interfaces[name] for name in _INTERFACES],
        }
        return AxisResult(
            patches=(
                AxisPatch(document=ELECTRO_PROPERTIES, key_path=_VERIFIER, value=layered, value_kind="mapping"),
                AxisPatch(document=ELECTRO_PROPERTIES, key_path=("torso", "cellZones"), value=_LAYER_ZONES, value_kind="word_list"),
            ),
            command_arguments={
                "mesh": MESH_DICT_KEY + (_LAYERED_BLOCK_MESH_DICT,),
                "topoSet": ("-dict", _LAYERED_TOPO_SET_DICT),
                "setConductivity": ("-dict", _LAYERED_CONDUCTIVITY_DICT),
            },
            replacements={"gmsh": {GMSH_TEMPLATE_KEY: (_LAYERED_TEMPLATE,)}},
        )

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The exact passive solution, one of {list(_PROBLEMS)} (Allrun -problem), set as the verifier's reference. "
            "slab is the case's own; wallCurrent gives Vm a wall slope. layered splits each torso slab in two layers "
            "at the interfaces of system/blockMeshDict.layered, meshed and zoned from the .layered dictionaries "
            f"(hex) or {_LAYERED_TEMPLATE} (tet), with torso.cellZones {_LAYER_ZONES} and the verifier's "
            "layerInterfaces."
        ),
    )


def alpha_axis(name: str) -> AxisContract:
    """``Allrun -alpha``: the surface current of the layered problem, -alpha on xMin and alpha on xMax; 0 leaves the
    outer boundary insulated."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value == 0:
            return AxisResult()
        return AxisResult(patches=(AxisPatch(
            document=ELECTRO_PROPERTIES, key_path=_SURFACE_CURRENTS, value={"xMin": -value, "xMax": value},
            value_kind="mapping",
        ),))

    return AxisContract(
        name=name, value_kind="scalar", unit=None, resolve=resolve,
        description=(
            "The surface current of problem layered (Allrun -alpha): torso.surfaceCurrentPatches xMin -alpha and "
            f"xMax alpha; 0 leaves the outer boundary insulated. Unset, layered passes {_ALLRUN_ALPHA:g}."
        ),
    )


def myocardium_axis(name: str) -> AxisContract:
    """``Allrun -myocardium``: the myocardium solver; a bidomain heart lends the ECG domain its own Gi and Ge, so the
    conductivities a monodomain heart's ECG domain holds are removed."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _MYOCARDIA:
            raise TutorialRecordError(f"myocardium axis {name!r}: {value!r} is not one of {list(_MYOCARDIA)}", code="axis_rule")
        patches = (AxisPatch(
            document=ELECTRO_PROPERTIES, key_path=("myocardiumSolver",), value=f"{value}Solver", value_kind="enum",
        ),)
        if value == "bidomain":
            patches += tuple(
                AxisPatch(
                    document=ELECTRO_PROPERTIES, key_path=("ecgDomains", domain, key), value=None,
                    value_kind="word", removes=True,
                )
                for domain, entry in _ecg_domains(staged_case_root).items()
                for key in _MONODOMAIN_ECG_KEYS if key in entry
            )
        return AxisResult(patches=patches)

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The myocardium, one of {list(_MYOCARDIA)} (Allrun -myocardium): myocardiumSolver <value>Solver. "
            f"bidomain removes {', '.join(_MONODOMAIN_ECG_KEYS)} from the ECG domains, which a bidomain heart's own "
            "Gi and Ge replace."
        ),
    )


def conductivity_axis(name: str) -> AxisContract:
    """``Allrun -conductivity``: the heart conductivity set. anisotropic is the case's own; another set's values are
    read from the case's ``_conductivities.<set>`` and written into the monodomain and bidomain blocks and the ECG
    domains that hold Gi and Ge."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _CONDUCTIVITY_SETS:
            raise TutorialRecordError(
                f"conductivity axis {name!r}: {value!r} is not one of {list(_CONDUCTIVITY_SETS)}", code="axis_rule",
            )
        if value == "anisotropic":
            return AxisResult()
        chosen = _read(staged_case_root, ELECTRO_PROPERTIES, ("_conductivities", value))
        if not hasattr(chosen, "keys"):
            raise TutorialRecordError(
                f"conductivity axis {name!r}: {ELECTRO_PROPERTIES} holds no _conductivities.{value}", code="axis_rule",
            )

        def tensor(member: str, like: tuple[str, ...]) -> dict[str, Any]:
            if member not in chosen:
                raise TutorialRecordError(
                    f"conductivity axis {name!r}: _conductivities.{value} holds no {member}", code="axis_rule",
                )
            written = _read(staged_case_root, ELECTRO_PROPERTIES, like)
            return {"value": [float(item) for item in chosen[member]], "dimensions": list(written.dimensions)}

        patches = tuple(
            AxisPatch(document=ELECTRO_PROPERTIES, key_path=key_path, value=tensor(member, key_path), value_kind="dimensioned_tensor")
            for key_path, member in _HEART_CONDUCTIVITIES
        )
        # A bidomain heart's removal of the ECG domain's Gi and Ge wins over the set's values.
        patches += tuple(
            AxisPatch(
                document=ELECTRO_PROPERTIES, key_path=("ecgDomains", domain, key),
                value=tensor(member, ("ecgDomains", domain, key)), value_kind="dimensioned_tensor", yields=True,
            )
            for domain, entry in _ecg_domains(staged_case_root).items()
            for key, member in _ECG_CONDUCTIVITIES if key in entry
        )
        return AxisResult(patches=patches)

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The heart conductivity set, one of {list(_CONDUCTIVITY_SETS)} (Allrun -conductivity). anisotropic, the "
            "case's own: diagonal, different along x, y and z. isotropic and unequal are the case's "
            "_conductivities.<set>: the monodomain conductivity, the bidomain Gi and Ge, and the Gi and Ge of the "
            "ECG domains of a monodomain heart."
        ),
    )


def _layered_allrun(stated: Mapping[str, Any], staged_case_root: Path) -> tuple[AxisPatch, ...]:
    problem = stated.get("problem", "slab")
    alpha = stated.get("alpha")
    if problem != "layered":
        if alpha is not None:
            raise TutorialRecordError("alpha applies to problem layered only, as Allrun -alpha does", code="axis_rule")
        return ()
    patches: tuple[AxisPatch, ...] = ()
    if alpha is None:
        patches += (AxisPatch(
            document=ELECTRO_PROPERTIES, key_path=_SURFACE_CURRENTS, value={"xMin": -_ALLRUN_ALPHA, "xMax": _ALLRUN_ALPHA},
            value_kind="mapping", yields=True,
        ),)
    n = stated.get("numberCells")
    if n is not None:
        at = _interfaces(staged_case_root)
        for key, start, end in _LAYER_CELLS:
            cells = (at.get(end, end) - at.get(start, start)) * n
            if cells < 1 or abs(cells - round(cells)) > 1e-9:
                raise TutorialRecordError(
                    f"problem layered on the hex route needs a whole number of cells across the torso layer "
                    f"[{at.get(start, start):g}, {at.get(end, end):g}], not numberCells {n}", code="axis_rule",
                )
            patches += (AxisPatch(
                document=_LAYERED_BLOCK_MESH_DICT, key_path=(key,), value=round(cells), value_kind="integer", yields=True,
            ),)
    return patches


LAYERED_ALLRUN = Derivation(
    name="layeredAllrun", derive=_layered_allrun,
    description=(
        f"What Allrun -problem layered derives: the surface currents xMin -{_ALLRUN_ALPHA:g} and xMax {_ALLRUN_ALPHA:g} "
        "when alpha is unstated, and, when numberCells is stated, the whole cells across each torso layer of "
        "system/blockMeshDict.layered (a number of cells that is not whole is refused). alpha with another problem "
        "is refused, as the Allrun refuses it."
    ),
)

#: The verifier's per-sample errors and its summary, named after the ECG domain (``leadFieldECGVerifierBase``).
_VERIFIER_OUTPUTS = ("postProcessing/manufacturedLeadFieldECG_*.dat", "postProcessing/manufacturedLeadFieldECGSummary_*.dat")

#: The lead fields go to constant/ in a serial run and to each processor's constant/ in a parallel one, so the step
#: declares none; the solve stops when they are missing or belong to other cells. In parallel it runs under the
#: solve's decomposition, as the Allrun's ``decomposePar; runParallel buildLeadFields; runParallel cardiacFoam`` does.
_BUILD_LEAD_FIELDS = WorkflowStep(
    step_id="buildLeadFields", command=("buildLeadFields",),
    consumes=(ELECTRO_PROPERTIES, "system/fvSchemes", "system/fvSolution"), runs_parallel=True,
)

_SOLVE = solve_step((WITH_DEFAULT_VALUES, *_VERIFIER_OUTPUTS))

#: The box is told from the shell by its monodomain tissue verifier; the myocardium is the ``myocardium`` axis's.
SIGNATURE = CaseSignature(
    selections={
        electro_slot("myocardiumSolver"): ("monodomainSolver", "bidomainSolver"),
        electro_slot("torsoCoupling"): "leadField",
        electro_slot("monodomainSolverCoeffs.verificationModel.type"): "manufacturedFDAMonodomainVerifier",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="manufacturedLeadFieldECG",
    native_case_relpath="manufacturedSolutions/leadFieldECG",
    signature=SIGNATURE,
    axes=(
        number_cells_axis("numberCells", documents=(_BLOCK_MESH_DICT, _LAYERED_BLOCK_MESH_DICT)),
        tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
        gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
        problem_axis("problem"),
        alpha_axis("alpha"),
        conductivity_axis("conductivity"),
        myocardium_axis("myocardium"),
    ),
    derivations=(LAYERED_ALLRUN,),
    workflow_steps=(
        block_mesh_step((_BLOCK_MESH_DICT, _LAYERED_BLOCK_MESH_DICT, "system/controlDict")),
        *gmsh_route(
            _SLAB_TEMPLATE, _TET_MESH, "myocardium",
            allrun_n=_ALLRUN_N, allrun_seed=_ALLRUN_SEED, alternatives=(_LAYERED_TEMPLATE,),
        ),
        WorkflowStep(
            # The myocardium zone both problems name, and its cell set.
            step_id="topoSet", command=("topoSet",), consumes=(_TOPO_SET_DICT, _LAYERED_TOPO_SET_DICT),
            produces=("constant/polyMesh/cellZones", "constant/polyMesh/sets/myocardium", "constant/polyMesh/sets/myocardiumCells"),
        ),
        WorkflowStep(
            step_id="setConductivity", command=("setTorsoOrganConductivityField",),
            consumes=(_CONDUCTIVITY_DICT, _LAYERED_CONDUCTIVITY_DICT), produces=("0", "0/bodyAndOrgansConductivity"),
        ),
        _BUILD_LEAD_FIELDS,
        _SOLVE,
    ),
    workflow_variants={
        "hex": ("mesh", "checkMesh", "topoSet", "setConductivity", "buildLeadFields", "solve"),
        "tet": ("gmsh", "gmshToFoam", "checkMesh", "topoSet", "setConductivity", "buildLeadFields", "solve"),
    },
    variant_selector="mesh",
    default_variant="hex",
)


#: ``sphericalShell/Allrun``'s N when given no ``-N``, hex and tet alike, and its seed.
_SHELL_ALLRUN_N = 12
_SHELL_ALLRUN_SEED = 1


def shell_number_cells_axis(name: str) -> AxisContract:
    """``numberCells`` of the shell's cubed sphere: N in ``system/blockMeshDict``, a multiple of 4, since its
    ``#eval`` splits each layer into k = N/4 parts, as the Allrun refuses any other N on the hex route."""
    cells = number_cells_axis(name, documents=(_BLOCK_MESH_DICT,))

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value % 4:
            raise TutorialRecordError(
                f"numberCells axis {name!r}: the shell's hex mesh takes a multiple of 4, not {value}", code="axis_rule",
            )
        return cells.resolve(value, staged_case_root)

    return AxisContract(
        name=name, value_kind="integer", unit=None, exclusive_minimum=0, resolve=resolve,
        description=f"{cells.description} A multiple of 4: the cubed sphere has k = N/4 cells per layer part.",
    )


SHELL_SIGNATURE = CaseSignature(
    selections={
        electro_slot("torsoCoupling"): "leadField",
        electro_slot("ecgDomains.ECG.verificationModel.type"): "manufacturedShellLeadFieldECGVerifier",
    },
    regression=True,
)

SHELL_RECORD = TutorialRecord(
    name="manufacturedLeadFieldECGShell",
    native_case_relpath="manufacturedSolutions/leadFieldECG/sphericalShell",
    signature=SHELL_SIGNATURE,
    axes=(
        shell_number_cells_axis("numberCells"),
        tet_number_cells_axis("tetNumberCells", gmsh_step_id="gmsh"),
        gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
    ),
    workflow_steps=(
        block_mesh_step((_BLOCK_MESH_DICT, "system/controlDict")),
        *gmsh_route(
            "shell.geo.template", "shell.msh", "bloodPool", "myocardium", "bath",
            allrun_n=_SHELL_ALLRUN_N, allrun_seed=_SHELL_ALLRUN_SEED,
        ),
        WorkflowStep(
            # The shell lead-field verifier's Gi, Ge and torso conductivity at the cell centres.
            step_id="setManufacturedFields", command=("setManufacturedFields",), consumes=(ELECTRO_PROPERTIES,),
            produces=("0/ConductivityIntracellular", "0/ConductivityExtracellular", "0/bodyAndOrgansConductivity"),
        ),
        _BUILD_LEAD_FIELDS,
        _SOLVE,
    ),
    workflow_variants={
        "hex": ("mesh", "checkMesh", "setManufacturedFields", "buildLeadFields", "solve"),
        "tet": ("gmsh", "gmshToFoam", "checkMesh", "setManufacturedFields", "buildLeadFields", "solve"),
    },
    variant_selector="mesh",
    default_variant="hex",
)
