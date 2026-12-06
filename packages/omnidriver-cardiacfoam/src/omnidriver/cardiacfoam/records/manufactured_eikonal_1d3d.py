"""``manufacturedEikonal1D3DSphere``, the eikonal Purkinje-graph junction on gmsh tetrahedra of a sealed sphere,
against the exact radial solution."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, CaseSignature, DefaultArgument, Derivation, TutorialRecord,
    TutorialRecordError, WorkflowStep,
)

from .case_outputs import ELECTRO_PROPERTIES, WITH_DEFAULT_VALUES, electro_slot
from .manufactured_solution_axes import GMSH_LC_KEY, gmsh_seed_axis
from .routes import gmsh_route, solve_step

_FV_SCHEMES = "system/fvSchemes"
_COEFFS = ("eikonalSolverCoeffs",)
_VERIFIER = _COEFFS + ("verificationModel",)
_NETWORK = _COEFFS + ("conductionNetworkDomains", "purkinjeNetwork")
_GRAPH_MODEL = _NETWORK + ("purkinjeGraphModelCoeffs",)
_COUPLER = _COEFFS + ("domainCouplings", "purkinjeToMyocardium")

#: The problem the ``Allrun`` fixes: the wall thickness (m), the verifier's conductivity (S/m), and the angle the
#: principal axes are turned about (1, 1, 1), so that none lines up with the coordinates.
_WALL_THICKNESS = 0.0131
_SIGMA = 0.4978
_ANGLE = 0.7
#: What the ``Allrun`` runs when given no option.
_ALLRUN_N = 10
_ALLRUN_PE = 46
_ALLRUN_BALL_RATIO = 0.25
_ALLRUN_SEED = 1
_ALLRUN_AXES = (1, 1, 1)
_ALLRUN_SEED_PROFILE = "front"
#: The graph's conduction velocity (m/s) the junction is written with.
_PURKINJE_CV = 3.33

_SEED_PROFILES = ("flat", "front", "curvedFront", "exact")
_CONVECTIONS = ("linearUpwind", "upwind")
_GRADIENTS = {
    "sealed": "sealedWallLeastSquares", "stock": "leastSquares", "gaussLinear": "Gauss linear",
    "pointCells": "pointCellsLeastSquares",
}
_UPSTREAMS = ("stockLimited", "sealed", "stock", "pointCellsLimited")
_GRADIENT_KEYS = ("grad(activationTime)", "grad(activationTime.component(0))")
_UPWIND_KEY = "div(phiU,activationTime)"


def _gmsh_constant(name: str) -> tuple[str, str]:
    return ("-setnumber", name)


def _replace_gmsh(*constants: tuple[tuple[str, str], float]) -> AxisResult:
    return AxisResult(replacements={"gmsh": {key: (repr(value),) for key, value in constants}})


_GMSH_ARGUMENTS = (
    DefaultArgument(key=_gmsh_constant("Ro"), values=(repr(_WALL_THICKNESS * (1 + _ALLRUN_BALL_RATIO)),)),
    DefaultArgument(key=GMSH_LC_KEY, values=(repr(_WALL_THICKNESS / _ALLRUN_N),)),
    *(
        DefaultArgument(key=_gmsh_constant(name), values=(str(value),))
        for name, value in zip(("ax", "ay", "az"), _ALLRUN_AXES, strict=True)
    ),
    DefaultArgument(key=_gmsh_constant("angle"), values=(repr(_ANGLE),)),
    DefaultArgument(key=("-nt",), values=("1",)),
)


def _cells_across_wall_axis(name: str) -> AxisContract:
    """``Allrun -N``: the gmsh element size, the wall thickness over N."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        return _replace_gmsh((GMSH_LC_KEY, _WALL_THICKNESS / value))

    return AxisContract(
        name=name, value_kind="scalar", unit=None, exclusive_minimum=0, resolve=resolve,
        description=(
            f"Cells across the wall (Allrun -N): the gmsh step's -setnumber lc is the wall thickness "
            f"{_WALL_THICKNESS:g} m over N. Unset, the Allrun's {_ALLRUN_N}."
        ),
    )


def _ball_ratio_axis(name: str) -> AxisContract:
    """``Allrun -ballRatio``: the ball radius over the wall thickness. The sphere's outer radius, the verifier's ball
    and (with a coupler) the support radius follow it."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        return _replace_gmsh((_gmsh_constant("Ro"), _WALL_THICKNESS * (1 + value)))

    return AxisContract(
        name=name, value_kind="scalar", unit=None, exclusive_minimum=0, resolve=resolve,
        description=(
            "The ball radius over the wall thickness (Allrun -ballRatio): the gmsh step's -setnumber Ro, the sphere's "
            "outer radius, is the wall thickness times one plus it; the verifier's ballRatio is it and a coupler's "
            f"pvjRadius is it times the wall thickness. Unset, the Allrun's {_ALLRUN_BALL_RATIO:g}."
        ),
    )


def _axes_axis(name: str) -> AxisContract:
    """``Allrun -axes``: the speed ratios along the principal axes; the domain and the ball become ellipsoids."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if any(item <= 0 for item in value):
            raise TutorialRecordError(
                f"axes axis {name!r} needs three positive numbers, not {list(value)}", code="axis_rule",
            )
        return _replace_gmsh(*(
            (_gmsh_constant(axis), item) for axis, item in zip(("ax", "ay", "az"), value, strict=True)
        ))

    return AxisContract(
        name=name, value_kind="vector3", unit=None, resolve=resolve,
        description=(
            "Speed ratios along the principal axes, turned about (1, 1, 1) (Allrun -axes): the gmsh step's -setnumber "
            "ax, ay and az, and the verifier's axes. The domain and the ball become ellipsoids, which the coupler "
            "cannot seed: seedProfile is then flat (the default there) or exact, and the case has no graph. "
            f"Unset, {list(_ALLRUN_AXES)}."
        ),
    )


def _word_axis(name: str, choices: tuple[str, ...], description: str, patches: Any) -> AxisContract:
    """An ``Allrun`` option among ``choices``, whose own effect on the case is ``patches(value)``."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value not in choices:
            raise TutorialRecordError(f"{name} axis: {value!r} is not one of {list(choices)}", code="axis_rule")
        return AxisResult(patches=patches(value))

    return AxisContract(name=name, value_kind="enum", unit=None, resolve=resolve, description=description)


def _scheme(key_path: tuple[str, ...], value: str, *, yields: bool = False) -> AxisPatch:
    return AxisPatch(document=_FV_SCHEMES, key_path=key_path, value=value, value_kind="string", yields=yields)


def _gradient_patches(value: str) -> tuple[AxisPatch, ...]:
    return tuple(_scheme(("gradSchemes", key), _GRADIENTS[value]) for key in _GRADIENT_KEYS)


def _convection_patches(value: str) -> tuple[AxisPatch, ...]:
    return (_scheme(("divSchemes", _UPWIND_KEY), "Gauss upwind"),) if value == "upwind" else ()


def _upstream_patches(value: str) -> tuple[AxisPatch, ...]:
    if value == "pointCellsLimited":
        return (_scheme(("gradSchemes", "limitedGrad"), "cellMDLimited pointCellsLeastSquares 1"),)
    if value == "stock":
        return (_scheme(("gradSchemes", "limitedGrad"), "leastSquares"),)
    if value == "sealed":
        # Upwind convection has no gradient to take: it wins, as in the Allrun.
        return (_scheme(("divSchemes", _UPWIND_KEY), "Gauss linearUpwind grad(activationTime)", yields=True),)
    return ()


def _conormal_stabilisation_axis(name: str) -> AxisContract:
    """``Allrun -conormalStabilisation``: the conormal magnitude as the implicit diffusion coefficient."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        return AxisResult(patches=(AxisPatch(
            document=ELECTRO_PROPERTIES, key_path=_COEFFS + ("eikonalConormalStabilisation",), value=value,
            value_kind="boolean",
        ),))

    return AxisContract(
        name=name, value_kind="boolean", unit=None, resolve=resolve,
        description=(
            "The conormal magnitude as the implicit diffusion coefficient (Allrun -conormalStabilisation): "
            "eikonalSolverCoeffs.eikonalConormalStabilisation. Unset, the key is the case's own (absent)."
        ),
    )


def _pe_axis(name: str) -> AxisContract:
    """``Allrun -PeL``: read by :func:`_radial_allrun`, which derives ``c0`` and the terminal time from it."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del value, staged_case_root  # read by the derivation
        return AxisResult()

    return AxisContract(
        name=name, value_kind="scalar", unit=None, exclusive_minimum=0, resolve=resolve,
        description=f"Pe_L = c0 L/sqrt(m) (Allrun -PeL): sets c0 and the verifier's terminalTime. Unset, {_ALLRUN_PE}.",
    )


def _case_scalar(staged_case_root: Path, key_path: tuple[str, ...]) -> float:
    from foamlib import FoamFile

    try:
        found = FoamFile(Path(staged_case_root) / ELECTRO_PROPERTIES).get(key_path)
    except (OSError, ValueError):
        found = None
    value = getattr(found, "value", found)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise TutorialRecordError(
            f"{ELECTRO_PROPERTIES} holds no positive number {'.'.join(key_path)} to derive c0 from (found {found!r})",
            code="axis_rule",
        )
    return float(value)


def _verifier_patch(key: str, value: Any, kind: str = "scalar") -> AxisPatch:
    return AxisPatch(
        document=ELECTRO_PROPERTIES, key_path=_VERIFIER + (key,), value=value, value_kind=kind, yields=True,
    )


def _junction_patches(radius: float, profile: str) -> tuple[AxisPatch, ...]:
    """The graph and coupler dictionaries the ``Allrun`` writes for a ball a coupler seeds."""
    def entry(path: tuple[str, ...], value: Any, kind: str) -> AxisPatch:
        return AxisPatch(document=ELECTRO_PROPERTIES, key_path=path, value=value, value_kind=kind, yields=True)

    graph = (
        ("conductionSystemSolver", "eikonalSolver1D", "enum"), ("graphFile", "purkinjeGraph", "word"),
        ("purkinjeCV", {"value": _PURKINJE_CV, "dimensions": [0, 1, -1, 0, 0, 0, 0]}, "dimensioned_scalar"),
        ("chi", 14000, "scalar"), ("cm", 0.01, "scalar"), ("vm1DRest", -0.084, "scalar"),
        ("rootStimulus.node", 0, "integer"), ("rootStimulus.startTime", 0.0, "scalar"),
        ("outputVariables.export", ["activationTime"], "word_list"), ("outputVariables.debug", [], "word_list"),
    )
    return (
        entry(_NETWORK + ("conductionSystemDomain",), "purkinjeGraphModel", "enum"),
        *(entry(_GRAPH_MODEL + tuple(key.split(".")), value, kind) for key, value, kind in graph),
        entry(_COUPLER + ("electroDomainCoupler",), "eikonalPvjCoupler", "enum"),
        entry(_COUPLER + ("conductionNetworkDomain",), "purkinjeNetwork", "word"),
        entry(_COUPLER + ("pvjRadius",), radius, "scalar"),
        entry(_COUPLER + ("seedProfile",), profile, "enum"),
        entry(_COUPLER + ("couplingMode",), "unidirectional", "enum"),
    )


def _radial_allrun() -> Derivation:
    """What the ``Allrun`` writes whatever its options, from ``PeL``, ``ballRatio``, ``axes`` and ``seedProfile``,
    stated or its defaults: ``c0`` from ``PeL``, the verifier's problem, which the case's dictionaries lack, and, for a
    ball a coupler seeds, the graph's junction."""

    def derive(stated: Mapping[str, Any], staged_case_root: Path) -> tuple[AxisPatch, ...]:
        pe = stated.get("PeL", _ALLRUN_PE)
        ball_ratio = stated.get("ballRatio", _ALLRUN_BALL_RATIO)
        axes = tuple(stated.get("axes", _ALLRUN_AXES))
        profile = stated.get("seedProfile")
        isotropic = all(item == 1 for item in axes)
        if not isotropic:
            profile = profile or "flat"
            if profile not in ("flat", "exact"):
                raise TutorialRecordError(
                    f"axes {list(axes)} make ellipsoids, which the coupler cannot seed: seedProfile is flat or exact, "
                    f"not {profile!r}", code="axis_rule",
                )
        profile = profile or _ALLRUN_SEED_PROFILE
        # m = sigma/(chi Cm) with the case's chi and Cm, and Pe = c0 L/sqrt(m)
        chi_cm = _case_scalar(staged_case_root, _COEFFS + ("chi",)) * _case_scalar(staged_case_root, _COEFFS + ("cm",))
        m = _SIGMA / chi_cm
        c0 = pe * math.sqrt(m) / _WALL_THICKNESS
        terminal_time = 2 * _WALL_THICKNESS / (c0 * math.sqrt(m))
        patches = (
            AxisPatch(
                document=ELECTRO_PROPERTIES, key_path=_COEFFS + ("c0",),
                value={"value": c0, "dimensions": [0, 0, -0.5, 0, 0, 0, 0]}, value_kind="dimensioned_scalar",
                yields=True,
            ),
            _verifier_patch("wallThickness", _WALL_THICKNESS), _verifier_patch("ballRatio", ball_ratio),
            _verifier_patch("terminalTime", terminal_time), _verifier_patch("sigma", _SIGMA),
            _verifier_patch("axes", list(axes), "vector3"), _verifier_patch("angle", _ANGLE),
        )
        if profile == "exact" or not isotropic:
            return patches + (_verifier_patch("seedProfile", profile, "enum"),)
        return patches + _junction_patches(ball_ratio * _WALL_THICKNESS, profile)

    return Derivation(
        name="radialAllrun", derive=derive,
        description=(
            "What the Allrun writes whatever its options, from PeL, ballRatio, axes and seedProfile, stated or its "
            f"defaults ({_ALLRUN_PE}, {_ALLRUN_BALL_RATIO:g}, {list(_ALLRUN_AXES)}, {_ALLRUN_SEED_PROFILE}): "
            "c0 = PeL sqrt(m)/L with m = sigma/(chi Cm) of the case, the verifier's wallThickness, ballRatio, "
            "terminalTime = 2 L/(c0 sqrt(m)), sigma, axes and angle and, for the ball a coupler seeds (axes 1 1 1, "
            "seedProfile flat, front or curvedFront), the graph model and eikonalPvjCoupler with pvjRadius = "
            "ballRatio L; for seedProfile exact, or axes other than 1 1 1 (seedProfile flat unless stated, flat or "
            "exact only), the verifier holds the ball with that seedProfile and no graph or coupler is written. A "
            "study's own value replaces each."
        ),
    )


SIGNATURE = CaseSignature(
    selections={
        electro_slot("myocardiumSolver"): "eikonalSolver",
        electro_slot("eikonalSolverCoeffs.verificationModel.type"): "manufacturedRadialEikonalVerifier",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="manufacturedEikonal1D3DSphere",
    native_case_relpath="manufacturedSolutions/eikonal/coupled1D3DSphere",
    signature=SIGNATURE,
    axes=(
        _cells_across_wall_axis("numberCells"),
        gmsh_seed_axis("seed", gmsh_step_id="gmsh"),
        _pe_axis("PeL"),
        _ball_ratio_axis("ballRatio"),
        _word_axis(
            "seedProfile", _SEED_PROFILES,
            f"The seed time of the ball cells, one of {list(_SEED_PROFILES)} (Allrun -seedProfile): flat, front or "
            "curvedFront through one terminal of the graph and the coupler, which read constant/purkinjeGraph, the case "
            "folder's (the Allrun writes it from PeL, this record does not), or exact, the ball held by the verifier at "
            f"the exact field with no graph. Unset, {_ALLRUN_SEED_PROFILE} (flat with axes other than 1 1 1).",
            lambda value: (),
        ),
        _axes_axis("axes"),
        _word_axis(
            "convection", _CONVECTIONS,
            f"The convection scheme, one of {list(_CONVECTIONS)} (Allrun -convection): upwind sets "
            f"fvSchemes divSchemes.{_UPWIND_KEY} to Gauss upwind, linearUpwind leaves the case's own.",
            _convection_patches,
        ),
        _word_axis(
            "gradient", tuple(_GRADIENTS),
            f"The scheme of grad(activationTime), one of {list(_GRADIENTS)} (Allrun -gradient): "
            f"{', '.join(f'{name} {scheme}' for name, scheme in _GRADIENTS.items())}. Unset, sealed, the case's own.",
            _gradient_patches,
        ),
        _word_axis(
            "upstream", _UPSTREAMS,
            f"The gradient of the upstream face value, one of {list(_UPSTREAMS)} (Allrun -upstream): stockLimited, the "
            "case's own; pointCellsLimited and stock set gradSchemes.limitedGrad; sealed takes grad(activationTime) in "
            f"divSchemes.{_UPWIND_KEY}, which convection upwind replaces.", _upstream_patches,
        ),
        _conormal_stabilisation_axis("conormalStabilisation"),
    ),
    derivations=(_radial_allrun(),),
    workflow_steps=(
        *gmsh_route(
            "radial.geo.template", "radial.msh", "myocardium", allrun_seed=_ALLRUN_SEED,
            allrun_arguments=_GMSH_ARGUMENTS,
        ),
        WorkflowStep(
            # The verifier's conductivity at the cell centres.
            step_id="setManufacturedFields", command=("setManufacturedFields",), consumes=(ELECTRO_PROPERTIES,),
            produces=("0/Conductivity",),
        ),
        solve_step(
            (WITH_DEFAULT_VALUES, "postProcessing/radial_errors.dat"), consumes=("0/activationTime", "0/Conductivity"),
        ),
    ),
)
