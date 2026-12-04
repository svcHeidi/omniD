"""The mathematics of each problem, read from a supplied checkout of cardiac-mms.

A generator module of that repository is the one source of a problem's parameters, fields, exact solution, cell
model and source. This module imports it and writes what it holds as the expression strings the problem checks read,
under the verifier's own symbol names.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any, Callable

import sympy

from omnidriver.core.refusal import Refusal

#: The environment variable that names the checkout when ``--mms-root`` is not given.
MMS_ROOT_ENV = "CARDIAC_MMS_ROOT"
#: Top-level modules every generator imports from the checkout.
_SHARED = ("mms_codegen", "mms_common")
_FDA = "fda_monodomain_mms"
_DIAGONAL = ("sigma_xx", "sigma_yy", "sigma_zz")


class MmsRootError(Refusal):
    """The cardiac-mms checkout was not supplied (``mms_root_not_supplied``) or is not a usable one
    (``mms_root_invalid``)."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def resolve_mms_root(supplied: str | Path | None) -> Path:
    """The cardiac-mms checkout: ``supplied`` (``--mms-root``) > ``CARDIAC_MMS_ROOT`` > :class:`MmsRootError`
    (``mms_root_not_supplied``). Never searched for."""
    if supplied is not None and str(supplied) != "":
        return Path(supplied).expanduser()
    if os.environ.get(MMS_ROOT_ENV):
        return Path(os.environ[MMS_ROOT_ENV]).expanduser()
    raise MmsRootError(
        "no cardiac-mms checkout was supplied, and this command needs the mathematics of the problem, which the "
        f"verifier reads from one: pass --mms-root <dir> (or set {MMS_ROOT_ENV}). There is no default; clone it "
        "with `git clone --branch v1 https://github.com/svcHeidi/cardiac-mms`",
        code="mms_root_not_supplied",
    )


def generate(generator: str, supplied: str | Path | None = None) -> dict[str, Any]:
    """The blocks of a problem that ``generator`` (a module of the cardiac-mms checkout, one of
    :data:`GENERATORS`) states: ``parameters``, ``derived`` (each entry's ``expression`` and ``native``),
    ``fields``, ``exact``, ``cell_model`` (``rates`` and ``Iion``) and ``source``, in the shape of a problem.

    :class:`MmsRootError` when no checkout is supplied, or the one supplied lacks the generator, holds another
    version of it than the one already imported, or does not state what the verifier reads from it."""
    root = resolve_mms_root(supplied)
    module = _module(generator, root)
    try:
        return GENERATORS[generator](module, root)
    except AttributeError as exc:
        raise MmsRootError(f"{root / (generator + '.py')} does not state what the verifier reads from it ({exc})",
                           code="mms_root_invalid") from None


def _module(name: str, root: Path) -> Any:
    path = root / f"{name}.py"
    if not path.is_file():
        raise MmsRootError(f"{root} is not a cardiac-mms checkout: it has no {name}.py", code="mms_root_invalid")
    for imported in (name, *_SHARED):
        loaded = sys.modules.get(imported)
        if loaded is not None and not _is_under(loaded, root):
            raise MmsRootError(
                f"{imported} is already imported from {getattr(loaded, '__file__', None)}, not from {root}: one "
                "process reads the mathematics of one checkout", code="mms_root_invalid")
    # The generators import their siblings by top-level name, so the checkout is on the path for the import only.
    sys.path.insert(0, str(root))
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        raise MmsRootError(f"{path} cannot be imported ({exc})", code="mms_root_invalid") from None
    finally:
        sys.path.remove(str(root))


def _is_under(module: Any, root: Path) -> bool:
    origin = getattr(module, "__file__", None)
    return origin is not None and Path(origin).resolve().is_relative_to(root.resolve())


def _number(value: Any) -> int | float:
    """A plain number equal to ``value``: the checks read a parameter back as the decimal it prints."""
    if isinstance(value, (int, float)):
        return value
    number = int(value) if value.is_Integer else float(value)
    if sympy.Rational(str(number)) != value:
        raise MmsRootError(f"{value} has no decimal that prints back to it", code="mms_root_invalid")
    return number


def _printed(expressions: dict[str, Any]) -> dict[str, str]:
    return {name: str(expression) for name, expression in expressions.items()}


def _exact(fda: Any) -> dict[str, str]:
    """The exact unknown and states in the spatial factors ``F`` and ``G``."""
    F, G = sympy.symbols("F G")
    u1, u2, u3 = fda.u_of(F, G)
    return _printed({"V": fda.vm_of(F), "u1": u1, "u2": u2, "u3": u3})


def _cell_model(fda: Any) -> dict[str, Any]:
    V, u1, u2, u3, Cm, chi, Beta = sympy.symbols("V u1 u2 u3 Cm chi Beta")
    return {"rates": _printed(fda.ionic_rates(V, u1, u2, u3)),
            "Iion": str(fda.ionic_current(V, u1, u2, u3, Cm, Beta, chi))}


def _fda(module: Any, root: Path) -> dict[str, Any]:
    sigma = [sympy.Symbol(name) for name in _DIAGONAL]
    beta = {}
    for d in module.DIMENSIONS:
        # The generator's eigenvalue is a number; the data writes it in sigma, so a change of sigma reaches Beta.
        beta[str(d)] = -sympy.pi**2 * sum(sigma[m] * (m + 1) ** 2 for m in range(d))
        if sympy.simplify(beta[str(d)].subs(dict(zip(sigma, module.SIGMA_DIAG))) + module.eigenvalue(d)) != 0:
            raise MmsRootError(f"{_FDA}.py: eigenvalue({d}) is not the sum of sigma_mm*(m*pi)**2",
                               code="mms_root_invalid")
    return {
        "parameters": {"Cm": _number(module.CM), "chi": _number(module.CHI),
                       **{name: _number(value) for name, value in zip(_DIAGONAL, module.SIGMA_DIAG)}},
        "derived": {"Beta": {"expression": _printed(beta),
                             "native": {str(d): _number(module.BETA[d]) for d in module.DIMENSIONS}}},
        "fields": {name: {str(d): str(module.fields(d)[name]) for d in module.DIMENSIONS} for name in ("F", "G")},
        "exact": _exact(module),
        "cell_model": _cell_model(module),
        "source": {"expression": "0"},
    }


def _rotated(module: Any, root: Path) -> dict[str, Any]:
    fda = _module(_FDA, root)
    entries = {(i, j): sympy.Symbol(f"sigma_{'xyz'[i]}{'xyz'[j]}") for i in range(3) for j in range(i, 3)}
    tensor = sympy.Matrix(3, 3, lambda i, j: entries[min(i, j), max(i, j)])
    fields = module.fields(module.K_CASE)
    F, LF, Beta = sympy.symbols("F LF Beta")
    # The public fields give G through the generator's documented u1 = (1 + t) G + V; the exact solution is written
    # in F and G, so each field must come back from them.
    G = sympy.cancel((fields["u1"] - fields["Vm"]) / (1 + module.t))
    written = (fda.vm_of(fields["F"]), *fda.u_of(fields["F"], G))
    if any(sympy.simplify(native - mine) != 0 for native, mine in zip(
            (fields["Vm"], fields["u1"], fields["u2"], fields["u3"]), written)):
        raise MmsRootError("rotated_monodomain_mms.py: its fields are not V = sqrt(1 + t) F and u1, u2, u3 of F and "
                           "a G free of t", code="mms_root_invalid")
    return {
        "parameters": {"Cm": _number(fda.CM), "chi": _number(fda.CHI),
                       **{str(symbol): _number(module.K_CASE[i, j]) for (i, j), symbol in entries.items()},
                       "Beta": _number(module.BETA)},
        "derived": {},
        "fields": {"F": {"3": str(fields["F"])}, "G": {"3": str(G)},
                   "LF": {"3": str(module.div_K_grad(fields["F"], tensor))}},
        "exact": _exact(fda),
        "cell_model": _cell_model(fda),
        "source": {"expression": str(module.source_of(F, LF, Beta))},
    }


#: The generator module of cardiac-mms behind each problem the library holds, and how its mathematics becomes data.
GENERATORS: dict[str, Callable[[Any, Path], dict[str, Any]]] = {
    "fda_monodomain_mms": _fda,
    "rotated_monodomain_mms": _rotated,
}
