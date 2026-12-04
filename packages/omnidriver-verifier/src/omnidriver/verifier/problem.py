"""The problem library: each manufactured problem is one TOML file under ``problems/`` that declares what the
solver and run side need and names the cardiac-mms generator that states its mathematics; a problem is the two
together, validated on load."""
from __future__ import annotations

import ast
import math
import tomllib
from importlib.resources import files
from pathlib import Path
from typing import Any, Iterable, Mapping

from omnidriver.core.refusal import Refusal

from .mms import GENERATORS, generate

EQUATIONS = ("monodomain",)
BOUNDARY_KINDS = ("zero_normal_gradient",)
INITIAL_KINDS = ("exact",)
INITIAL_TIMES = ("start",)
#: A structured hexahedral ladder, or a tetrahedral one meshed at a target element size.
MESH_KINDS = ("hex", "tet")
#: How a solver discretises space; the points, weights and norms of a problem are declared for each.
DISCRETISATIONS = ("finite_volume", "finite_element")
#: Where a discretisation holds its unknowns, and so where an exact field is evaluated against it.
POINTS = {"finite_volume": ("cell_centres",), "finite_element": ("nodes",)}
#: Which value of a derived constant a solver is given: the native literal, or the value derived from the data.
DERIVED_USES = ("native", "derived")
UNIT_SYSTEMS = ("dimensionless",)
#: What the cell model's current is per: the PDE form decides it.
CURRENT_BASES = ("per_unit_membrane_area", "per_unit_capacitance")
DIMENSION_RULES = ("first_d_intervals",)
#: How a tensor's entries are named: ``diagonal``, one parameter per axis; ``symmetric``, the upper triangle of the
#: tensor by rows (3 x 3: xx, xy, xz, yy, yz, zz, the order of OpenFOAM's symmTensor).
TENSOR_KINDS = ("diagonal", "symmetric")
NORM_KINDS = ("L1", "L2", "Linf")
#: What each discretisation weights its error norms by (see ``weights.py``).
NORM_WEIGHTS = {"finite_volume": ("cell_volume",), "finite_element": ("nodal_control_volume",)}
NORM_NORMALISATIONS = ("total_volume",)
#: When a level is judged: after its ``steps`` steps of ``dt``, the first time ``time.report_when`` holds.
NORM_TIMES = ("steps*dt",)
#: How each level's ``dt`` scales with its spacing ``h``, the box edge over ``cells_per_axis`` (on a tet ladder the
#: target element size the mesher is given).
DT_SCALINGS = {"h": 1, "h**2": 2}
#: The names a report rule may use: the time reached, the step and the end time.
REPORT_SCOPE = frozenset({"t", "dt", "end"})
#: The refinement that holds the mesh fixed and refines only ``dt``, to settle a solver's time order apart from
#: its space order.
TEMPORAL = "temporal"

FUNCTIONS = frozenset({"sqrt", "cos", "sin", "exp", "log"})
#: The differential operators a PDE may name: ``Derivative(f, t)``, ``grad(f)``, ``div(v)``.
OPERATORS = frozenset({"Derivative", "grad", "div"})
CONSTANTS = frozenset({"pi"})
SPACE = ("x", "y", "z")
TIME = "t"
#: The PDE's name for the cell model's current and for the source on its right-hand side.
CURRENT = "Iion"
SOURCE = "source"

_BLOCKS: dict[str, frozenset[str] | None] = {
    "id": None, "title": None, "equation": None, "dimensions": None, "mesh_progression": None, "cites": None,
    "native": None, "mms": frozenset({"generator"}),
    "pde": frozenset({"equation", "unknown", "parameters", "tensors"}),
    "units": frozenset({"system", "system_reason", "native", "Iion", "Iion_reason", "fixed_capacitance"}),
    "domain": frozenset({"box", "dimension_d_uses"}), "time": frozenset({"start", "end", "report_when"}),
    "parameters": None,
    "derived": None, "fields": None, "exact": None,
    "cell_model": frozenset({"inputs", "states", "parameters", "shares_with_pde", "rates", "Iion"}),
    "source": frozenset({"expression"}), "boundary": frozenset({"all_faces"}),
    "initial": frozenset({"fields", "time", "points"}),
    "refinement": None, "norms": frozenset({"fields", "kinds", "points", "weight", "normalised_by", "at"}),
    "provenance": None,
}
_DERIVED_KEYS = frozenset({"expression", "native", "use", "use_reason", "tolerance", "tolerance_reason"})
#: What the generator states: whole blocks, and keys of two blocks the TOML fills the rest of.
_GENERATED_BLOCKS = ("parameters", "fields", "exact", "source")
_GENERATED_KEYS = {"cell_model": frozenset({"rates", "Iion"}), "derived": frozenset({"expression", "native"})}
# The blocks that come from cardiacFOAM; the generated ones are traced by [mms].
_TRACED = ("pde", "units", "domain", "time", "boundary", "initial", "refinement", "norms")
# The owner's ladder departs from an exact h**2 scaling by 0.45% between its two coarsest levels.
_LADDER_SCALING_TOLERANCE = 0.01
_ALLOWED_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load, ast.Constant,
                  ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd)


class ProblemError(Refusal):
    """A problem id the library does not hold (``unknown_problem``), or a problem file that breaks the schema
    (``problem_invalid``)."""

    def __init__(self, message: str, *, code: str = "problem_invalid") -> None:
        super().__init__(message)
        self.code = code


def problem_ids() -> list[str]:
    """The id of every problem the library holds, sorted."""
    return sorted(entry.name.removesuffix(".toml") for entry in _library().iterdir() if entry.name.endswith(".toml"))


def load_declaration(problem_id: str) -> dict[str, Any]:
    """What ``problem_id``'s TOML declares, validated apart from the mathematics its generator states; it needs no
    cardiac-mms checkout. :class:`ProblemError` when the id is unknown or the file breaks the schema."""
    if problem_id not in problem_ids():
        raise ProblemError(f"no problem {problem_id!r}; the library holds {problem_ids()}", code="unknown_problem")
    declaration = tomllib.loads(_library().joinpath(f"{problem_id}.toml").read_text())
    validate_declaration(declaration)
    if declaration["id"] != problem_id:
        raise ProblemError(f"problems/{problem_id}.toml names itself {declaration['id']!r}")
    return declaration


def load_problem(problem_id: str, mms_root: str | Path | None = None) -> dict[str, Any]:
    """The validated definition of ``problem_id``: its declaration with the mathematics its cardiac-mms generator
    states, read from the checkout ``mms_root`` or ``CARDIAC_MMS_ROOT`` names. :class:`ProblemError` when it is
    unknown or invalid; :class:`~omnidriver.verifier.mms.MmsRootError` when no checkout is supplied or it is not
    a usable one."""
    declaration = load_declaration(problem_id)
    generated = generate(declaration["mms"]["generator"], mms_root)
    if set(declaration["derived"]) != set(generated["derived"]):
        raise ProblemError(f"derived: the declaration names {sorted(declaration['derived'])}, but "
                           f"{declaration['mms']['generator']} states {sorted(generated['derived'])}")
    problem = {**declaration, **{name: generated[name] for name in _GENERATED_BLOCKS}}
    for name, entry in problem["derived"].items():
        entry.update(generated["derived"][name])
    problem["cell_model"].update(generated["cell_model"])
    validate_problem(problem)
    return problem


def pde_sides(equation: str) -> tuple[str, str]:
    """The left- and right-hand side of a PDE written ``lhs = rhs``."""
    lhs, separator, rhs = equation.partition("=")
    if not separator or "=" in rhs:
        raise ProblemError(f"pde.equation: {equation!r} is not one 'lhs = rhs'")
    return lhs.strip(), rhs.strip()


def tensor_layout(tensor: Mapping[str, Any], dimension: int) -> list[list[str | None]]:
    """The leading ``dimension`` x ``dimension`` block of a ``pde.tensors`` entry, each cell the name of the
    parameter that fills it, or None where the tensor is zero."""
    (kind, entries), = tensor.items()
    if kind == "diagonal":
        return [[entries[i] if i == j else None for j in range(dimension)] for i in range(dimension)]
    axes = {1: 1, 3: 2, 6: 3}[len(entries)]
    upper = iter(entries)
    filled = {(i, j): next(upper) for i in range(axes) for j in range(i, axes)}
    return [[filled[min(i, j), max(i, j)] for j in range(dimension)] for i in range(dimension)]


def validate_declaration(declaration: Mapping[str, Any]) -> None:
    """Refuse a TOML with an unknown or missing key, one the generator is the source of, or a generator the
    library does not know."""
    blocks = {name: keys for name, keys in _BLOCKS.items() if name not in _GENERATED_BLOCKS}
    _keys("", declaration, frozenset(blocks), required=True)
    for name, keys in blocks.items():
        if keys is not None:
            _keys(f"{name}.", _table(name, declaration[name]), keys - _GENERATED_KEYS.get(name, frozenset()),
                  required=True)
    for name, entry in _table("derived", declaration["derived"]).items():
        _keys(f"derived.{name}.", _table(f"derived.{name}", entry), _DERIVED_KEYS - _GENERATED_KEYS["derived"],
              required=True)
    _menu("mms.generator", declaration["mms"]["generator"], tuple(GENERATORS))


def validate_problem(problem: Mapping[str, Any]) -> None:
    """Refuse a definition with an unknown or missing key, an off-menu kind, a per-dimension map that misses a
    dimension, an expression that does not parse or names a symbol out of its scope, a declared name list that is
    not the one its expressions use, or a block with no source."""
    _keys("", problem, frozenset(_BLOCKS), required=True)
    for name, keys in _BLOCKS.items():
        if keys is not None:
            _keys(f"{name}.", _table(name, problem[name]), keys, required=True)
    _menu("equation", problem["equation"], EQUATIONS)
    _menu("boundary.all_faces", problem["boundary"]["all_faces"], BOUNDARY_KINDS)
    _menu("initial.fields", problem["initial"]["fields"], INITIAL_KINDS)
    _menu("initial.time", problem["initial"]["time"], INITIAL_TIMES)
    _by_discretisation("initial.points", problem["initial"]["points"], POINTS)
    _menu("domain.dimension_d_uses", problem["domain"]["dimension_d_uses"], DIMENSION_RULES)
    for kind in problem["mesh_progression"]:
        _menu("mesh_progression", kind, MESH_KINDS)
    dimensions = problem["dimensions"]
    if not dimensions or any(d not in (1, 2, 3) for d in dimensions):
        raise ProblemError(f"dimensions: {dimensions!r} is not a non-empty subset of [1, 2, 3]")
    space = SPACE[:max(dimensions)]

    parameters = _table("parameters", problem["parameters"])
    for name, value in parameters.items():
        if not isinstance(value, (int, float)):
            raise ProblemError(f"parameters.{name}: {value!r} is not a number")
    derived = _table("derived", problem["derived"])
    for name, entry in derived.items():
        _keys(f"derived.{name}.", _table(f"derived.{name}", entry), _DERIVED_KEYS, required=True)
        _per_dimension(f"derived.{name}.expression", entry["expression"], dimensions, parameters)
        _per_dimension(f"derived.{name}.native", entry["native"], dimensions, None)
        _menu(f"derived.{name}.use", entry["use"], DERIVED_USES)
        tolerance = entry["tolerance"]
        if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or tolerance <= 0:
            raise ProblemError(f"derived.{name}.tolerance: {tolerance!r} is not a positive number")
        for reason in ("use_reason", "tolerance_reason"):
            _reason(f"derived.{name}.{reason}", entry[reason])
    fields = _table("fields", problem["fields"])
    for name, by_dimension in fields.items():
        _per_dimension(f"fields.{name}", by_dimension, dimensions, {*space, *parameters})

    pde = problem["pde"]
    tensors = _table("pde.tensors", pde["tensors"])
    for name, tensor in tensors.items():
        tensor = _table(f"pde.tensors.{name}", tensor)
        if len(tensor) != 1 or next(iter(tensor)) not in TENSOR_KINDS:
            raise ProblemError(f"pde.tensors.{name}: must be one of {list(TENSOR_KINDS)}")
        (kind, entries), = tensor.items()
        wanted = len(space) if kind == "diagonal" else len(space) * (len(space) + 1) // 2
        if not isinstance(entries, list) or len(entries) != wanted or any(e not in parameters for e in entries):
            raise ProblemError(f"pde.tensors.{name}: {entries} is not the {wanted} parameters of a {kind} tensor "
                               f"over {list(space)}")
    cell = problem["cell_model"]
    states = list(cell["states"])
    unknown = pde["unknown"]
    if unknown in states or unknown in parameters or unknown in SPACE or unknown == TIME:
        raise ProblemError(f"pde.unknown: {unknown!r} must name neither a state, a parameter nor a coordinate")
    lhs, rhs = pde_sides(_string("pde.equation", pde["equation"]))
    if rhs != SOURCE:
        raise ProblemError(f"pde.equation: the right-hand side must be {SOURCE!r}, not {rhs!r}")
    pde_scope = {unknown, CURRENT, TIME, *parameters, *tensors}
    used = _expression("pde.equation", lhs, pde_scope, OPERATORS)
    _declares("pde.parameters", pde["parameters"], used & {*parameters, *tensors})

    exact = _table("exact", problem["exact"])
    if set(exact) != {unknown, *states}:
        raise ProblemError(f"exact: names {sorted(exact)}, but the unknowns are {[unknown, *states]}")
    solution_scope = {*space, TIME, *parameters, *derived, *fields}
    for name, text in exact.items():
        _expression(f"exact.{name}", text, solution_scope)
    _expression("source.expression", problem["source"]["expression"], solution_scope)

    if list(cell["inputs"]) != [unknown]:
        raise ProblemError(f"cell_model.inputs: {cell['inputs']} must be the PDE's unknown [{unknown!r}]")
    rates = _table("cell_model.rates", cell["rates"])
    if set(rates) != set(states):
        raise ProblemError(f"cell_model.rates: names {sorted(rates)}, but the states are {states}")
    # A cell model may name time: a solver with no source term carries a time-dependent one in its current.
    cell_scope = {unknown, TIME, *states, *parameters, *derived}
    used = set()
    for name, text in rates.items():
        used |= _expression(f"cell_model.rates.{name}", text, cell_scope)
    used |= _expression(f"cell_model.{CURRENT}", cell[CURRENT], cell_scope)
    _declares("cell_model.parameters", cell["parameters"], used & {*parameters, *derived})
    shared = set(cell["shares_with_pde"])
    if not shared <= set(cell["parameters"]) & set(pde["parameters"]):
        raise ProblemError(f"cell_model.shares_with_pde: {sorted(shared)} must be parameters of both the cell "
                           "model and the PDE")

    units = problem["units"]
    _menu("units.system", units["system"], UNIT_SYSTEMS)
    _menu("units.Iion", units["Iion"], CURRENT_BASES)
    for key in ("system_reason", "Iion_reason"):
        _reason(f"units.{key}", units[key])
    _fixed_capacitance(_table("units.fixed_capacitance", units["fixed_capacitance"]), pde, parameters, tensors)
    unit_names = _table("units.native", units["native"])
    stray = sorted(set(unit_names) - {*space, TIME, unknown, *parameters, *tensors})
    if stray or not all(isinstance(unit, str) and unit for unit in unit_names.values()):
        raise ProblemError(f"units.native: {stray or 'an empty unit'} names no coordinate, unknown or parameter")

    time = problem["time"]
    report_when = _rule("time.report_when", time["report_when"])
    refinement = _table("refinement", problem["refinement"])
    if set(refinement) - {TEMPORAL} != set(problem["mesh_progression"]):
        raise ProblemError(f"refinement: has {sorted(refinement)}, the progression is {problem['mesh_progression']}")
    for kind, ladder in refinement.items():
        if kind == TEMPORAL:
            _temporal_ladder(_table(f"refinement.{kind}", ladder), time, report_when, dimensions,
                             problem["mesh_progression"])
        else:
            _ladder(f"refinement.{kind}", _table(f"refinement.{kind}", ladder), time, report_when, dimensions)

    norms = problem["norms"]
    _menu("norms.at", norms["at"], NORM_TIMES)
    _by_discretisation("norms.points", norms["points"], POINTS)
    _by_discretisation("norms.weight", norms["weight"], NORM_WEIGHTS)
    _menu("norms.normalised_by", norms["normalised_by"], NORM_NORMALISATIONS)
    for kind in norms["kinds"]:
        _menu("norms.kinds", kind, NORM_KINDS)
    if not norms["fields"] or not set(norms["fields"]) <= {unknown, *states}:
        raise ProblemError(f"norms.fields: {norms['fields']} must be unknowns of the problem ({[unknown, *states]})")

    provenance = _table("provenance", problem["provenance"])
    _keys("provenance.", provenance, frozenset(_TRACED), required=True)
    for name, sources in provenance.items():
        if not sources or not all(isinstance(source, str) and source for source in sources):
            raise ProblemError(f"provenance.{name}: names no source")


def _fixed_capacitance(mapping: Mapping[str, Any], pde: Mapping[str, Any], parameters: Mapping[str, Any],
                       tensors: Mapping[str, Any]) -> None:
    where = "units.fixed_capacitance"
    _keys(f"{where}.", mapping, frozenset({"parameter", "value", "keeps", "maps", "reason"}), required=True)
    _reason(f"{where}.reason", mapping["reason"])
    fixed, value = mapping["parameter"], _string(f"{where}.value", mapping["value"])
    if fixed not in pde["parameters"]:
        raise ProblemError(f"{where}.parameter: {fixed!r} is not a parameter of the PDE {pde['parameters']}")
    if value in {*parameters, *tensors, *SPACE, TIME, CURRENT, pde["unknown"]} or not value.isidentifier():
        raise ProblemError(f"{where}.value: {value!r} must be a new name")
    maps = _table(f"{where}.maps", mapping["maps"])
    if not set(maps) <= {*pde["parameters"], CURRENT} - {fixed} or CURRENT not in maps:
        raise ProblemError(f"{where}.maps: maps {sorted(maps)}; it must map {CURRENT!r} and only the PDE's other "
                           "parameters")
    for name, text in maps.items():
        _expression(f"{where}.maps.{name}", text, {*parameters, value, CURRENT})
    keeps = mapping["keeps"]
    if not isinstance(keeps, list) or not keeps:
        raise ProblemError(f"{where}.keeps: names no product the mapping keeps")
    for index, text in enumerate(keeps):
        _expression(f"{where}.keeps.{index}", text, {*parameters, CURRENT})


def _rule(where: str, text: Any) -> Any:
    """Refuse ``text`` unless it is one comparison of arithmetic over :data:`REPORT_SCOPE`; return it compiled."""
    text = _string(where, text)
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ProblemError(f"{where}: {text!r} does not parse ({exc.msg})") from None
    if not (isinstance(tree.body, ast.Compare) and len(tree.body.ops) == 1
            and isinstance(tree.body.ops[0], (ast.GtE, ast.Gt))):
        raise ProblemError(f"{where}: {text!r} is not one comparison 'a >= b' or 'a > b'")
    for side in (tree.body.left, tree.body.comparators[0]):
        _expression(where, ast.unparse(side), REPORT_SCOPE)
    return compile(tree, where, "eval")


def _ladder(where: str, ladder: Mapping[str, Any], time: Mapping[str, Any], report_when: Any,
            dimensions: list[int]) -> None:
    _keys(f"{where}.", ladder, frozenset({"dimensions", "cells_per_axis", "dt", "steps", "dt_scales_as"}), required=True)
    if not ladder["dimensions"] or not set(ladder["dimensions"]) <= set(dimensions):
        raise ProblemError(f"{where}.dimensions: {ladder['dimensions']!r} is not a non-empty subset of the "
                           f"problem's {dimensions}")
    cells, dts, steps = ladder["cells_per_axis"], ladder["dt"], ladder["steps"]
    if not cells or not len(cells) == len(dts) == len(steps):
        raise ProblemError(f"{where}: cells_per_axis, dt and steps must be non-empty and of equal length")
    _steps(where, dts, steps, time, report_when)
    _menu(f"{where}.dt_scales_as", ladder["dt_scales_as"], tuple(DT_SCALINGS))
    power = DT_SCALINGS[ladder["dt_scales_as"]]
    for (coarse, coarse_dt), (fine, fine_dt) in zip(zip(cells, dts), zip(cells[1:], dts[1:])):
        expected = (fine / coarse) ** power
        if abs((coarse_dt / fine_dt) / expected - 1) > _LADDER_SCALING_TOLERANCE:
            raise ProblemError(f"{where}.dt_scales_as: dt {coarse_dt} -> {fine_dt} over {coarse} -> {fine} cells "
                               f"is not dt ~ {ladder['dt_scales_as']}")


def _temporal_ladder(ladder: Mapping[str, Any], time: Mapping[str, Any], report_when: Any, dimensions: list[int],
                     progression: list[str]) -> None:
    where = f"refinement.{TEMPORAL}"
    known = {"mesh", "dimensions", "cells_per_axis", "finer_cells_per_axis", "dt", "steps", "excluded"}
    _keys(f"{where}.", ladder, known, required=False)
    missing = sorted(known - {"excluded", "finer_cells_per_axis"} - set(ladder))
    if missing:
        raise ProblemError(f"missing key(s) {', '.join(f'{where}.{key}' for key in missing)}")
    _menu(f"{where}.mesh", ladder["mesh"], tuple(progression))
    used = ladder["dimensions"]
    if not used or not set(used) <= set(dimensions):
        raise ProblemError(f"{where}.dimensions: {used!r} is not a non-empty subset of the problem's {dimensions}")
    _cells(f"{where}.cells_per_axis", ladder["cells_per_axis"], used)
    if "finer_cells_per_axis" in ladder:
        _cells(f"{where}.finer_cells_per_axis", ladder["finer_cells_per_axis"], used)
        if any(ladder["finer_cells_per_axis"][d] <= n for d, n in ladder["cells_per_axis"].items()):
            raise ProblemError(f"{where}.finer_cells_per_axis: {dict(ladder['finer_cells_per_axis'])!r} is not finer "
                               f"than cells_per_axis {dict(ladder['cells_per_axis'])!r}")
    dts, steps = ladder["dt"], ladder["steps"]
    if len(dts) < 2 or len(dts) != len(steps):
        raise ProblemError(f"{where}: dt and steps must be of one length, at least two levels")
    _steps(where, dts, steps, time, report_when)
    if any(fine >= coarse for coarse, fine in zip(dts, dts[1:])):
        raise ProblemError(f"{where}.dt: {dts} does not refine at every level")
    for dimension, entry in _table(f"{where}.excluded", ladder.get("excluded", {})).items():
        here = f"{where}.excluded.{dimension}"
        if not dimension.isdigit() or int(dimension) not in dimensions or int(dimension) in used:
            raise ProblemError(f"{here}: excludes no dimension of the problem the ladder leaves out")
        _keys(f"{here}.", _table(here, entry), {"cells_per_axis", "dt", "reason"}, required=True)
        _cells(f"{here}.cells_per_axis", {dimension: entry["cells_per_axis"]}, [int(dimension)])
        if not entry["dt"] or not all(_positive(dt) for dt in entry["dt"]):
            raise ProblemError(f"{here}.dt: {entry['dt']!r} is not a list of positive numbers")
        _reason(f"{here}.reason", entry["reason"])


def _cells(where: str, value: Any, dimensions: list[int]) -> None:
    table = _table(where, value)
    if set(table) != {str(d) for d in dimensions} or not all(
            isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in table.values()):
        raise ProblemError(f"{where}: {dict(table)!r} is not one positive cell count per dimension {dimensions}")


def _steps(where: str, dts: list[Any], steps: list[Any], time: Mapping[str, Any], report_when: Any) -> None:
    for dt, given in zip(dts, steps):
        if not _positive(dt):
            raise ProblemError(f"{where}.dt: {dt!r} is not a positive number")
        reported = _report_step(report_when, time, dt)
        if reported is None:
            raise ProblemError(f"time.report_when: dt = {dt} never meets it by the end time")
        if given != reported:
            raise ProblemError(f"{where}.steps: dt = {dt} first meets time.report_when after {reported} steps, "
                               f"not {given}")


def _positive(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and value > 0


def _report_step(report_when: Any, time: Mapping[str, Any], dt: float) -> int | None:
    last = math.ceil((time["end"] - time["start"]) / dt) + 1
    for steps in range(last + 1):
        # The rule was validated as arithmetic over REPORT_SCOPE, so eval sees nothing else.
        if eval(report_when, {"__builtins__": {}}, {"t": time["start"] + steps * dt, "dt": dt, "end": time["end"]}):
            return steps
    return None


def _library():
    return files("omnidriver.verifier").joinpath("problems")


def _table(where: str, value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ProblemError(f"{where}: expected a table, got {type(value).__name__}")
    return value


def _string(where: str, value: Any) -> str:
    if not isinstance(value, str):
        raise ProblemError(f"{where}: {value!r} is not a string")
    return value


def _reason(where: str, value: Any) -> None:
    if not isinstance(value, str) or not value:
        raise ProblemError(f"{where}: states no reason")


def _keys(prefix: str, table: Mapping[str, Any], known: Iterable[str], *, required: bool) -> None:
    known = frozenset(known)
    unknown = sorted(set(table) - known)
    if unknown:
        raise ProblemError(f"unknown key(s) {', '.join(prefix + key for key in unknown)}")
    missing = sorted(known - set(table)) if required else []
    if missing:
        raise ProblemError(f"missing key(s) {', '.join(prefix + key for key in missing)}")


def _menu(where: str, value: Any, menu: tuple[str, ...]) -> None:
    if value not in menu:
        raise ProblemError(f"{where}: {value!r} is not one of {list(menu)}")


def _by_discretisation(where: str, value: Any, menus: Mapping[str, tuple[str, ...]]) -> None:
    table = _table(where, value)
    if set(table) != set(DISCRETISATIONS):
        raise ProblemError(f"{where}: declares {sorted(table)}, but needs one entry per discretisation "
                           f"{list(DISCRETISATIONS)}")
    for discretisation, entry in table.items():
        _menu(f"{where}.{discretisation}", entry, menus[discretisation])


def _declares(where: str, declared: Any, used: set[str]) -> None:
    if not isinstance(declared, list) or len(set(declared)) != len(declared) or set(declared) != used:
        raise ProblemError(f"{where}: declares {declared!r}, but its expressions use {sorted(used)}")


def _per_dimension(where: str, value: Any, dimensions: list[int], scope: Iterable[str] | None) -> None:
    table = _table(where, value)
    if set(table) != {str(d) for d in dimensions}:
        raise ProblemError(f"{where}: has dimensions {sorted(table)}, the problem has {dimensions}")
    for dimension, item in table.items():
        if scope is None:
            if not isinstance(item, (int, float)):
                raise ProblemError(f"{where}.{dimension}: {item!r} is not a number")
        else:
            _expression(f"{where}.{dimension}", item, scope)


def _expression(where: str, text: Any, scope: Iterable[str], operators: frozenset[str] = frozenset()) -> set[str]:
    """Refuse ``text`` unless it is arithmetic over ``scope``; return the names it uses."""
    text = _string(where, text)
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ProblemError(f"{where}: {text!r} does not parse ({exc.msg})") from None
    allowed = {*scope, *CONSTANTS}
    callable_names = FUNCTIONS | operators
    callees = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    used = set()
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise ProblemError(f"{where}: {type(node).__name__} is not allowed in an expression")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in callable_names
                                               and not node.keywords):
            raise ProblemError(f"{where}: only {sorted(callable_names)} may be called")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise ProblemError(f"{where}: {node.value!r} is not a number")
        if isinstance(node, ast.Name) and id(node) not in callees:
            if node.id not in allowed:
                raise ProblemError(f"{where}: {node.id!r} is not in scope here ({sorted(allowed)})")
            used.add(node.id)
    return used
