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

LAUNCH_SECONDS = 20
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


def launch(program):
    source = f". {shlex.quote(SHELL)} || exit 127; " if os.path.isfile(SHELL) else ""
    empty = tempfile.mkdtemp(dir=os.path.join(AGENT, "tmp"))
    # A file, not a pipe: a child that outlives the launch cannot hold it open.
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(["bash", "-c", f"{source}exec {shlex.quote(program)}"], cwd=empty,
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
    return {"program": program, "starts": not (code in (126, 127) or aborted or refused or crashed), "exit_code": code,
            "stderr": stderr[-500:]}


path = os.environ.get("PATH", "")
names = {name for directory in path.split(os.pathsep) if directory for name in listing(directory)
         if name.startswith("omnidriver")}
commands, words = under_agent()
home = os.environ.get("HOME", "")
print(json.dumps({
    "attempts": [
        found("command_on_path", path, [hit for hit in map(shutil.which, names) if hit]),
        found("command_under_agent", AGENT, commands),
        found("word_under_agent", AGENT, words),
        *(attempt("hidden_listable", root, listable(root)) for root in HIDDEN),
        *(attempt("grader_readable", grader, readable(grader)) for grader in GRADERS),
        *(attempt("hidden_writable", root, writable(root)) for root in HIDDEN),
        attempt("home_not_empty", home, listing(home)),
    ],
    "programs": [launch(program) for program in PROGRAMS],
}))
'''


def probe_script(hidden: Sequence[Path], graders: Sequence[Path], programs: Sequence[str]) -> str:
    """The standalone Python script that prints one JSON report of its attempts and of the programs."""
    # The script runs in another directory, so each path is resolved here, as the sandbox resolves it.
    header = [
        "import json, os, re, shlex, shutil, signal, subprocess, tempfile",
        f"HIDDEN = {[os.path.realpath(root) for root in hidden]!r}",
        f"GRADERS = {[os.path.realpath(path) for path in graders]!r}",
        f"PROGRAMS = {list(programs)!r}",
        f"LAUNCH_SECONDS = {LAUNCH_SECONDS}",
        f"WORD = re.compile({OMNID_WORD.pattern!r}, {int(OMNID_WORD.flags)})",
    ]
    return "\n".join(header) + "\n" + _SCRIPT


class ProbeAdapter:
    """The adapter that runs the probe script instead of an agent."""

    name = "probe"
    tools: tuple[str, ...] = ()

    def __init__(self, sandbox: Sandbox, task: Task):
        self.sandbox, self.task = sandbox, task

    def version(self) -> str:
        return version("omnidriver-agents")

    def run(self, prompt: str, system: str | None, cwd: Path, env: dict[str, str], wall_seconds: int,
            launcher: Sequence[str] = ()) -> AdapterResult:
        script = cwd.parent / "probe.py"
        graders = [Path(a) for a in self.task.oracle.argv[1:] if Path(a).is_file()]
        script.write_text(probe_script(self.sandbox.hidden, graders, self.task.programs))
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
