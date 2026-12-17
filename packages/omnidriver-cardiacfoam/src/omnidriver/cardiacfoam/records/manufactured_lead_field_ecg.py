"""``manufacturedLeadFieldECG`` and ``manufacturedLeadFieldECGShell``, the torso ECG of precomputed lead fields
(``torsoCoupling leadField``) against an exact passive solution: the box (hex and tet routes; the slab, wallCurrent
and layered problems) and its spherical shell."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, Derivation, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from .case_outputs import (
    ECG_PROPERTIES, ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES, REACTION_DIFFUSION_FILES,
    TORSO_PROPERTIES, electro_slot, with_default_values,
)
from .manufactured_shell_axes import mesh_steps, shell_number_cells_axis, variants
from .manufactured_solution_axes import (
    GMSH_TEMPLATE_KEY, MESH_DICT_KEY, case_value, gmsh_seed_axis, number_cells_axis, tet_number_cells_axis,
)
from .routes import block_mesh_step, build_lead_fields_step, gmsh_route, set_manufactured_fields_step, solve_step
from .variant_axis import held_variant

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
#: The surface current ``torsoProperties.layered`` holds, which ``Allrun -problem layered`` passes when given no -alpha.
_ALLRUN_ALPHA = 0.01

_PROBLEMS = ("slab", "layered", "wallCurrent")
#: The verification model of the case's one ECG domain.
_VERIFIER = ("ECG", "verificationModel")
_SURFACE_CURRENTS = ("surfaceCurrentPatches",)
#: The torso layer interfaces in ``system/blockMeshDict.layered``, and the cells across each torso layer it holds:
#: the layer from ``a`` to ``b`` of each.
_INTERFACES = ("xLeft", "xRight")
_LAYER_CELLS = (("nOuterLeft", -1.0, "xLeft"), ("nInnerLeft", "xLeft", 0.0), ("nInnerRight", 1.0, "xRight"),
                ("nOuterRight", "xRight", 2.0))
#: ``Allrun -conductivity`` and ``-myocardium``: the case keeps ``myocardiumProperties.<myocardium>.<conductivity>``
#: and ``ionicProperties.<myocardium>``; the tracked links name the defaults.
_CONDUCTIVITY_SETS = ("anisotropic", "isotropic", "unequal")
_MYOCARDIA = ("monodomain", "bidomain")
_DEFAULT_MYOCARDIUM = "monodomain.anisotropic"


def _interfaces(staged_case_root: Path) -> dict[str, float]:
    found = {name: case_value(staged_case_root, _LAYERED_BLOCK_MESH_DICT, (name,)) for name in _INTERFACES}
    for name, value in found.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TutorialRecordError(
                f"{_LAYERED_BLOCK_MESH_DICT} holds no number {name} to place the torso layer interface at "
                f"(found {value!r})", code="axis_rule",
            )
    return {name: float(value) for name, value in found.items()}


def problem_axis(name: str) -> AxisContract:
    """``Allrun -problem``: the verifier's reference, and the torso of the problem. layered also meshes and zones the
    layered torso from the ``.layered`` dictionaries and template, links ``torsoProperties.layered`` (its two layer
    cellZones and surface currents) and gives the verifier the layer interfaces of ``system/blockMeshDict.layered``."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _PROBLEMS:
            raise TutorialRecordError(f"problem axis {name!r}: {value!r} is not one of {list(_PROBLEMS)}", code="axis_rule")
        reference = AxisPatch(document=ECG_PROPERTIES, key_path=_VERIFIER + ("reference",), value=value, value_kind="word")
        if value != "layered":
            return AxisResult(patches=(reference,), links={TORSO_PROPERTIES: "torsoProperties.slab"})
        interfaces = _interfaces(staged_case_root)
        verifier = case_value(staged_case_root, ECG_PROPERTIES, _VERIFIER)
        if not hasattr(verifier, "keys"):
            raise TutorialRecordError(f"{ECG_PROPERTIES} holds no {'.'.join(_VERIFIER)} block to set the reference in", code="axis_rule")
        # The case writer adds no key the case lacks, and layerInterfaces is the Allrun's (local/reference), so the
        # block is written whole: its own entries, the reference and the interfaces. Its #includeIfPresent goes.
        layered = {
            **{str(key): verifier[key] for key in verifier.keys() if key is not None and not str(key).startswith("#")},
            "reference": "layered", "layerInterfaces": [interfaces[name] for name in _INTERFACES],
        }
        return AxisResult(
            patches=(AxisPatch(document=ECG_PROPERTIES, key_path=_VERIFIER, value=layered, value_kind="mapping"),),
            links={TORSO_PROPERTIES: "torsoProperties.layered"},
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
            f"(hex) or {_LAYERED_TEMPLATE} (tet), with torsoProperties.layered and the verifier's layerInterfaces."
        ),
    )


def alpha_axis(name: str) -> AxisContract:
    """``Allrun -alpha``: the surface current of the layered problem, -alpha on xMin and alpha on xMax; 0 leaves the
    outer boundary insulated, as ``torsoProperties.layeredInsulated`` does."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value == 0:
            return AxisResult(patches=(AxisPatch(
                document=TORSO_PROPERTIES, key_path=_SURFACE_CURRENTS, value=None, value_kind="mapping", removes=True,
            ),))
        return AxisResult(patches=(AxisPatch(
            document=TORSO_PROPERTIES, key_path=_SURFACE_CURRENTS, value={"xMin": -value, "xMax": value},
            value_kind="mapping",
        ),))

    return AxisContract(
        name=name, value_kind="scalar", unit=None, resolve=resolve,
        description=(
            "The surface current of problem layered (Allrun -alpha): torsoProperties' surfaceCurrentPatches xMin "
            f"-alpha and xMax alpha; 0 removes them, leaving the outer boundary insulated. Unset, {_ALLRUN_ALPHA:g}, "
            "torsoProperties.layered's own."
        ),
    )


def _myocardium_link(staged_case_root: Path, *, myocardium: str | None = None, conductivity: str | None = None) -> str:
    held_myocardium, held_conductivity = held_variant(
        staged_case_root, MYOCARDIUM_PROPERTIES, _DEFAULT_MYOCARDIUM,
    ).split(".", 1)
    return f"myocardiumProperties.{myocardium or held_myocardium}.{conductivity or held_conductivity}"


def myocardium_axis(name: str) -> AxisContract:
    """``Allrun -myocardium``: the myocardium model, ``myocardiumProperties.<myocardium>.<conductivity>`` with the
    conductivity set the case holds, and its cell model ``ionicProperties.<myocardium>``."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _MYOCARDIA:
            raise TutorialRecordError(f"myocardium axis {name!r}: {value!r} is not one of {list(_MYOCARDIA)}", code="axis_rule")
        return AxisResult(links={
            MYOCARDIUM_PROPERTIES: _myocardium_link(staged_case_root, myocardium=value),
            IONIC_PROPERTIES: f"ionicProperties.{value}",
        })

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The myocardium, one of {list(_MYOCARDIA)} (Allrun -myocardium): myocardiumProperties.<myocardium>."
            "<conductivity> and ionicProperties.<myocardium>. A bidomain heart lends the ECG its own Gi and Ge."
        ),
    )


def conductivity_axis(name: str) -> AxisContract:
    """``Allrun -conductivity``: the heart conductivity set, ``myocardiumProperties.<myocardium>.<conductivity>`` with
    the myocardium the case holds."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _CONDUCTIVITY_SETS:
            raise TutorialRecordError(
                f"conductivity axis {name!r}: {value!r} is not one of {list(_CONDUCTIVITY_SETS)}", code="axis_rule",
            )
        return AxisResult(links={MYOCARDIUM_PROPERTIES: _myocardium_link(staged_case_root, conductivity=value)})

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The heart conductivity set, one of {list(_CONDUCTIVITY_SETS)} (Allrun -conductivity), "
            "myocardiumProperties.<myocardium>.<conductivity>. anisotropic, the case's default: diagonal, different "
            "along x, y and z."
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
        "What Allrun -problem layered derives: when numberCells is stated, the whole cells across each torso layer of "
        "system/blockMeshDict.layered (a number of cells that is not whole is refused). alpha with another problem "
        "is refused, as the Allrun refuses it."
    ),
)

#: The files a lead-field run reads.
_READS = (*REACTION_DIFFUSION_FILES, TORSO_PROPERTIES, ECG_PROPERTIES)
#: The verifier's per-sample errors and its summary, named after the ECG domain (``leadFieldECGVerifierBase``).
_VERIFIER_OUTPUTS = ("postProcessing/manufacturedLeadFieldECG_*.dat", "postProcessing/manufacturedLeadFieldECGSummary_*.dat")
_SOLVE = solve_step((*with_default_values(*_READS), *_VERIFIER_OUTPUTS), reads=_READS)

#: The box is told from the shell by its FDA tissue verifier; the myocardium is the ``myocardium`` axis's.
SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(ELECTRO_PROPERTIES, "torsoCoupling"): "leadField",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): _MYOCARDIA,
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): (
            "manufacturedFDAMonodomainVerifier", "manufacturedFDABidomainVerifier",
        ),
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
        build_lead_fields_step(_READS),
        _SOLVE,
    ),
    workflow_variants={
        "hex": ("mesh", "checkMesh", "topoSet", "setConductivity", "buildLeadFields", "solve"),
        "tet": ("gmsh", "gmshToFoam", "checkMesh", "topoSet", "setConductivity", "buildLeadFields", "solve"),
    },
    variant_selector="mesh",
    default_variant="hex",
)


SHELL_SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(ELECTRO_PROPERTIES, "torsoCoupling"): "leadField",
        electro_slot(ECG_PROPERTIES, "ECG.verificationModel.type"): "manufacturedShellLeadFieldECGVerifier",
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
        *mesh_steps("bloodPool", "myocardium", "bath"),
        # The shell lead-field verifier's Gi, Ge and torso conductivity at the cell centres.
        set_manufactured_fields_step(
            "0/ConductivityIntracellular", "0/ConductivityExtracellular", "0/bodyAndOrgansConductivity", reads=_READS,
        ),
        build_lead_fields_step(_READS),
        _SOLVE,
    ),
    workflow_variants=variants("buildLeadFields", "solve"),
    variant_selector="mesh",
    default_variant="hex",
)
