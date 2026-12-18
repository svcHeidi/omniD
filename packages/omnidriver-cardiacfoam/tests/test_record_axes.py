"""Every axis and derivation of every record that plans without a mesh input, through ``plan --strict`` on the
record's fixture case. A study option mirrors an option of the native ``Allrun``, so each row states what that
``Allrun`` makes of the same options (a value read back from the staged case on disk, a command of the planned
workflow, a mesh's cell counts) and what it refuses; the numbers the ``Allrun`` computes are written from its own
formulas. Every axis of every record says, as ``describe`` shows it, what it sets. Records that take a mesh are
previewed by ``test_idealized_heart_records``, and the files an option only links are ``test_record_variants``'.
Nothing runs a solver."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.cardiacfoam.records.manufactured_solution_axes import case_value
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
ELECTRO, MYOCARDIUM, IONIC, CONDUCTION, TORSO, ECG = (
    f"constant/{name}Properties" for name in ("electro", "myocardium", "ionic", "conductionSystem", "torso", "ecg")
)
CONTROL, SCHEMES, SOLUTION, MESH = "system/controlDict", "system/fvSchemes", "system/fvSolution", "system/blockMeshDict"
LAYERED = f"{MESH}.layered"
DELTA_T, END_TIME, WRITE_INTERVAL = (f"{CONTROL}:{key}" for key in ("deltaT", "endTime", "writeInterval"))
VERIFIER, ECG_VERIFIER, SAMPLING = f"{MYOCARDIUM}:verificationModel", f"{ECG}:ECG.verificationModel", f"{ECG}:ECG.sampling"
VERIFIER_N, SEED_PROFILE, REFERENCE = f"{VERIFIER}.N", f"{VERIFIER}.seedProfile", f"{ECG_VERIFIER}.reference"
COUPLING, GRAPH = f"{CONDUCTION}:purkinjeNetwork.coupling", f"{CONDUCTION}:purkinjeNetwork.graphFile"
GRADIENT, LIMITED_GRAD = f"{SCHEMES}:gradSchemes.grad(activationTime)", f"{SCHEMES}:gradSchemes.limitedGrad"
UPWIND = f"{SCHEMES}:divSchemes.div(phiU,activationTime)"
RELAXATION = f'{SOLUTION}:relaxationFactors.equations."activationTime.*"'
OUTER_CORRECTORS, SEALED = f"{SOLUTION}:PIMPLE.nOuterCorrectors", f"{MYOCARDIUM}:sealedHeartBoundary"
C0_DIMENSIONS = [0, 0, -0.5, 0, 0, 0, 0]

BIDOMAIN, BATH, PSEUDO_ECG, EIKONAL_ECG = (
    "manufacturedBidomain", "manufacturedBathBidomain", "manufacturedMonodomainPseudoECG", "manufacturedEikonalECG",
)
BIDOMAIN_SHELL, MONODOMAIN_SHELL, BATH_SHELL, EIKONAL_SHELL, LEAD_FIELD_SHELL = (
    "manufacturedBidomainShell", "manufacturedMonodomainShell", "manufacturedBathBidomainShell",
    "manufacturedEikonalShell", "manufacturedLeadFieldECGShell",
)
LEAD_FIELD, COUPLED, COUPLED_SHELL, RADIAL, CABLE = (
    "manufacturedLeadFieldECG", "manufacturedMonodomain1D3D", "manufacturedMonodomain1D3DShell",
    "manufacturedEikonal1D3DSphere", "cable1DRestitution",
)
NIEDERER, NIEDERER_BIDOMAIN, NIEDERER_EIKONAL = "niederer2011", "niederer2011Bidomain", "niederer2011Eikonal"
TIMED_SHELLS = (BIDOMAIN_SHELL, MONODOMAIN_SHELL, BATH_SHELL)


def at(document: str, key: str) -> str:
    return f"{document}:{key}"


def _meshes(n: int) -> dict[str, int]:
    """``-N``: the top-level ``N`` of every box ``blockMeshDict``, whichever ``-dim`` the Allrun then meshes."""
    return {at(f"{MESH}.{dimension}D", "N"): n for dimension in (1, 2, 3)}


def _times(end_time: float, delta_t: float) -> dict[str, float]:
    """``-endTime`` (which is also the write interval) and the time step."""
    return {END_TIME: end_time, WRITE_INTERVAL: end_time, DELTA_T: delta_t}


def _grads(*fields: str) -> dict[str, str]:
    """``-wallGradient stock``: each potential's gradient and its first component are ``leastSquares``."""
    return {f"{SCHEMES}:gradSchemes.grad({field}{part})": "leastSquares" for field in fields for part in ("", ".component(0)")}


def _hex(dimension: str) -> dict[str, str]:
    return {"mesh": f"blockMesh -dict system/blockMeshDict.{dimension}"}


def _gmsh(name: str, template: str | None = None, **constants) -> dict[str, str]:
    """``gmsh`` as ``Allrun -mesh tet`` runs it: ``<template>`` into ``<name>.msh`` with its ``-setnumber`` constants."""
    command = f"gmsh -o {name}.msh -format msh2 -3 {template or name + '.geo.template'}"
    return {"gmsh": command + "".join(f" -setnumber {key} {value!r}" for key, value in constants.items())}


def _tet(name: str, n: int, seed: int, template: str | None = None) -> dict[str, str]:
    """``-mesh tet -N n -seed seed``: gmsh's lc is 1/N."""
    return _gmsh(name, template, lc=1 / n, seed=seed)


def _id(record: str, study: dict) -> str:
    options = ",".join(f"{key.rpartition(':')[2]}={value!r}" for key, value in study.items())
    return f"{record}[{options[:70]}]"


def _case(record: str, study: dict, **expected):
    return pytest.param(record, study, expected, id=_id(record, study))


def _refusal(record: str, study: dict, pattern: str):
    return pytest.param(record, study, pattern, id=_id(record, study))


def _not_one_of(record: str, **words: str) -> list:
    return [_refusal(record, {name: word}, f"'{word}' is not one of") for name, word in words.items()]


TET = {"mesh": "tet"}
BOX = [
    # -dim: the solver's dimension and the mesh dictionary blockMesh reads (the eikonal solver has no dimension key).
    _case(BIDOMAIN, {"dimension": "1D"}, values={f"{IONIC}:dimension": '"1D"'}, commands=_hex("1D")),
    _case(BATH, {"dimension": "2D"}, values={f"{IONIC}:dimension": '"2D"'}, commands=_hex("2D")),
    _case(PSEUDO_ECG, {"dimension": "2D", "field": "fda"}, values={f"{IONIC}:dimension": '"2D"'}, commands=_hex("2D")),
    _case(EIKONAL_ECG, {"dimension": "1D"}, commands=_hex("1D")),
    *[
        _case(record, {**TET, "dimension": "3D"}, values={f"{IONIC}:dimension": '"3D"'})
        for record in (BIDOMAIN, BATH, PSEUDO_ECG)
    ],
    # -N, hex: N in every blockMeshDict, deltaT = endTime/ceil(endTime/(0.00892857 (10/N)^2)) for endTime 0.2; the
    # eikonal case is steady, with no time step to follow N.
    *[_case(BIDOMAIN, {"numberCells": n}, values={**_meshes(n), DELTA_T: 0.2 / steps}) for n, steps in ((10, 23), (80, 1434))],
    _case(PSEUDO_ECG, {"numberCells": 40}, values={**_meshes(40), DELTA_T: 0.2 / 359}),
    _case(BATH, {"numberCells": 10}, values={**_meshes(10), DELTA_T: 0.2 / 23}),
    _case(EIKONAL_ECG, {"numberCells": 40}, values={**_meshes(40), DELTA_T: 1}),
    # -mesh tet -N -seed: N 20 and seed 1 unless given; no blockMeshDict is written; deltaT follows N.
    *[
        _case(record, TET, commands=_tet(name, 20, 1))
        for record, name in ((BIDOMAIN, "box"), (BATH, "three_domain_box"), (PSEUDO_ECG, "box"), (EIKONAL_ECG, "box"))
    ],
    _case(
        BIDOMAIN, {**TET, "tetNumberCells": 40, "seed": 3}, values={at(f"{MESH}.3D", "N"): 20, DELTA_T: 0.2 / 359},
        commands=_tet("box", 40, 3),
    ),
    _case(BATH, {**TET, "tetNumberCells": 10, "seed": 5}, values={DELTA_T: 0.2 / 23}, commands=_tet("three_domain_box", 10, 5)),
    _case(PSEUDO_ECG, {**TET, "tetNumberCells": 40, "seed": 3}, values={DELTA_T: 0.2 / 359}, commands=_tet("box", 40, 3)),
    _case(EIKONAL_ECG, {**TET, "tetNumberCells": 40, "seed": 7}, values={DELTA_T: 1}, commands=_tet("box", 40, 7)),
    # -errorField writes the cell centres to the final time.
    _case(
        EIKONAL_ECG, {"mesh": "tet-errorLocalisation", "tetNumberCells": 40},
        commands={"writeCellCentres": "postProcess -func writeCellCentres -latestTime"},
    ),
    # -dt and -endTime are the case's own keys; without -dt the Allrun derives deltaT from N and endTime.
    _case(BIDOMAIN, {f"{CONTROL}:endTime": 0.05}, values={DELTA_T: 0.05 / 23, WRITE_INTERVAL: 0.05}),
    _case(BIDOMAIN, {"numberCells": 40, f"{CONTROL}:endTime": 0.05}, values={DELTA_T: 0.05 / 90, WRITE_INTERVAL: 0.05}),
    _case(
        BIDOMAIN, {"numberCells": 40, f"{CONTROL}:endTime": 0.02, f"{CONTROL}:deltaT": 0.0005},
        values={DELTA_T: 0.0005, WRITE_INTERVAL: 0.02},
    ),
    # -field: the pseudo-ECG reference matches the field. -template sine samples 0 to 2 by 0.01.
    _case(PSEUDO_ECG, {"field": "fda"}, values={f"{ECG_VERIFIER}.anisotropic": False}),
    _case(
        EIKONAL_ECG, {"template": "sine"},
        values={
            f"{SAMPLING}.start": 0.0, f"{SAMPLING}.end": 2.0, f"{SAMPLING}.deltaT": 0.01, f"{ECG_VERIFIER}.template": "sine",
        },
    ),
    _case(EIKONAL_ECG, {"template": "singleEvent"}, values={f"{ECG_VERIFIER}.template": "singleEvent"}),
    # -variant: the verifier's bath boundary, beside the torsoProperties link.
    _case(BATH, {"variant": "electrodePair"}, values={f"{VERIFIER}.fdaBathVariant": "electrodePair"}),
]

BOX_REFUSALS = [
    *[
        _refusal(record, {"dimension": "4D"}, "'dimension': '4D' is not one of")
        for record in (BIDOMAIN, BATH, PSEUDO_ECG, EIKONAL_ECG)
    ],
    _refusal(PSEUDO_ECG, {"dimension": "2D"}, "3D only"),  # -field anisotropic is 3D only
    _refusal(PSEUDO_ECG, {"field": "rotated"}, "rotated.*anisotropic.*fda"),
    *_not_one_of(EIKONAL_ECG, template="square"),
    _refusal(EIKONAL_ECG, {"electrodes": "three"}, "ecgProperties.three"),
    _refusal(EIKONAL_ECG, {"conductivity": "weird"}, "myocardiumProperties.weird"),
    _refusal("ionicHeterogeneity", {"variant": "bogus"}, "ionicProperties.bogus"),
    # The eikonal solver has no dimension key: -dim only picks blockMesh's dictionary, which a tet route never reads.
    *[
        _refusal(EIKONAL_ECG, {"mesh": route, "dimension": "3D"}, f"'dimension'.*step 'mesh'.*'{EIKONAL_ECG}' does not run")
        for route in ("tet", "tet-errorLocalisation")
    ],
    *[  # -mesh tet is 3D only
        _refusal(record, {**TET, "dimension": "2D", **study}, "(?i)tet.*3D|3D.*tet")
        for record, study in ((BIDOMAIN, {}), (BATH, {}), (PSEUDO_ECG, {"field": "fda"}))
    ],
    # -N and -seed are positive integers; -seed and the tet -N belong to gmsh, which only the tet route runs.
    _refusal(BIDOMAIN, {"numberCells": 0}, "must be more than 0"),
    _refusal(BIDOMAIN, {**TET, "tetNumberCells": 0}, "must be more than 0"),
    _refusal(BIDOMAIN, {**TET, "tetNumberCells": -3}, "must be more than 0"),
    _refusal(BIDOMAIN, {**TET, "tetNumberCells": True}, "must be an integer"),
    _refusal(BIDOMAIN, {**TET, "seed": 0}, "must be more than 0"),
    _refusal(BIDOMAIN, {**TET, "numberCells": 40, "tetNumberCells": 20}, "are one Allrun -N"),
    _refusal(BIDOMAIN, {"seed": 3}, "does not run"),
    _refusal(BIDOMAIN, {"tetNumberCells": 40}, "does not run"),
    _refusal(BIDOMAIN, {"ionicModel": "TWorld"}, "'ionicModel' is neither a 'document:dotted.path' key nor an axis"),
]

SHELL_TET = {**TET, "tetNumberCells": 10, "seed": 3}
SHELLS = [
    # -N on the hex cubed sphere: N in blockMeshDict (a multiple of 4) and the verifier; N 8 takes 15 steps of 0.2.
    *[
        _case(record, {"numberCells": 8}, values={at(MESH, "N"): 8, VERIFIER_N: 8, DELTA_T: 0.2 / 15})
        for record in TIMED_SHELLS
    ],
    _case(EIKONAL_SHELL, {"numberCells": 8}, values={at(MESH, "N"): 8, VERIFIER_N: 8}),
    _case(LEAD_FIELD_SHELL, {"numberCells": 8}, values={at(MESH, "N"): 8}),
    # -mesh tet -N 10 -seed 3: the verifier's N is 10, deltaT is 0.2/23.
    *[
        _case(record, SHELL_TET, values={VERIFIER_N: 10, DELTA_T: 0.2 / 23}, commands=_tet("shell", 10, 3))
        for record in TIMED_SHELLS
    ],
    _case(EIKONAL_SHELL, SHELL_TET, values={VERIFIER_N: 10}, commands=_tet("shell", 10, 3)),
    _case(LEAD_FIELD_SHELL, SHELL_TET, commands=_tet("shell", 10, 3)),
    # -wallGradient: sealed, the case's own, is sealedWallLeastSquares; stock is leastSquares.
    _case(BIDOMAIN_SHELL, {"wallGradient": "sealed"}, values={f"{SCHEMES}:gradSchemes.grad(Vm)": "sealedWallLeastSquares"}),
    *[
        _case(record, {"wallGradient": "stock"}, values=_grads(*fields))
        for record, fields in (
            (BIDOMAIN_SHELL, ("Vm", "phiE")), (MONODOMAIN_SHELL, ("Vm",)), (BATH_SHELL, ("Vm", "phiE")),
            (EIKONAL_SHELL, ("activationTime",)),
        )
    ],
    # -dt and -endTime; N 8 and endTime 0.1 take 8 steps. Without -N the Allrun meshes at the case's N, 12, where
    # endTime 0.05 takes 9 steps, and -dt needs no N at all.
    *[_case(record, {"dt": 0.001}, values={DELTA_T: 0.001}) for record in TIMED_SHELLS],
    *[_case(record, {"numberCells": 8, "endTime": 0.1}, values=_times(0.1, 0.1 / 8)) for record in TIMED_SHELLS],
    _case(BATH_SHELL, {"numberCells": 8, "dt": 0.002, "endTime": 0.1}, values=_times(0.1, 0.002)),
    *[_case(record, {"endTime": 0.05}, values=_times(0.05, 0.05 / 9)) for record in TIMED_SHELLS],
    *[_case(record, {"endTime": 0.05, "dt": 0.001}, values=_times(0.05, 0.001)) for record in TIMED_SHELLS],
    _case(BIDOMAIN_SHELL, {"phiTolerance": 1e-12}, values={f'{SOLUTION}:solvers."phiE|phiEFinal".tolerance': 1e-12}),
    # The bath shell: -outer grounded takes the c0 of -parameterSet, 0.1 or -0.05 for alternate.
    _case(
        BATH_SHELL, {"outer": "grounded"},
        values={f"{VERIFIER}.outerClosure": "grounded", f"{TORSO}:groundPatches.outer": 0.1},
    ),
    _case(
        BATH_SHELL, {"outer": "grounded", "parameterSet": "alternate"},
        values={f"{VERIFIER}.parameterSet": "alternate", f"{TORSO}:groundPatches.outer": -0.05},
    ),
    _case(
        BATH_SHELL,
        {"interface": "distanceWeightedHarmonic", "trace": "global", "predictorCorrector": "no", "outerCorrectors": 3},
        values={
            at(TORSO, "interfaceConductivityInterpolation"): "distanceWeightedHarmonic",
            at(MYOCARDIUM, "bathHeartPhiETrace"): "global", at(MYOCARDIUM, "bathPredictorCorrector"): False,
            OUTER_CORRECTORS: 3,
        },
    ),
    # The eikonal shell: -formulation, -iterations, -exactStart, -c0, -conormalStabilisation, -pinnedRadius, -relaxation
    # x|none, -eigenvalues, -fibreAngles "a b" (written (a b 0)), -template sine with -ecg.
    _case(
        EIKONAL_SHELL,
        {
            "formulation": "explicit", "iterations": 500, "exactStart": True, "c0": 2.5, "conormalStabilisation": True,
            "pinnedRadius": 0.2,
        },
        values={
            at(MYOCARDIUM, "eikonalAdvectionDiffusionApproach"): False, OUTER_CORRECTORS: 500,
            f"{VERIFIER}.initialiseExact": True,
            at(MYOCARDIUM, "c0"): (2.5, C0_DIMENSIONS), at(MYOCARDIUM, "eikonalConormalStabilisation"): True,
            f"{VERIFIER}.pinnedRadius": 0.2,
        },
    ),
    _case(EIKONAL_SHELL, {"relaxation": "0.5"}, values={RELAXATION: 0.5}),
    _case(EIKONAL_SHELL, {"relaxation": "none"}, values={at(SOLUTION, "relaxationFactors"): None}),
    _case(
        EIKONAL_SHELL, {"eigenvalues": [1, 2, 3], "fibreAngles": [60, -120]},
        values={f"{VERIFIER}.conductivityEigenvalues": [1, 2, 3], f"{VERIFIER}.fibreAngles": [60, -120, 0]},
    ),
    _case(
        EIKONAL_SHELL, {"ecg": True, "template": "sine"},
        values={
            f"{SAMPLING}.start": 0.0, f"{SAMPLING}.end": 2.0, f"{SAMPLING}.deltaT": 0.01, f"{ECG_VERIFIER}.template": "sine",
            f"{ECG_VERIFIER}.referenceQuadratureOrder": 192, f"{ECG_VERIFIER}.checkQuadratureOrders": [48, 96, 128],
        },
    ),
    _case(EIKONAL_SHELL, {"ecg": True, "template": "singleEvent"}, values={f"{ECG_VERIFIER}.template": "singleEvent"}),
]

SHELL_REFUSALS = [
    *[_refusal(record, {"numberCells": 6}, "multiple of 4") for record in (*TIMED_SHELLS, EIKONAL_SHELL, LEAD_FIELD_SHELL)],
    *[_refusal(record, {"wallGradient": "fancy"}, "'fancy' is not one of") for record in (BIDOMAIN_SHELL, EIKONAL_SHELL)],
    *_not_one_of(EIKONAL_SHELL, formulation="implicit"),
    *_not_one_of(BATH_SHELL, parameterSet="other", interface="harmonic", trace="local", predictorCorrector="maybe"),
    _refusal(EIKONAL_SHELL, {"relaxation": "fast"}, "neither a positive number nor none"),
    _refusal(EIKONAL_SHELL, {"relaxation": 0.5}, "must be a string"),  # the axis takes a number or none as text
    _refusal(EIKONAL_SHELL, {"relaxation": "0"}, "neither a positive number nor none"),
    _refusal(EIKONAL_SHELL, {"fibreAngles": [60, -120]}, "fibreAngles needs eigenvalues"),
    _refusal(EIKONAL_SHELL, {"eigenvalues": [1, 2, 3], "fibreAngles": [60, -120, 0]}, "takes two angles"),
    _refusal(EIKONAL_SHELL, {"eigenvalues": [1, 2, 3], "ecg": True}, "eigenvalues does not apply"),
    _refusal(EIKONAL_SHELL, {"template": "sine"}, "template needs ecg"),
    _refusal(EIKONAL_SHELL, {"ecg": True, "template": "square"}, "'square' is not one of"),
    _refusal(EIKONAL_SHELL, {"pinnedRadius": 0}, "must be more than 0"),
    _refusal(BATH_SHELL, {"outerCorrectors": 0}, "must be more than 0"),
    _refusal(BATH_SHELL, {"outer": "floating"}, "insulated.*grounded|grounded.*insulated"),
    _refusal(BIDOMAIN_SHELL, {"phiTolerance": 0}, "must be more than 0"),
    _refusal(BIDOMAIN_SHELL, {"dt": 0}, "must be more than 0"),
    _refusal(BIDOMAIN_SHELL, {**TET, "tetNumberCells": 10, "numberCells": 8}, "are one Allrun -N"),
]

# The 1D Purkinje graph joined to the 3D tissue. The cube: -N takes the graph nodes<N+1> unless -graph names one, and
# deltaT = 0.1/ceil(0.1/(0.008971136 (10/N)^2)). The shell: -coupling, -rPvj, -kernel, -radius, -dt, -endTime, -N.
COUPLED_ROWS = [
    _case(COUPLED, {"numberCells": 10}, values={at(f"{MESH}.3D", "N"): 10, DELTA_T: 0.1 / 12, GRAPH: "purkinjeGraph.nodes011"}),
    _case(COUPLED, {"numberCells": 10, "graphFile": "purkinjeGraph.nodes021"}, values={GRAPH: "purkinjeGraph.nodes021"}),
    _case(COUPLED, {"graphFile": "purkinjeGraph.nodes011"}, values={GRAPH: "purkinjeGraph.nodes011"}),
    _case(COUPLED, {f"{CONTROL}:endTime": 0.05}, values={DELTA_T: 0.05 / 23, WRITE_INTERVAL: 0.05}),
    _case(COUPLED_SHELL, {}, values={f"{COUPLING}.verificationModel.reference": "continuum"}),
    _case(
        COUPLED_SHELL, {"coupling": "bidirectional", "rPvj": 2.5, "kernel": "gaussian", "radius": 0.3, "dt": 0.001},
        values={
            f"{COUPLING}.couplingMode": "bidirectional", f"{COUPLING}.rPvj": 2.5, f"{COUPLING}.pvjKernel": "gaussian",
            f"{COUPLING}.pvjRadius": 0.3, DELTA_T: 0.001,
        },
    ),
    _case(  # N 10 and endTime 0.05 take 6 steps
        COUPLED_SHELL, {"numberCells": 10, "endTime": 0.05, "seed": 4}, values={VERIFIER_N: 10, **_times(0.05, 0.05 / 6)},
        commands=_tet("shell", 10, 4),
    ),
    _case(COUPLED_SHELL, {"endTime": 0.05}, values={END_TIME: 0.05, WRITE_INTERVAL: 0.05}),
    _case(COUPLED_SHELL, {"endTime": 0.05, "dt": 0.001}, values=_times(0.05, 0.001)),
]

COUPLED_REFUSALS = [
    _refusal(COUPLED, {"numberCells": 7}, "purkinjeGraph.nodes008"),
    _refusal(COUPLED, {"graphFile": "purkinjeGraph.nodes999"}, "purkinjeGraph.nodes999"),
    *_not_one_of(COUPLED_SHELL, coupling="mutual", kernel="box"),
    _refusal(COUPLED_SHELL, {"rPvj": 0}, "must be more than 0"),
    _refusal(COUPLED_SHELL, {"radius": -1}, "must be more than 0"),
]


def _radial(pe: float = 46, ball_ratio: float = 0.25) -> dict[str, object]:
    """What the Allrun writes from ``-PeL`` and ``-ballRatio``: wall L = 0.0131 m, m = sigma/1400 with sigma 0.4978 (chi
    Cm of the case), c0 = PeL sqrt(m)/L, terminalTime = 2 L/(c0 sqrt(m)), and the ball's radius ballRatio L."""
    wall, sigma = 0.0131, 0.4978
    root_m = (sigma / 1400) ** 0.5
    c0 = pe * root_m / wall
    verifier = {"wallThickness": wall, "ballRatio": ball_ratio, "sigma": sigma, "terminalTime": 2 * wall / (c0 * root_m)}
    return {
        at(MYOCARDIUM, "c0"): (c0, C0_DIMENSIONS), f"{COUPLING}.pvjRadius": ball_ratio * wall,
        **{f"{VERIFIER}.{key}": value for key, value in verifier.items()},
    }


def _ball(ratio: float = 0.25, n: int = 10, seed: int = 1, axes: tuple = (1, 1, 1)) -> dict[str, str]:
    """The radial mesh: ``Ro = L (1 + ballRatio)``, ``lc = L/N`` (L = 0.0131 m), the axes the template turns by 0.7."""
    constants = dict(Ro=0.0131 * (1 + ratio), lc=0.0131 / n, seed=seed, ax=axes[0], ay=axes[1], az=axes[2], angle=0.7)
    return {"gmsh": _gmsh("radial", **constants)["gmsh"] + " -nt 1"}


RADIAL_ROWS = [
    _case(RADIAL, {}, values={**_radial(), f"{COUPLING}.seedProfile": "front"}, commands=_ball()),
    _case(RADIAL, {"PeL": 30}, values=_radial(pe=30)),
    _case(RADIAL, {"numberCells": 20}, commands=_ball(n=20)),
    _case(RADIAL, {"seed": 3}, commands=_ball(seed=3)),
    _case(RADIAL, {"ballRatio": 0.5}, values=_radial(ball_ratio=0.5), commands=_ball(ratio=0.5)),
    _case(RADIAL, {"seedProfile": "curvedFront"}, values={f"{COUPLING}.seedProfile": "curvedFront"}),
    _case(RADIAL, {"seedProfile": "exact"}, values={SEED_PROFILE: "exact"}),
    # -axes: gmsh turns the axes, and the verifier holds the ellipsoidal ball (seedProfile flat unless exact).
    _case(
        RADIAL, {"axes": [1, 2, 1]}, values={f"{VERIFIER}.axes": [1, 2, 1], SEED_PROFILE: "flat"},
        commands=_ball(axes=(1, 2, 1)),
    ),
    _case(RADIAL, {"axes": [1, 2, 1], "seedProfile": "exact"}, values={SEED_PROFILE: "exact"}),
    _case(RADIAL, {"convection": "upwind"}, values={UPWIND: "Gauss upwind"}),
    *[
        _case(RADIAL, {"gradient": word}, values={GRADIENT: scheme})
        for word, scheme in (
            ("stock", "leastSquares"), ("gaussLinear", "Gauss linear"), ("pointCells", "pointCellsLeastSquares"),
        )
    ],
    _case(RADIAL, {"upstream": "pointCellsLimited"}, values={LIMITED_GRAD: "cellMDLimited pointCellsLeastSquares 1"}),
    _case(RADIAL, {"upstream": "stock"}, values={LIMITED_GRAD: "leastSquares"}),
    _case(RADIAL, {"upstream": "sealed"}, values={UPWIND: "Gauss linearUpwind grad(activationTime)"}),
    _case(RADIAL, {"upstream": "sealed", "convection": "upwind"}, values={UPWIND: "Gauss upwind"}),  # upwind has no gradient
    _case(RADIAL, {"conormalStabilisation": True}, values={at(MYOCARDIUM, "eikonalConormalStabilisation"): True}),
]

RADIAL_REFUSALS = [
    *_not_one_of(RADIAL, seedProfile="bogus", convection="central", gradient="green", upstream="central"),
    _refusal(RADIAL, {"axes": [1, -2, 1]}, "three positive numbers"),
    _refusal(RADIAL, {"axes": [1, 2, 1], "seedProfile": "front"}, "flat or exact"),
    _refusal(RADIAL, {"PeL": 0}, "must be more than 0"),
]

# -problem layered meshes and zones the layered torso from the .layered dictionaries (or template), gives the verifier
# its layer interfaces, and takes (b - a) N whole cells across each torso layer [a, b] of -1 -0.5 0 | 1 1.5 2.
LAYER_CELLS = ("nOuterLeft", "nInnerLeft", "nInnerRight", "nOuterRight")
LAYERED_COMMANDS = {
    "mesh": "blockMesh -dict system/blockMeshDict.layered", "topoSet": "topoSet -dict system/topoSetDict.layered",
    "setConductivity": "setTorsoOrganConductivityField -dict system/setTorsoOrganConductivityFieldDict.layered",
}
LEAD_FIELD_ROWS = [
    _case(LEAD_FIELD, {"numberCells": 6}, values={at(MESH, "N"): 6, at(LAYERED, "N"): 6}),
    _case(LEAD_FIELD, {**TET, "tetNumberCells": 6, "seed": 2}, commands=_tet("box", 6, 2, "three_domain_box.geo.template")),
    _case(LEAD_FIELD, {"problem": "wallCurrent"}, values={REFERENCE: "wallCurrent"}),
    _case(
        LEAD_FIELD, {"problem": "layered"}, values={REFERENCE: "layered", f"{ECG_VERIFIER}.layerInterfaces": [-0.5, 1.5]},
        commands=LAYERED_COMMANDS,
    ),
    _case(
        LEAD_FIELD, {"problem": "layered", **TET, "tetNumberCells": 5}, commands=_tet("box", 5, 1, "layered_box.geo.template"),
    ),
    _case(
        LEAD_FIELD, {"problem": "layered", "alpha": 0.02},
        values={f"{TORSO}:surfaceCurrentPatches.xMin": -0.02, f"{TORSO}:surfaceCurrentPatches.xMax": 0.02},
    ),
    *[
        _case(LEAD_FIELD, {"problem": "layered", "numberCells": n}, values={at(LAYERED, key): n // 2 for key in LAYER_CELLS})
        for n in (4, 10)
    ],
]

LEAD_FIELD_REFUSALS = [
    *_not_one_of(LEAD_FIELD, problem="bogus"),
    _refusal(LEAD_FIELD, {"alpha": 0.02}, "alpha applies to problem layered only"),
    _refusal(LEAD_FIELD, {"alpha": 0}, "alpha applies to problem layered only"),
    _refusal(LEAD_FIELD, {"problem": "layered", "numberCells": 5}, "whole number of cells"),
    _refusal(LEAD_FIELD, {"conductivity": "weird"}, "monodomain.weird"),
    _refusal(LEAD_FIELD, {"myocardium": "eikonal"}, "eikonal.anisotropic"),
]

# The Niederer slab, 20 x 3 x 7 mm: -dx gives L/dx cells along each edge, whole; the tet route has no Allrun, and gmsh's
# lc is tetDx (metres) or the template's own.
TET_SLAB = "gmsh -o slab.msh -format msh2 -3 setup/studies/tetConvergence/slab.geo.template"
SET_CONDUCTIVITY = "setExprFields -dict system/setExprFieldsDict"
NIEDERER_ROWS = [
    _case(NIEDERER, {"dx": 5e-4}, cells=(MESH, (40, 6, 14))),
    _case(NIEDERER, {"dx": 1e-3}, cells=(MESH, (20, 3, 7))),
    _case(NIEDERER_BIDOMAIN, {"dx": 5e-4}, values={at(MESH, "_nx"): 40, at(MESH, "_ny"): 6, at(MESH, "_nz"): 14}),
    _case(NIEDERER_EIKONAL, {"dx": 1e-3}, values={at(MESH, "_nx"): 20, at(MESH, "_ny"): 3, at(MESH, "_nz"): 7}),
    _case(NIEDERER, TET, commands={"gmsh": TET_SLAB}),
    _case(NIEDERER, {**TET, "tetDx": 4e-4}, commands={"gmsh": f"{TET_SLAB} -setnumber lc 0.0004"}),
    _case(NIEDERER_BIDOMAIN, {"dt": 2e-5, "endTime": 0.01}, values=_times(0.01, 2e-5)),
    # -fibres, -wall (sealedWall: the case's own), -c0, -tolerance, -relaxation, -iterations.
    _case(NIEDERER_EIKONAL, {}, commands={"setConductivity": f"{SET_CONDUCTIVITY}.aligned"}),
    _case(NIEDERER_EIKONAL, {"fibres": "rotated"}, commands={"setConductivity": f"{SET_CONDUCTIVITY}.rotated"}),
    _case(NIEDERER_EIKONAL, {"wall": "default"}, values={SEALED: False, GRADIENT: "leastSquares"}),
    _case(NIEDERER_EIKONAL, {"wall": "sealedFlux"}, values={SEALED: True, GRADIENT: "leastSquares"}),
    _case(NIEDERER_EIKONAL, {"wall": "sealedWall"}, values={SEALED: True, GRADIENT: "sealedWallLeastSquares"}),
    _case(NIEDERER_EIKONAL, {"c0": 80}, values={at(MYOCARDIUM, "c0"): (80.0, C0_DIMENSIONS)}),
    _case(
        NIEDERER_EIKONAL, {"tolerance": 1e-6, "relaxation": 0.6, "iterations": 500},
        values={f"{SOLUTION}:PIMPLE.residualControl.activationTime.tolerance": 1e-6, RELAXATION: 0.6, OUTER_CORRECTORS: 500},
    ),
]

NIEDERER_REFUSALS = [
    _refusal(NIEDERER, {"dx": 3e-4}, "does not evenly divide"),
    _refusal(NIEDERER, {"tetDx": 4e-4}, "does not run"),
    _refusal(NIEDERER, {**TET, "tetDx": 0}, "must be more than 0"),
    _refusal(NIEDERER_BIDOMAIN, {"dx": 4e-4}, "does not evenly divide"),  # 3 mm / 0.4 mm
    _refusal(NIEDERER_BIDOMAIN, {"dt": 0}, "must be more than 0"),
    _refusal(NIEDERER_EIKONAL, {"dx": 3e-4}, "does not evenly divide"),
    *_not_one_of(NIEDERER_EIKONAL, fibres="random", wall="open"),
    _refusal(NIEDERER_EIKONAL, {"c0": 0}, "must be more than 0"),
    _refusal(NIEDERER_EIKONAL, {"iterations": 0}, "must be more than 0"),
]

# The cases with no Allrun options: the cell model, whose stimulus amplitude is the model's (the native singleCell's
# TWorld holds 60, the restitution case's BuenoOrovio 0.4); the S1-S2 protocol; the mesh.
STIMULUS = at(ELECTRO, "singleCellStimulus")
AMPLITUDE = f"{STIMULUS}.stim_amplitude"
CELL_ROWS = [
    _case("restitutionCurves", {"ionicModel": "TWorld"}, values={at(IONIC, "ionicModel"): "TWorld", AMPLITUDE: 60.0}),
    _case("restitutionCurves", {"ionicModel": "BuenoOrovio"}, values={at(IONIC, "ionicModel"): "BuenoOrovio", AMPLITUDE: 0.4}),
    _case("singleCell", {"ionicModel": "TNNP"}, values={at(IONIC, "ionicModel"): "TNNP", AMPLITUDE: 60.0}),
    # S1 1000 ms x 10, S2 250 ms x 2: writeAfterTime = 9 S1 intervals - 2 s; endTime = 9 intervals + 2 S2 + 2 s.
    _case(
        "restitutionCurves", {"s1s2Protocol": {"s1_interval_ms": 1000, "n_s1": 10, "s2_interval_ms": 250, "n_s2": 2}},
        values={
            f"{STIMULUS}.stim_period_S1": 1000, f"{STIMULUS}.nstim1": 10, f"{STIMULUS}.stim_period_S2": 250,
            f"{STIMULUS}.nstim2": 2, at(ELECTRO, "writeAfterTime"): 7.0, END_TIME: 11.5,
        },
    ),
    _case(  # the case's own protocol, S1 2000 ms
        "restitutionCurves", {"s1s2Protocol": {"s1_interval_ms": 2000, "n_s1": 10, "s2_interval_ms": 250, "n_s2": 2}},
        values={
            f"{STIMULUS}.stim_period_S1": 2000, f"{STIMULUS}.nstim1": 10, f"{STIMULUS}.stim_period_S2": 250,
            f"{STIMULUS}.nstim2": 2, at(ELECTRO, "writeAfterTime"): 16.0, END_TIME: 20.5,
        },
    ),
    _case("restitutionCurves", {"blockMeshResolution": [40, 6, 14]}, cells=(MESH, (40, 6, 14))),
]

CELL_REFUSALS = [
    _refusal("singleCell", {"ionicModel": "NotAModel"}, "NotAModel"),
    _refusal("singleCell", {"ionicModel": "monodomainFDAManufactured"}, "monodomainFDAManufactured"),
    _refusal("singleCell", {"ionicModel": "BuenoOrovio"}, "'cai'.*BuenoOrovio"),  # the case exports TWorld's cai
    _refusal("restitutionCurves", {"s1s2Protocol": {"s1_interval_ms": 1000, "n_s1": 10, "n_s2": 2}}, "missing.*s2_interval_ms"),
    _refusal("restitutionCurves", {"blockMeshResolution": [40, 6]}, "blockMeshResolution.*3 integers"),
]

# The cable, 20 mm with one cell across: -dx cells along it. The protocol schedules the stimulus lists from the native
# S1 interval (1 s), box, duration and intensity; endTime = last S1 (4 s) + one S1 interval + S2 offset + buffer.
STIMULI = f"{MYOCARDIUM}:externalStimulus"
POSTPROCESS = "Allrun.post --output-dir postProcessing"
DI90 = {
    "n_s1": 5, "n_s2": 1, "end_time_buffer_s": 1.0, "requested_di90_ms": 330.0, "reference_repolarization90_s": 4.304086260869566,
}
CABLES = ("cable1DCVConvergence", "cable1DEikonalCV", CABLE)
CABLE_ROWS = [
    *[_case(record, {"dx": 5e-4}, cells=(MESH, (40, 1, 1))) for record in CABLES],
    _case(CABLE, {"dx": 1e-4}, cells=(MESH, (200, 1, 1))),
    _case(
        CABLE, {"s1s2SpatialProtocol": {"n_s1": 5, "n_s2": 1, "end_time_buffer_s": 0.1, "s2_interval_ms": 700.0}},
        values={f"{STIMULI}.stimulusStartTimeList": [0.0, 1.0, 2.0, 3.0, 4.0, 4.7], END_TIME: 4 + 1 + 0.7 + 0.1},
        commands={"postprocess": f"{POSTPROCESS} --n-s1 5 --n-s2 1"},
    ),
    _case(  # every stimulus list has an entry per stimulus
        CABLE, {"s1s2SpatialProtocol": {"n_s1": 5, "n_s2": 2, "end_time_buffer_s": 0.1, "s2_interval_ms": 500.0}},
        values={
            f"{STIMULI}.stimulusStartTimeList": [0.0, 1.0, 2.0, 3.0, 4.0, 4.5, 5.0],
            f"{STIMULI}.stimulusDurationList": [0.004] * 7,
            f"{STIMULI}.stimulusIntensityList": [50000.0] * 7, f"{STIMULI}.stimulusLocationMinList": [[0.0, 0.0, 0.0]] * 7,
            END_TIME: 4 + 1 + 2 * 0.5 + 0.1,
        },
        commands={"postprocess": f"{POSTPROCESS} --n-s1 5 --n-s2 2"},
    ),
    _case(  # S2 at the reference repolarization + the requested DI, endTime = S2 + buffer
        CABLE, {"s1s2SpatialProtocol": DI90},
        values={
            f"{STIMULI}.stimulusStartTimeList": [0.0, 1.0, 2.0, 3.0, 4.0, 4.304086260869566 + 0.33],
            END_TIME: 4.304086260869566 + 0.33 + 1.0,
        },
        commands={"postprocess": f"{POSTPROCESS} --n-s1 5 --n-s2 1 --reference-repolarization90-s 4.304086260869566"},
    ),
    _case(  # no S2 (automaticity): the drive train alone
        CABLE, {"s1s2SpatialProtocol": {"n_s1": 5, "n_s2": 0, "end_time_buffer_s": 1.5}},
        values={f"{STIMULI}.stimulusStartTimeList": [0.0, 1.0, 2.0, 3.0, 4.0], END_TIME: 4 + 1 + 1.5},
        commands={"postprocess": f"{POSTPROCESS} --n-s1 5 --n-s2 0"},
    ),
]

CABLE_REFUSALS = [
    *[_refusal(record, {"dx": 3e-4}, "does not evenly divide") for record in CABLES],
    _refusal(CABLE, {"dx": 0}, "must be more than 0"),
    _refusal(CABLE, {"s1s2SpatialProtocol": {**DI90, "n_s2": 2}}, "n_s2 == 1"),
    _refusal(CABLE, {"s1s2SpatialProtocol": {"n_s1": 5, "n_s2": 1, "end_time_buffer_s": 0.1}}, "n_s2 > 0 requires"),
]

WRITTEN = BOX + SHELLS + COUPLED_ROWS + RADIAL_ROWS + LEAD_FIELD_ROWS + NIEDERER_ROWS + CELL_ROWS + CABLE_ROWS
REFUSED = (
    BOX_REFUSALS + SHELL_REFUSALS + COUPLED_REFUSALS + RADIAL_REFUSALS + LEAD_FIELD_REFUSALS + NIEDERER_REFUSALS
    + CELL_REFUSALS + CABLE_REFUSALS
)


def _plan(record: str, study: dict, tmp_path: Path, *, cases_root: Path = TUTORIALS):
    report = strict_plan(
        record, overrides={"cases_root": str(cases_root), **study},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    return report, tmp_path / "scratch" / "records" / record


def _commands(report) -> dict[str, list[str]]:
    return {step["id"]: [step["command"], *step["args"]] for step in report.workflow_dag["steps"]}


def _split(command: list[str]) -> tuple[list[str], dict[str, float]]:
    """A command's words and its ``-setnumber`` constants, which gmsh reads as a set, as numbers; a constant set twice
    is refused, since only the last would count."""
    words, constants, rest = [], {}, iter(command)
    for word in rest:
        if word == "-setnumber":
            name = next(rest)
            assert name not in constants, f"-setnumber {name} twice in {command}"
            constants[name] = float(next(rest))
        else:
            words.append(word)
    return words, constants


def _path(dotted: str) -> tuple[str, ...]:
    """A dotted key path, whose quoted or parenthesised names (``grad(Vm.component(0))``) keep their dots."""
    parts, start, depth, quoted = [], 0, 0, False
    for index, char in enumerate(dotted):
        quoted ^= char == '"'
        depth += (char == "(") - (char == ")") if not quoted else 0
        if char == "." and not quoted and depth == 0:
            parts.append(dotted[start:index])
            start = index + 1
    return (*parts, dotted[start:])


def _read(case: Path, slot: str):
    document, key = slot.split(":", 1)
    if document.startswith(MESH):  # blockMesh's #eval and $variables are text to a dictionary reader
        return int(re.search(rf"^{key}\s+(\d+);", (case / document).read_text(), re.MULTILINE).group(1))
    found = case_value(case, document, _path(key))
    if isinstance(found, tuple):  # a scheme: words and numbers
        return " ".join(map(str, found))
    if hasattr(found, "tolist"):  # a list of numbers, which a newer foamlib reads as an array
        return found.tolist()
    return (found.value, list(found.dimensions)) if hasattr(found, "dimensions") else found


def _expect(want):
    if isinstance(want, tuple):
        return (_expect(want[0]), want[1])
    if isinstance(want, float) or (isinstance(want, list) and any(isinstance(item, float) for item in want)):
        return pytest.approx(want, rel=1e-12, abs=0)
    return want


def _hex_cells(case: Path, document: str) -> tuple[int, ...]:
    block = re.search(r"hex\s*\([^)]*\)\s*\(\s*(\d+)\s+(\d+)\s+(\d+)\s*\)", (case / document).read_text())
    return tuple(int(count) for count in block.groups())


@pytest.mark.parametrize(("record", "study", "expected"), WRITTEN)
def test_a_study_plans_to_what_the_allrun_makes_of_the_same_options(record, study, expected, tmp_path):
    report, case = _plan(record, study, tmp_path)

    for slot, want in expected.get("values", {}).items():
        assert _read(case, slot) == _expect(want), slot
    commands = _commands(report)
    for step, command in expected.get("commands", {}).items():
        words, constants = _split(commands[step])
        want_words, want_constants = _split(command.split())
        assert (words, constants) == (want_words, pytest.approx(want_constants, rel=1e-12, abs=0)), step
    if "cells" in expected:
        document, cells = expected["cells"]
        assert _hex_cells(case, document) == cells


@pytest.mark.parametrize(("record", "study", "pattern"), REFUSED)
def test_a_study_the_allrun_refuses_is_refused_before_anything_runs(record, study, pattern, tmp_path):
    with pytest.raises(TutorialRecordError, match=pattern):
        _plan(record, study, tmp_path)


#: Each record that plans and meshes with gmsh, and the study that selects its gmsh route.
GMSH_ROUTES = {
    name: {record.variant_selector: "tet"} if "tet" in record.workflow_variants else {}
    for name, record in TUTORIAL_RECORDS.items()
    if not record.inputs and any(step.step_id == "gmsh" for step in record.workflow_steps)
}
ZONE_FILES = {f"constant/polyMesh/{name}" for name in ("cellZones", "faceZones", "pointZones")}


@pytest.mark.parametrize("record", sorted(GMSH_ROUTES))
def test_the_gmsh_route_meshes_into_the_file_gmsh_to_foam_reads_which_writes_the_zones(record, tmp_path):
    """A real gmshToFoam writes three zone files and a cell set per Physical Volume beyond the hex six (see
    docs/solver-learning/cardiacfoam.md), so a later step may consume them."""
    report, _case = _plan(record, GMSH_ROUTES[record], tmp_path)

    commands = _commands(report)
    msh = commands["gmsh"][commands["gmsh"].index("-o") + 1]
    assert commands["gmshToFoam"] == ["gmshToFoam", msh]
    steps = {step["id"]: step for step in report.workflow_dag["steps"]}
    paths = {artifact.artifact_id: artifact.path_pattern for artifact in report.expected_artifacts}
    produced = {step: {paths[artifact] for artifact in steps[step]["produces"]} for step in ("gmsh", "gmshToFoam")}
    assert msh in produced["gmsh"] and msh in steps["gmshToFoam"]["consumes"]
    assert ZONE_FILES <= produced["gmshToFoam"]
    assert any(path.startswith("constant/polyMesh/sets/") for path in produced["gmshToFoam"])


@pytest.mark.parametrize(("old", "new", "pattern"), [
    ("stimulusIntensityList    (50000 50000", "stimulusIntensityList    (50000 60000", "not uniform"),
    ("stimulusStartTimeList    (0 1 2 3 4 4.5)", "stimulusStartTimeList    (0)", "fewer than 2"),
], ids=["a list that is not uniform", "a start time list too short to give the S1 interval"])
def test_a_native_stimulus_the_protocol_cannot_read_a_box_and_interval_from_is_refused(old, new, pattern, tmp_path):
    cases, relpath = tmp_path / "cases", TUTORIAL_RECORDS[CABLE].native_case_relpath
    shutil.copytree(TUTORIALS / relpath, cases / relpath, symlinks=True)
    document = cases / relpath / MYOCARDIUM
    assert old in document.read_text()
    document.write_text(document.read_text().replace(old, new))

    with pytest.raises(TutorialRecordError, match=pattern):
        _plan(CABLE, {"s1s2SpatialProtocol": {"n_s1": 5, "n_s2": 0, "end_time_buffer_s": 1.5}}, tmp_path, cases_root=cases)


def test_a_cable_whose_vertices_are_not_written_out_refuses_dx_naming_what_it_cannot_read(tmp_path):
    """``dx`` divides the extent the vertices span; vertices an ``#include`` brings in are not read."""
    cases, relpath = tmp_path / "cases", TUTORIAL_RECORDS[CABLE].native_case_relpath
    shutil.copytree(TUTORIALS / relpath, cases / relpath, symlinks=True)
    mesh = cases / relpath / MESH
    vertices = re.search(r"^vertices\s*\(.*?^\);\n", mesh.read_text(), re.MULTILINE | re.DOTALL).group(0)
    (mesh.parent / "cableVertices").write_text(vertices)
    mesh.write_text(mesh.read_text().replace(vertices, '#include "cableVertices"\n'))

    with pytest.raises(TutorialRecordError, match="no parseable vertices/scale"):
        _plan(CABLE, {"dx": 1e-4}, tmp_path, cases_root=cases)


def test_an_ionic_model_the_case_cannot_take_is_refused_with_the_menu_of_the_models_it_takes(tmp_path):
    with pytest.raises(TutorialRecordError) as refused:
        _plan("singleCell", {"ionicModel": "NotAModel"}, tmp_path)

    (diagnostic,) = refused.value.diagnostics
    menu = diagnostic.detail["rule"]["menu"]
    assert (refused.value.code, diagnostic.field) == ("axis_rule", "ionicModel")
    assert "TWorld" in menu and "monodomainFDAManufactured" not in menu


@pytest.mark.parametrize("route", ["coupled", "graphOnly"])
def test_a_solve_of_the_coupled_cube_consumes_only_the_numbered_graph_files(route, tmp_path):
    report, _case = _plan(COUPLED, {"solver": route}, tmp_path)

    graphs = {path for step in report.workflow_dag["steps"] for path in step["consumes"] if "purkinjeGraph" in path}
    assert graphs == {f"constant/purkinjeGraph.nodes{k:03d}" for k in (3, 11, 17, 21, 25, 33, 41, 49, 65, 81, 97, 161)}


#: Options whose whole effect is the link of a document to its variant, which ``test_record_variants`` states.
LINKS_ONLY = {(NIEDERER_BIDOMAIN, "conductivity"), (MONODOMAIN_SHELL, "ecg"), (EIKONAL_SHELL, "ecg")}
#: The slot each derivation writes, which a row of its record reads back; one that writes none refuses.
DERIVED = {
    "allrunTimeControls": DELTA_T, "shellVerifierN": VERIFIER_N, "outerGround": at(TORSO, "groundPatches.outer"),
    "allrunGraph": GRAPH, "radialAllrun": f"{VERIFIER}.terminalTime", "layeredAllrun": at(LAYERED, "nOuterLeft"),
    "continuumReference": f"{COUPLING}.verificationModel.reference", "shellAllrunRules": None, "tetIs3DOnly": None,
}
PLANNED = {name: record for name, record in TUTORIAL_RECORDS.items() if not record.inputs}


def test_every_axis_of_every_record_that_plans_is_named_by_a_row():
    named = {(record, key) for record, study, _ in (param.values for param in WRITTEN + REFUSED) for key in study}
    wanted = {(name, axis.name) for name, record in PLANNED.items() for axis in record.axes}

    assert wanted - named - LINKS_ONLY == set()


def test_every_axis_of_every_record_says_in_describe_what_it_sets_and_the_niederer_lengths_are_metres():
    described = {name: {axis.name: axis.to_json() for axis in record.axes} for name, record in TUTORIAL_RECORDS.items()}

    assert [(name, axis) for name, axes in described.items() for axis, shown in axes.items()
            if not shown["description"].strip()] == []
    for axis in ("dx", "tetDx"):
        assert (described[NIEDERER][axis]["unit"], described[NIEDERER][axis]["exclusive_minimum"]) == ("m", 0)


def test_every_derivation_of_every_record_that_plans_is_read_back_or_refused_by_a_row():
    read = {(param.values[0], slot) for param in WRITTEN for slot in param.values[2].get("values", {})}
    refused = {param.values[0] for param in REFUSED}
    wanted = {(name, derivation.name) for name, record in PLANNED.items() for derivation in record.derivations}

    assert {
        (name, derivation) for name, derivation in wanted
        if (name, DERIVED[derivation]) not in read and not (DERIVED[derivation] is None and name in refused)
    } == set()


def test_a_case_with_no_chi_refuses_the_derivation_that_needs_it_by_name(tmp_path):
    cases_root = tmp_path / "tutorials"
    shutil.copytree(TUTORIALS, cases_root, symlinks=True)
    sphere = cases_root / TUTORIAL_RECORDS["manufacturedEikonal1D3DSphere"].native_case_relpath
    myocardium = sphere / "constant" / "myocardiumProperties"
    chi = "chi                 [ 0 -1 0 0 0 0 0 ] 140000;"
    assert chi in myocardium.read_text()
    myocardium.write_text(myocardium.read_text().replace(chi, ""))

    with pytest.raises(TutorialRecordError, match=r"radialAllrun.*chi"):
        _plan("manufacturedEikonal1D3DSphere", {}, tmp_path, cases_root=cases_root)
