"""The numerics cardiacFOAM's own keys carry, attached to their menu values as the source and its authors state them.

Each claim is recorded as stated, with where it is stated, and ``settled_by`` is null until a run of ours settles it. What
the OpenFOAM schemes contribute (the ``ddt(Vm)`` scheme a step composes with) is the OpenFOAM layer's own data.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Final

from omnidriver.core.planning_types import StrictDiagnostic, diagnostic

_SRC = "src/electroModels/"
_DOMAIN = _SRC + "electroDomains/myocardiumDomain/"
_MONODOMAIN = _SRC + "myocardiumModels/monodomainSolver/monodomainSolver.C"
_INTEGRATOR = "src/cellOdeModels/cellIntegrators/cellIntegrator.C"
_INTEGRATOR_HEADER = "src/cellOdeModels/cellIntegrators/cellIntegrator.H"
_TEMPORAL_README = "tutorials/manufacturedSolutions/monodomain/cube/setup/studies/temporalConvergence/README.md"


def _source(file: str, excerpt: str, reading: str) -> dict[str, Any]:
    return {"kind": "source", "file": file, "excerpt": excerpt, "reading": reading}


def _inferred(claim: str, reading: str) -> dict[str, Any]:
    """An inference from the quoted sources, never a statement of the authors."""
    return {"kind": "inferred", "claim": claim, "reading": reading}


def _claim(stated_by: list[dict[str, Any]], **attributes: Any) -> dict[str, Any]:
    return {**attributes, "stated_by": stated_by, "settled_by": None}


TIME_COUPLING_SCHEME: Final = {
    "godunov": _claim(
        [_source(
            _TEMPORAL_README, "Godunov splitting is first order whichever time scheme `Vm` uses",
            "the authors state godunov splitting first order with either ddt(Vm) scheme, in the README of the "
            "pseudo-ECG manufactured solution's temporal-convergence study",
        )],
        formal_order={"time": 1},
    ),
    "sbdf2": _claim(
        [
            _source(
                _DOMAIN + "myocardiumDomain.H", "Is there enough Iion history for the second-order source extrapolation?",
                "sbdf2 extrapolates the ionic current at the end of the step from its two previous levels",
            ),
            _source(
                _DOMAIN + "myocardiumDomain.C", "supports both second-order couplings",
                "the selection requires an ionic model that supports both second-order couplings",
            ),
            _source(
                _DOMAIN + "myocardiumDomain.C", "return IionOld_ + r*(IionOld_ - IionOldOld_);",
                "myocardiumDomain::ionicCurrentForImplicitDiffusion returns the ionic current of the implicit diffusion "
                "solve, extrapolated from its two previous levels once there is enough history",
            ),
            _source(
                _MONODOMAIN, "domain.ionicCurrentForImplicitDiffusion()",
                "monodomainSolver::solveDiffusionImplicit solves fvm::ddt(Vm) against that ionic current, so the "
                "step's time order is also bounded by the order of the ddt(Vm) scheme of fvSchemes",
            ),
            _inferred(
                "formal_order",
                "the source names the extrapolation and the couplings second-order, not the scheme; the second order of "
                "the scheme is inferred from them and not stated by the source",
            ),
        ],
        formal_order={"time": 2},
        conditions=[
            "the second-order ionic-current extrapolation needs two previous levels (from the third step of the run; a "
            "restarted run rebuilds them); earlier steps use the ionic current at the current state",
            "the ionic model must support both Vm-rate coupling and ionic-current evaluation, or the run stops",
        ],
        composes={
            "kind": "inferred",
            "reads": ["ddtSchemes"],
            "statement": "the time order of the step is bounded by the order of the ddt(Vm) scheme in fvSchemes",
        },
    ),
}

SOLUTION_ALGORITHM: Final = {
    "explicit": _claim(
        [
            _source(
                _MONODOMAIN, "== fvc::laplacian(tGf(), domain.Vm())",
                "monodomainSolver::solveDiffusionExplicit evaluates the diffusion term explicitly against fvm::ddt(Vm), "
                "whose scheme is the ddt(Vm) scheme of fvSchemes",
            ),
            _source(
                _DOMAIN + "myocardiumDomain.C", "explicit stability limit",
                "applyModelTimeControls caps deltaT at suggestExplicitDeltaT(maxCo) when the explicit algorithm is used",
            ),
            _source(
                _DOMAIN + "myocardiumDomain.C", "setDeltaT_ = false;",
                "applyModelTimeControls clears setDeltaT_ on its first call, so the cap is applied once",
            ),
        ],
        stability={
            "deltaT": "capped once, at the first time controls are applied, at suggestExplicitDeltaT(maxCo); later steps are "
            "not capped; maxCo is read from controlDict, default 0.1",
        },
    ),
    "implicit": _claim(
        [
            _source(
                _MONODOMAIN, "== fvm::laplacian(tGf(), domain.Vm())",
                "monodomainSolver::solveDiffusionImplicit solves the diffusion term implicitly against fvm::ddt(Vm), "
                "whose scheme is the ddt(Vm) scheme of fvSchemes",
            ),
        ],
    ),
}

ODE_FIXED_STEP: Final = {
    "euler": _claim(
        [
            _source(_INTEGRATOR, 'if (name == "euler") return cellComponentIntegrator::euler;', "the method is the explicit Euler step"),
            {"kind": "method", "claim": "formal_order", "reading": "the first order is the explicit Euler method's own; the source states no order"},
        ],
        formal_order={"time": 1},
    ),
    "RL1": _claim(
        [_source(
            _INTEGRATOR_HEADER, "// euler, RL1 (rushLarsen) and RL2 (rushLarsen2) in ODESolver.",
            "RL1 is the Rush-Larsen update: a state takes the exponential update where the model supplies its gate "
            "coefficients, every other state the explicit Euler step; the source states no order",
        )],
        conditions=[
            "only the states whose model supplies gate coefficients take the exponential update; the others take the explicit Euler step",
        ],
    ),
    "RL2": _claim(
        [
            _source(_INTEGRATOR_HEADER, "integrated by the batched ionic kernels only", "only a batched ionic model runs RL2"),
            _source(
                "CHANGELOG.md", "second-order Rush–Larsen, for an ionic model integrated on its own",
                "the authors state RL2 second order in time, for an ionic model integrated without an active-tension model",
            ),
        ],
        formal_order={"time": 2},
        conditions=["a batched ionic model only", "the stated order is for an ionic model integrated on its own"],
    ),
}


_BY_KEY: Final = {
    "timeCouplingScheme": TIME_COUPLING_SCHEME, "solutionAlgorithm": SOLUTION_ALGORITHM, "ODESolver.solver": ODE_FIXED_STEP,
}


def _squeezed(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def excerpt_diagnostics(source_root: Path) -> tuple[StrictDiagnostic, ...]:
    """A warning for each quoted line above that the supplied repository no longer holds in the file that states it.
    Each ``file`` is repository-relative, and the repository is the folder that holds the supplied C++ source."""
    repository = Path(source_root).parent
    found = []
    for key, table in _BY_KEY.items():
        for value, attributes in table.items():
            for stated in (item for item in attributes["stated_by"] if item["kind"] == "source"):
                path = repository / stated["file"]
                text = _squeezed(path.read_text(errors="replace")) if path.is_file() else None
                if text is not None and _squeezed(stated["excerpt"]) in text:
                    continue
                missing = (
                    f"has no {stated['file']}" if text is None
                    else f"no longer holds {stated['excerpt']!r} in {stated['file']}"
                )
                found.append(diagnostic(
                    "warning", "plugin_numerics_excerpt_not_found",
                    f"{key} {value}: the supplied source {missing}, where the catalogue says this is stated",
                    source=stated["file"], field=f"{key}.{value}",
                    detail={"key": key, "value": value, "file": stated["file"], "excerpt": stated["excerpt"],
                            "file_found": text is not None},
                ))
    return tuple(found)
