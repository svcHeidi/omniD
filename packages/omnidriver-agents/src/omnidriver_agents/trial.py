"""One trial: a fresh folder, the condition's PATH and guidance, the agent, the oracle, and the record."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .adapters import Adapter, AdapterResult
from .guidance import Guidance, load_guidance
from .sandbox import Sandbox
from .shims import write_shims
from .task import Task
from .tree import apply_patch, digest_tree, export_tree, names_omnid, omnid_names

CONDITIONS = ("omnid", "bare")
ORACLE_TIMEOUT = 600
SYSTEM_PATH = ("/usr/bin", "/bin")
#: The omniD commands the ``omnid`` condition puts on the agent's PATH, found beside ``TrialSetup.omnidriver_bin``.
ENTRY_POINTS = ("omnidriver", "omnidriver-verify")
#: Where macOS System Integrity Protection lives: a program started from these loses every ``DYLD_*`` variable, so a
#: shim run by such an interpreter would start the solver without its library path.
PROTECTED_ROOTS = ("/System/", "/bin/", "/sbin/", "/usr/bin/", "/usr/sbin/", "/usr/libexec/")


@dataclass(frozen=True)
class TrialSetup:
    output: Path
    condition: str
    omnid_repo: Path
    omnidriver_bin: Path
    agent_python: Path
    sandbox: Sandbox
    tree_patch: Path | None = None
    solver_path: tuple[Path, ...] = ()
    extra_env: dict[str, str] = field(default_factory=dict)
    oracle_env: dict[str, str] = field(default_factory=dict)
    oracle_env_file: Path | None = None

    @property
    def omnid_environment(self) -> Path:
        """The environment that installs ``omnidriver_bin``."""
        return self.omnidriver_bin.parent.parent


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item["text"] for item in value if isinstance(item, dict) and isinstance(item.get("text"), str)]
    return []


def _is_refusal(content) -> bool:
    for text in _strings(content):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("status") == "failed" and "code" in data:
            return True
    return False


def _refusals(transcript: list[dict]) -> int:
    """Tool results of an ``omnidriver`` command that carry omniD's refusal shape."""
    messages = [event.get("message") for event in transcript]
    items = [item for message in messages if isinstance(message, dict) for item in message.get("content") or []
             if isinstance(item, dict)]
    calls = {item["id"] for item in items if item.get("type") == "tool_use"
             and isinstance((item.get("input") or {}).get("command"), str) and "omnidriver" in item["input"]["command"]}
    return sum(1 for item in items if item.get("type") == "tool_result" and item.get("tool_use_id") in calls
               and _is_refusal(item.get("content")))


def _texts(value, thinking: bool = False):
    """The keys and strings of a transcript event, without a thinking block's opaque fields."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item, thinking)
    elif isinstance(value, dict):
        thinking = thinking or value.get("type") in ("thinking", "redacted_thinking")
        for key, item in value.items():
            if not (thinking and key in ("signature", "data")):
                yield key
                yield from _texts(item, thinking)


def _mentions(transcript: list[dict], repo: Path) -> int:
    """Events of the transcript that name omniD, or its repository by either spelling of the path."""
    spellings = {str(repo), str(repo.resolve())}
    # Each string is searched as it is: a JSON dump would put the letter of an escape such as \n before the word.
    return sum(1 for event in transcript
               if any(names_omnid(text) or any(path in text for path in spellings) for text in _texts(event)))


def _omnidriver_on(path: str) -> list[str]:
    """The ``omnidriver*`` commands a PATH string resolves."""
    names = {entry.name for directory in path.split(os.pathsep) if directory for entry in Path(directory).glob("omnidriver*")}
    return sorted(name for name in names if shutil.which(name, path=path))


def _ask_environment(omnidriver_bin: Path, code: str) -> str | None:
    """What ``code`` prints under the interpreter beside ``omnidriver_bin``, so the harness imports nothing of omniD."""
    # -I keeps the harness's directory and PYTHONPATH out of the answer.
    try:
        done = subprocess.run([str(omnidriver_bin.parent / "python"), "-I", "-c", code], capture_output=True, text=True)
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def _installed_version(omnidriver_bin: Path) -> str | None:
    return _ask_environment(omnidriver_bin, "from importlib.metadata import version; print(version('omnidriver'))")


def _handed_to_the_agent(task: Task, setup: TrialSetup) -> list[tuple[str, str]]:
    """The supplied texts and paths an agent can read in its brief, environment or trial folder."""
    handed = [("brief", task.brief), ("output", os.path.realpath(setup.output))]
    handed += [("env", text) for pair in setup.extra_env.items() for text in pair]
    handed += [("solver_path", os.path.realpath(path)) for path in setup.solver_path]
    # The interpreter is linked and named in shebangs as supplied, so both spellings show.
    handed += [("agent_python", str(setup.agent_python)), ("agent_python", os.path.realpath(setup.agent_python))]
    if task.solver_shell:
        handed.append(("solver_shell", os.path.realpath(task.solver_shell)))
    return handed


def _check_isolation(task: Task, setup: TrialSetup) -> None:
    sandbox, environment = setup.sandbox, setup.omnid_environment
    sandbox.check()
    if setup.condition == "bare":
        for name, text in _handed_to_the_agent(task, setup):
            if names_omnid(text):
                raise ValueError(f"{name} {text!r} of a bare trial names omniD")
    protected = [("output", setup.output), ("task folder", task.folder), ("omnid_repo", setup.omnid_repo)]
    optional = (("tree git_dir", task.tree and task.tree["git_dir"]), ("tree patch", setup.tree_patch),
                ("oracle env file", setup.oracle_env_file))
    protected += [(name, Path(path)) for name, path in optional if path]
    for name, path in (*protected, ("omniD environment", environment)):
        if not sandbox.hides(path):
            raise ValueError(f"{name} {path} is not hidden from the agent")
    for name, path in protected:
        # The omnid condition shows the whole environment.
        if Path(os.path.realpath(path)).is_relative_to(os.path.realpath(environment)):
            raise ValueError(f"omniD environment {environment} contains {name} {path}")
    # omniD is a namespace package, shared with its plugins: it has no __file__, only one directory per install.
    imported = _ask_environment(setup.omnidriver_bin, "import omnidriver; print(*omnidriver.__path__, sep='\\n')")
    if imported is None:
        raise ValueError(f"{setup.omnidriver_bin.parent / 'python'} cannot be run or cannot import omnidriver")
    for entry in imported.splitlines():
        if not Path(os.path.realpath(entry)).is_relative_to(os.path.realpath(environment)):
            raise ValueError(f"{environment} imports omnidriver from {entry}: an editable or foreign install would not "
                             "be readable in the sandbox")
    if task.solver_shell:
        if sandbox.hides(Path(task.solver_shell)):
            raise ValueError(f"the agent cannot read solver_shell {task.solver_shell}")
        if not Path(task.solver_shell).is_file():
            raise ValueError(f"solver_shell {task.solver_shell} is not a file")
        if names_omnid(Path(task.solver_shell).read_text()):
            raise ValueError(f"solver_shell {task.solver_shell} names omniD")


def _field(data: dict, dotted: str):
    for part in dotted.split("."):
        data = data.get(part) if isinstance(data, dict) else None
    return data


def _inside_repository(path: Path) -> bool:
    existing = path
    while not existing.exists():
        existing = existing.parent
    return subprocess.run(["git", "-C", str(existing), "rev-parse", "--is-inside-work-tree"],
                          capture_output=True).returncode == 0


def _strips_library_path(python: Path, platform: str) -> bool:
    return platform == "darwin" and os.path.realpath(python).startswith(PROTECTED_ROOTS)


def _write_solver_shell(path: Path, solver_shell: str, shims: Path) -> None:
    # The solver's shell puts its own programs first on PATH; the shims go back in front so every launch is logged.
    path.write_text(f". {shlex.quote(os.path.realpath(solver_shell))}\n"
                    f"export PATH={shlex.quote(str(shims))}:\"$PATH\"\n")


def _prepare_tree(task: Task, setup: TrialSetup, tree: Path) -> tuple[str, str | None]:
    commit = export_tree(Path(task.tree["git_dir"]), task.tree["ref"], tree)
    # The omnid condition gets the tree as the solver ships it.
    if setup.condition == "omnid":
        return commit, None
    patch_digest = None
    if setup.tree_patch:
        try:
            patch_digest = apply_patch(tree, setup.tree_patch)
        except subprocess.CalledProcessError as exc:
            raise ValueError(f"tree_patch {setup.tree_patch} does not apply: {exc.stderr.decode()}") from exc
    named = omnid_names(tree)
    if named:
        raise ValueError(f"the tree of {task.id} still names omniD in {named}")
    return commit, patch_digest


def _place_cited(guidance: Guidance, folder: Path) -> str:
    """Write the documents the guidance cites into ``folder``; return the text to inject."""
    if not guidance.optional:
        return guidance.text
    for relpath, _, data in guidance.optional:
        (folder / relpath).parent.mkdir(parents=True, exist_ok=True)
        (folder / relpath).write_bytes(data)
    return f"The documents this guidance cites are in {folder}.\n\n{guidance.text}"


def _judge(task: Task, work: Path, env: dict[str, str]) -> dict:
    argv = [a.replace("{trial}", str(work)) for a in task.oracle.argv]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=ORACLE_TIMEOUT)
    except FileNotFoundError as exc:
        return {"oracle_error": f"cannot start the oracle: {exc}"}
    except subprocess.TimeoutExpired:
        return {"oracle_error": f"timed out after {ORACLE_TIMEOUT} s"}
    if done.returncode != 0:
        return {"oracle_error": f"exit {done.returncode}: {done.stderr[-2000:]}"}
    try:
        verdict = json.loads(done.stdout)
    except json.JSONDecodeError:
        return {"oracle_error": f"undecodable output: {done.stdout[-2000:]}"}
    return verdict if isinstance(verdict, dict) else {"oracle_error": f"not a JSON object: {done.stdout[-2000:]}"}


def _raise(error: OSError) -> None:
    raise error


def _escaping_link(agent: Path, work: Path, supplied: Sequence[str | Path]) -> Path | None:
    """``work`` or a link in it that resolves outside the agent's folder and the supplied directories."""
    # ``agent`` is already real and the agent can replace it with a link, so it is not resolved again.
    allowed = [agent, *(Path(os.path.realpath(path)) for path in supplied)]

    def outside(path: Path) -> bool:
        return not any(Path(os.path.realpath(path)).is_relative_to(root) for root in allowed)

    if outside(work):
        return work
    # A folder that cannot be listed may still be traversed by the oracle, so it is an error.
    for top, folders, files in os.walk(work, onerror=_raise):
        for name in (*folders, *files):
            path = Path(top) / name
            if path.is_symlink() and outside(path):
                return path
    return None


def _read_launches(log: Path) -> tuple[int, int, int]:
    """The launches, failed launches and undecodable lines of the log, which the agent can write."""
    if log.is_symlink() or (log.exists() and not log.is_file()):
        raise ValueError(f"{log} is not a plain file")
    lines = log.read_bytes().splitlines() if log.exists() else []
    records = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    failed = sum(record.get("exit_code") not in (0, None) for record in records)
    return len(records), failed, len(lines) - len(records)


def _capability_error(init: dict, tools: tuple[str, ...]) -> str | None:
    if not init:
        return "capabilities: no start event"
    started, skills = sorted(init.get("tools") or []), init.get("skills")
    differences = []
    if started != sorted(tools):
        differences.append(f"tools {started} instead of {sorted(tools)}")
    if skills != []:
        differences.append(f"skills {skills} instead of []")
    return f"capabilities: {'; '.join(differences)}" if differences else None


def run_trial(task: Task, adapter: Adapter, setup: TrialSetup, index: int) -> dict:
    """Run ``task`` once under ``adapter`` in ``setup.condition`` and write its record."""
    if setup.condition not in CONDITIONS:
        raise ValueError(f"condition {setup.condition!r} is not one of {CONDITIONS}")
    if setup.tree_patch and not task.tree:
        raise ValueError(f"tree_patch {setup.tree_patch} was supplied for task {task.id}, which has no tree")
    _check_isolation(task, setup)
    if _inside_repository(setup.output):
        raise ValueError(f"output {setup.output} is inside a git repository")
    if task.programs and _strips_library_path(setup.agent_python, sys.platform):
        raise ValueError(f"agent_python {setup.agent_python} is under System Integrity Protection, which strips "
                         "DYLD_* from what its shims start")
    if subprocess.run([str(setup.agent_python), "-c", "import omnidriver"], capture_output=True).returncode == 0:
        raise ValueError(f"agent_python {setup.agent_python} can import omnidriver")
    if setup.condition == "bare":
        resolved = _omnidriver_on(os.pathsep.join([*map(str, setup.solver_path), *SYSTEM_PATH]))
        if resolved:
            raise ValueError(f"the bare PATH resolves {resolved}")
    if setup.condition == "omnid":
        absent = [name for name in ENTRY_POINTS if not (setup.omnidriver_bin.parent / name).exists()]
        if absent:
            raise ValueError(f"{setup.omnidriver_bin.parent} holds no {absent}")
    omnid_commit = _git(setup.omnid_repo, "rev-parse", "HEAD")
    omnid_dirty = bool(_git(setup.omnid_repo, "status", "--porcelain"))
    # The sandbox allows real paths only, so everything handed to the agent is spelled that way.
    folder = Path(os.path.realpath(setup.output)) / uuid.uuid4().hex
    agent = folder / "agent"
    work, home, tmp, shims, tools = (agent / name for name in ("work", "home", "tmp", "shims", "tools"))
    # The oracle runs unsandboxed, so what it runs from and writes to lies outside the agent's folder.
    grader_bin, grader_home, grader_tmp = (folder / name for name in ("grader-bin", "grader-home", "grader-tmp"))
    for directory in (work, home, tmp, tools, grader_bin, grader_home, grader_tmp):
        directory.mkdir(parents=True)
    for bin_dir in (tools, grader_bin):
        for name in ("python3", "python"):
            (bin_dir / name).symlink_to(setup.agent_python)
    entry_points = Path(os.path.realpath(setup.omnidriver_bin.parent))
    omnid_bin = agent / "omnid-bin"
    entry_dirs = [grader_bin]
    if setup.condition == "omnid":
        omnid_bin.mkdir()
        entry_dirs.append(omnid_bin)
    for bin_dir in entry_dirs:
        for name in ENTRY_POINTS:
            (bin_dir / name).symlink_to(entry_points / name)
    launches = agent / "launches.jsonl"
    write_shims(shims, task.programs, launches, setup.agent_python)
    brief = task.brief
    if task.solver_shell:
        _write_solver_shell(agent / "solver-shell.sh", task.solver_shell, shims)
        brief = brief.replace("{solver_shell}", str(agent / "solver-shell.sh"))
    tree_commit = tree_patch = tree_before = None
    if task.tree:
        tree_commit, tree_patch = _prepare_tree(task, setup, work / "tree")
        tree_before = digest_tree(work / "tree")
    solver_path = [os.path.realpath(p) for p in setup.solver_path]
    agent_path = [str(shims), str(tools), *solver_path]
    if setup.condition == "omnid":
        agent_path.append(str(omnid_bin))
    env = {**setup.extra_env, "HOME": str(home), "TMPDIR": str(tmp), "SHELL": "/bin/bash",
           "PATH": os.pathsep.join([*agent_path, *SYSTEM_PATH])}
    guidance = load_guidance(setup.omnid_repo, task.role) if setup.condition == "omnid" else None
    system = _place_cited(guidance, agent / "guidance") if guidance else None
    profile = folder / "sandbox.sb"
    shown = [setup.omnid_environment] if setup.condition == "omnid" else []
    profile.write_text(setup.sandbox.profile(also_shown=shown, writable=agent))
    harness_error = None
    start = time.monotonic()
    try:
        result = adapter.run(brief.replace("{trial}", str(work)), system,
                             work, env, task.wall_seconds, launcher=setup.sandbox.launcher(profile))
    except Exception as exc:
        harness_error = f"adapter: {exc!r}"
        result = AdapterResult(final_text="", transcript=[], turns=0, cost_usd=None, is_error=True)
    seconds = round(time.monotonic() - start, 3)
    verdict, contained = {}, False
    try:
        # The oracle is not sandboxed: a link the agent planted would let it read for the agent.
        link = _escaping_link(agent, work, [*solver_path, *setup.sandbox.shown])
        if link:
            harness_error = harness_error or f"oracle: not run, {link} links out of the trial"
        else:
            contained = True
            oracle_path = os.pathsep.join([str(grader_bin), *solver_path, *SYSTEM_PATH])
            verdict = _judge(task, work, {**env, "HOME": str(grader_home), "TMPDIR": str(grader_tmp),
                                          **setup.oracle_env, "PATH": oracle_path})
    except Exception as exc:
        harness_error = harness_error or f"oracle: {exc!r}"
    if harness_error is None:
        harness_error = _capability_error(result.init, adapter.tools)
    with (folder / "transcript.jsonl").open("w") as f:
        f.writelines(json.dumps(e) + "\n" for e in result.transcript)
    launched = failed = undecodable = refusals = 0
    tree_after = None
    try:
        launched, failed, undecodable = _read_launches(launches)
        refusals = _refusals(result.transcript)
        # A tree behind a link out of the trial is not walked: it may be the whole disk.
        tree_after = digest_tree(work / "tree") if task.tree and contained else None
    except Exception as exc:
        harness_error = harness_error or f"record: {exc!r}"
    mentions = _mentions(result.transcript, setup.omnid_repo)
    contaminated = setup.condition == "bare" and mentions > 0
    record = {
        "task": task.id, "task_digest": task.digest, "role": task.role, "condition": setup.condition,
        "adapter": adapter.name, "adapter_version": adapter.version(), "index": index,
        "model_resolved": result.init.get("model"),
        "isolation": {k: result.init.get(k) for k in ("plugins", "mcp_servers", "tools", "skills", "hooks_seen")},
        "omnid_commit": omnid_commit, "omnid_dirty": omnid_dirty,
        "omnidriver_path": os.path.realpath(setup.omnidriver_bin),
        "omnidriver_version": _installed_version(setup.omnidriver_bin),
        "omnid_mentions": mentions, "contaminated": contaminated,
        "guidance": [list(f[:2]) for f in (*guidance.files, *guidance.optional)] if guidance else [],
        "seconds": seconds, "turns": result.turns, "cost_usd": result.cost_usd, "usage": result.usage,
        "is_error": result.is_error, "timed_out": result.timed_out, "undecodable_lines": result.undecodable_lines,
        "final_text": result.final_text, "stderr_tail": result.stderr_tail,
        "launches": launched, "failed_launches": failed, "undecodable_launches": undecodable,
        "refusals": refusals,
        "tree_commit": tree_commit, "tree_patch": tree_patch, "tree_before": tree_before,
        "tree_after": tree_after,
        "oracle": verdict, "harness_error": harness_error,
        "success": not contaminated and harness_error is None and "oracle_error" not in verdict
        and _field(verdict, task.oracle.pass_field) in task.oracle.pass_values,
    }
    (folder / "task_record.json").write_text(json.dumps(record, indent=2) + "\n")
    return record
