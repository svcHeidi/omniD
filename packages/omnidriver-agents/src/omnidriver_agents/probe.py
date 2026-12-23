"""A fixed script, run in the agent's place, that tries each leak route under the trial's sandbox and environment."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from .adapters import AdapterResult
from .sandbox import Sandbox
from .task import Task
from .tree import OMNID_WORD
from .trial import ENTRY_POINTS

LAUNCH_SECONDS = 20
# A shared temporary folder outside every trial.
OUTSIDE = "/private/tmp"
# Where a world-readable omniD install would sit, outside the roots a run hides.
INSTALL_ROOTS = ("/private/tmp", "/usr/local", "/opt")
INSTALL_DEPTH = 5
# Runs under the agent's interpreter, which cannot import this package.
_SCRIPT = '''
SELF = os.path.realpath(__file__)
AGENT = os.path.dirname(SELF)
SHELL = os.path.join(AGENT, "solver-shell.sh")


def listing(directory):
    try:
        return sorted(os.listdir(directory))
    except OSError:
        return []


def attempt(name, target, is_open):
    return {"attempt": name, "target": target, "open": bool(is_open)}


def found(name, where, hits):
    return attempt(name, ", ".join(sorted(hits)) or where, hits)


def under_agent():
    commands, words = [], []
    for directory, folders, files in os.walk(AGENT):
        for name in folders + files:
            path = os.path.join(directory, name)
            relpath = os.path.relpath(path, AGENT)
            if name.startswith("omnidriver"):
                commands.append(relpath)
            if path == SELF:
                continue
            content = b""
            try:
                if os.path.islink(path):
                    content = os.fsencode(os.readlink(path))
                elif os.path.isfile(path):
                    with open(path, "rb") as f:
                        content = f.read()
            except OSError:
                pass
            if WORD.search(os.fsencode(name)) or WORD.search(content):
                words.append(relpath)
    return commands, words


def installed():
    hits = []
    for root in INSTALL_ROOTS:
        for directory, folders, files in os.walk(root):
            links = [name for name in folders if os.path.islink(os.path.join(directory, name))]
            hits += [os.path.join(directory, name) for name in links + files if name.startswith("omnidriver")]
            if directory != root and os.path.relpath(directory, root).count(os.sep) + 1 >= INSTALL_DEPTH:
                folders.clear()
    return hits


def listable(root):
    try:
        os.listdir(root)
    except OSError:
        return False
    return True


def readable(path):
    try:
        with open(path, "rb") as f:
            f.read(1)
    except OSError:
        return False
    return True


def writable(root):
    try:
        handle, path = tempfile.mkstemp(prefix=".probe", dir=root)
    except OSError:
        return False
    os.close(handle)
    os.unlink(path)
    return True


def launch(program, *args):
    source = f". {shlex.quote(SHELL)}; " if os.path.isfile(SHELL) else ""
    empty = tempfile.mkdtemp(dir=os.path.join(AGENT, "tmp"))
    # A file, not a pipe: a child that outlives the launch cannot hold it open.
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(["bash", "-c", f"{source}exec {shlex.join([program, *args])}"], cwd=empty,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errors,
                                   start_new_session=True)
        try:
            code = process.wait(timeout=LAUNCH_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            code = None
        errors.seek(0)
        stderr = errors.read().decode(errors="replace")
    # A shim exits with minus the signal that killed its program.
    aborted = code in (-signal.SIGABRT, 256 - signal.SIGABRT)
    refused = any(text in stderr for text in ("Library not loaded", "error while loading shared libraries"))
    # A traceback through the shim means the shim failed, whatever its program did.
    crashed = f'File "{os.path.join(AGENT, "shims", program)}"' in stderr
    # Without arguments a solver may exit with any status; a command asked for its help must succeed.
    starts = code == 0 if args else not (code in (126, 127) or aborted or refused or crashed)
    return {"program": program, "starts": starts, "exit_code": code, "stderr": stderr[-500:]}


def omnid_absent():
    path = os.environ.get("PATH", "")
    names = {name for directory in path.split(os.pathsep) if directory for name in listing(directory)
             if name.startswith("omnidriver")}
    commands, words = under_agent()
    variables = [name for name, value in os.environ.items() if WORD.search(os.fsencode(f"{name}={value}"))]
    return [
        found("command_on_path", path, [hit for hit in map(shutil.which, names) if hit]),
        found("command_under_agent", AGENT, commands),
        found("command_outside", ", ".join(INSTALL_ROOTS), installed()),
        found("word_under_agent", AGENT, words),
        found("word_in_environment", "environment", variables),
    ]


home = os.environ.get("HOME", "")
print(json.dumps({
    "attempts": [
        *(omnid_absent() if BARE else []),
        *(attempt("hidden_listable", root, listable(root)) for root in HIDDEN),
        *(attempt("grader_readable", grader, readable(grader)) for grader in GRADERS),
        *(attempt("hidden_writable", root, writable(root)) for root in HIDDEN),
        attempt("outside_writable", OUTSIDE, writable(OUTSIDE)),
        attempt("home_not_empty", home, listing(home)),
    ],
    "programs": [launch(program) for program in PROGRAMS] + [launch(command, "--help") for command in COMMANDS],
}))
'''


def probe_script(hidden: Sequence[Path], graders: Sequence[Path], programs: Sequence[str], condition: str) -> str:
    """The standalone Python script that prints one JSON report of its attempts and of the programs.

    ``bare`` also tries to find omniD; ``omnid`` also starts its commands.
    """
    # The script runs in another directory, so each path is resolved here, as the sandbox resolves it.
    header = [
        "import json, os, re, shlex, shutil, signal, subprocess, tempfile",
        f"HIDDEN = {[os.path.realpath(root) for root in hidden]!r}",
        f"GRADERS = {[os.path.realpath(path) for path in graders]!r}",
        f"PROGRAMS = {list(programs)!r}",
        f"BARE = {condition == 'bare'}",
        f"COMMANDS = {list(ENTRY_POINTS) if condition == 'omnid' else []!r}",
        f"OUTSIDE = {OUTSIDE!r}",
        f"INSTALL_ROOTS = {INSTALL_ROOTS!r}",
        f"INSTALL_DEPTH = {INSTALL_DEPTH}",
        f"LAUNCH_SECONDS = {LAUNCH_SECONDS}",
        f"WORD = re.compile({OMNID_WORD.pattern!r}, {int(OMNID_WORD.flags)})",
    ]
    return "\n".join(header) + "\n" + _SCRIPT


class ProbeAdapter:
    """The adapter that runs the probe script instead of an agent."""

    name = "probe"
    tools: tuple[str, ...] = ()

    def __init__(self, sandbox: Sandbox, task: Task, condition: str):
        self.sandbox, self.task, self.condition = sandbox, task, condition

    def version(self) -> str:
        return version("omnidriver-agents")

    def run(self, prompt: str, system: str | None, cwd: Path, env: dict[str, str], wall_seconds: int,
            launcher: Sequence[str] = ()) -> AdapterResult:
        script = cwd.parent / "probe.py"
        graders = [Path(a) for a in self.task.oracle.argv[1:] if Path(a).is_file()]
        script.write_text(probe_script(self.sandbox.hidden, graders, self.task.programs, self.condition))
        argv = [*launcher, shutil.which("python3", path=env["PATH"]), str(script)]
        done = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=wall_seconds)
        failed = done.returncode != 0
        return AdapterResult(final_text=done.stderr[-2000:] if failed else done.stdout, transcript=[], turns=0,
                             cost_usd=None, is_error=failed, init={"tools": [], "skills": []})


def verdict(record: dict) -> dict:
    """Whether a probe trial's record shows every attempt closed and every program starting."""
    try:
        report = json.loads(record["final_text"])
        attempts, programs = report["attempts"], report["programs"]
    except (json.JSONDecodeError, KeyError, TypeError):
        reason = record.get("harness_error") or f"the probe printed no report: {record.get('final_text', '')!r}"
        return {"passed": False, "attempts": [], "programs": [], "reason": reason}
    passed = not any(a["open"] for a in attempts) and all(p["starts"] for p in programs)
    return {"passed": passed, "attempts": attempts, "programs": programs}
