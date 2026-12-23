"""``omnidriver-agents run``, ``probe`` and ``summarize``."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from .adapters.claude_code import ClaudeCodeAdapter
from .probe import ProbeAdapter, verdict
from .sandbox import Sandbox
from .summary import summarize
from .task import load_task
from .trial import CONDITIONS, TrialSetup, _git, run_trial


def _pairs(values: list[str], flag: str) -> dict[str, str]:
    out = {}
    for value in values:
        name, sep, rest = value.partition("=")
        if not sep:
            raise SystemExit(f"{flag} {value!r}: expected NAME=VALUE")
        out[name] = rest
    return out


def main(argv: list[str] | None = None) -> int:
    """Run a task across models and conditions, probe its isolation, or summarize a results folder."""
    parser = argparse.ArgumentParser(prog="omnidriver-agents")
    sub = parser.add_subparsers(dest="action", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--task", type=Path, required=True)
    shared.add_argument("--input", action="append", default=[])
    shared.add_argument("--output", type=Path, required=True)
    shared.add_argument("--omnid-repo", type=Path, required=True)
    shared.add_argument("--omnidriver", type=Path, required=True)
    shared.add_argument("--claude", type=Path, required=True)
    shared.add_argument("--agent-python", type=Path, required=True)
    shared.add_argument("--hide", type=Path, action="append", required=True)
    shared.add_argument("--show", type=Path, action="append", default=[])
    shared.add_argument("--tree-patch", type=Path)
    shared.add_argument("--oracle-env-file", type=Path)
    shared.add_argument("--solver-path", type=Path, action="append", default=[])
    shared.add_argument("--env", action="append", default=[])
    run = sub.add_parser("run", parents=[shared])
    run.add_argument("--model", action="append", required=True)
    run.add_argument("--condition", action="append", choices=CONDITIONS, required=True)
    run.add_argument("--repeats", type=int, required=True)
    probed = sub.add_parser("probe", parents=[shared])
    probed.add_argument("--condition", action="append", choices=CONDITIONS)
    summary = sub.add_parser("summarize")
    summary.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    if args.action == "summarize":
        print(json.dumps(summarize(args.output), indent=2))
        return 0
    try:
        _git(args.omnid_repo, "rev-parse", "HEAD")
    except (subprocess.CalledProcessError, OSError):
        raise SystemExit(f"--omnid-repo {args.omnid_repo} is not a git repository with a commit")
    oracle_env = {}
    if args.oracle_env_file:
        oracle_env = json.loads(args.oracle_env_file.read_text())
        if not isinstance(oracle_env, dict) or not all(isinstance(v, str) for v in oracle_env.values()):
            raise SystemExit(f"--oracle-env-file {args.oracle_env_file}: expected a JSON object of strings")
    task = load_task(args.task, _pairs(args.input, "--input"))
    sandbox = Sandbox(hidden=tuple(args.hide), shown=tuple(args.show))

    def setup_for(condition: str) -> TrialSetup:
        return TrialSetup(output=args.output, condition=condition, omnid_repo=args.omnid_repo,
                          omnidriver_bin=args.omnidriver, agent_python=args.agent_python,
                          sandbox=sandbox, tree_patch=args.tree_patch, solver_path=tuple(args.solver_path),
                          extra_env=_pairs(args.env, "--env"), oracle_env=oracle_env,
                          oracle_env_file=args.oracle_env_file)

    def probe(condition: str) -> dict:
        adapter = ProbeAdapter(sandbox, task, condition)
        return verdict(run_trial(task, adapter, setup_for(condition), 0))

    conditions = dict.fromkeys(args.condition or ["bare"])
    results = {condition: probe(condition) for condition in conditions}
    passed = all(result["passed"] for result in results.values())
    if args.action == "run":
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "probe.json").write_text(json.dumps(results, indent=2) + "\n")
    if args.action == "probe" or not passed:
        print(json.dumps(results, indent=2))
        return 0 if passed else 1
    for model in args.model:
        adapter = ClaudeCodeAdapter(model=model, executable=args.claude)
        for condition in args.condition:
            setup = setup_for(condition)
            for index in range(args.repeats):
                record = run_trial(task, adapter, setup, index)
                print(json.dumps({k: record[k] for k in ("task", "adapter", "condition", "index", "success", "seconds")}))
    return 0
