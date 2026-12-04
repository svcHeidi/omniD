"""``omnidriver-verify``: the problem library and its deterministic checks, as JSON."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from omnidriver.core.refusal import Refusal, RefusingParser, print_refusal

from .convergence import comparison_table, norms_verdict, temporal_table
from .mms import MMS_ROOT_ENV
from .problem import ProblemError, load_declaration, load_problem, problem_ids
from .residual import cell_model_verdict, residual_verdict


def _parser() -> RefusingParser:
    parser = RefusingParser(prog="omnidriver-verify", description=__doc__)
    # A problem's mathematics is read from a cardiac-mms checkout, which every command but `problems` needs.
    root = RefusingParser(add_help=False)
    root.add_argument("--mms-root", type=Path,
                      help=f"the cardiac-mms checkout the mathematics is read from (or set {MMS_ROOT_ENV})")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=RefusingParser)
    commands.add_parser("problems", help="list each problem: id, title, dimensions, mesh progression")
    for name, help_text in (
        ("show", "print a problem's definition"),
        ("residual", "substitute a problem's exact fields into its equations"),
    ):
        commands.add_parser(name, help=help_text, parents=[root]).add_argument("problem_id")
    cell_model = commands.add_parser(
        "cell-model", parents=[root],
        help="gate 1 on a generated cell model: its rates and current against the problem's")
    cell_model.add_argument("problem_id")
    cell_model.add_argument("--model", required=True, type=Path,
                            help="one JSON: rates, Iion and parameters in the problem's names; optionally "
                                 "pde_parameters (what the solver's PDE was given) and fixed_capacitance")
    norms = commands.add_parser(
        "norms", parents=[root], help="a solver's field against the problem's exact one, as the problem's error norms")
    norms.add_argument("problem_id")
    norms.add_argument("--values", required=True, type=Path,
                       help="one JSON: dimension, field, time, points, values, weights (a list, or a named "
                            "cell_volume or nodal_control_volume weight)")
    compare = commands.add_parser(
        "compare", parents=[root], help="table each solver's errors per level, with observed and stated orders")
    compare.add_argument("problem_id")
    compare.add_argument("--results", nargs="+", required=True, type=Path,
                         help="one JSON per solver: solver, problem, mesh, stated, levels")
    compare.add_argument("--temporal", action="store_true",
                         help="table the problem's temporal ladder instead: one JSON per solver configuration and "
                              "reference (solver, problem, configuration, reference, stated, levels), orders in dt")
    return parser


def _answer(args: Any) -> dict[str, Any]:
    if args.command == "problems":
        listed = []
        for problem_id in problem_ids():
            declaration = load_declaration(problem_id)
            listed.append({key: declaration[key] for key in ("id", "title", "dimensions", "mesh_progression")})
        return {"status": "ok", "problems": listed}
    problem = load_problem(args.problem_id, args.mms_root)
    if args.command == "show":
        return {"status": "ok", "problem": problem}
    if args.command == "compare":
        table = temporal_table if args.temporal else comparison_table
        return table(problem, [_results(path) for path in args.results])
    if args.command == "cell-model":
        model = _results(args.model)
        if not isinstance(model, dict):
            raise ProblemError(f"{args.model}: a cell model is one JSON object", code="results_invalid")
        extras = {key: model.pop(key) for key in ("pde_parameters", "fixed_capacitance") if key in model}
        return cell_model_verdict(problem, model, **extras)
    if args.command == "norms":
        return norms_verdict(problem, _results(args.values))
    return residual_verdict(problem)


def _results(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ProblemError(f"{path}: not a readable results JSON ({exc})", code="results_invalid") from None


def main(argv: Sequence[str] | None = None) -> int:
    """Run one ``omnidriver-verify`` command; every answer, and every refusal, is JSON on stdout. Exit 1 on a
    refusal or a failed check."""
    try:
        answer = _answer(_parser().parse_args(argv))
    except Refusal as refusal:
        return print_refusal(refusal)
    print(json.dumps(answer, indent=2))
    return 0 if answer["status"] in ("ok", "passed") else 1
