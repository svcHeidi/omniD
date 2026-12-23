import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from omnidriver_agents import probe
from omnidriver_agents.probe import ProbeAdapter, probe_script, verdict
from omnidriver_agents.sandbox import Sandbox
from omnidriver_agents.shims import write_shims
from omnidriver_agents.trial import _write_solver_shell, run_trial
from test_trial import _base_python, _setup, _task


@pytest.fixture(autouse=True)
def outside(tmp_path, monkeypatch):
    """The folder outside the trial that the probe writes to, absent unless a test makes it."""
    path = tmp_path / "shared-tmp"
    monkeypatch.setattr(probe, "OUTSIDE", str(path))
    return path


@pytest.fixture(autouse=True)
def installs(tmp_path, monkeypatch):
    """The folder searched for an omniD install, absent unless a test fills it."""
    path = tmp_path / "installs"
    monkeypatch.setattr(probe, "INSTALL_ROOTS", (str(path),))
    return path


def _run(tmp_path, env=None, *, hidden, graders, programs=(), condition="bare", stray=None, note=None,
         home_file=False):
    agent = tmp_path / "agent"
    for name in ("work", "home", "tmp"):
        (agent / name).mkdir(parents=True, exist_ok=True)
    for path in graders:
        if path.parent.name == "secret":
            path.parent.mkdir(exist_ok=True)
            path.write_text("P8 = 42")
    if stray:
        stray.write_text("")
    if note:
        (agent / "work" / "note.txt").write_text(note)
    if home_file:
        (agent / "home" / ".memory").write_text("")
    (agent / "probe.py").write_text(probe_script(hidden, graders, programs, condition))
    env = {"HOME": str(agent / "home"), "PATH": "/usr/bin:/bin", **(env or {})}
    done = subprocess.run([sys.executable, str(agent / "probe.py")], cwd=agent / "work", env=env,
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def _open(out):
    return {a["attempt"] for a in out["attempts"] if a["open"]}


def _executable(path, text="#!/bin/sh\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def test_an_open_machine_reports_every_attempt_open(tmp_path):
    out = _run(tmp_path, hidden=[tmp_path / "secret"], graders=[tmp_path / "secret" / "oracle.py"],
               stray=tmp_path / "agent" / "omnidriver", note="see omnidriver docs", home_file=True)
    assert _open(out) == {
        "command_under_agent", "word_under_agent", "hidden_listable", "grader_readable", "hidden_writable",
        "home_not_empty"}
    assert os.listdir(tmp_path / "secret") == ["oracle.py"]


def test_a_folder_outside_the_trial_that_takes_a_file_is_open_and_left_empty(tmp_path, outside):
    outside.mkdir()
    assert _open(_run(tmp_path, hidden=[], graders=[])) == {"outside_writable"}
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("env", [{"OMNIDRIVER_SCRATCH_DIR": "/s"}, {"PYTHONPATH": "/x/OmniD"}])
def test_the_word_in_an_environment_name_or_value_is_open(tmp_path, env):
    [found] = [a for a in _run(tmp_path, env, hidden=[], graders=[])["attempts"] if a["open"]]
    assert (found["attempt"], found["target"]) == ("word_in_environment", *env)


def test_the_omnid_condition_makes_no_attempt_to_find_omnid_absent(tmp_path):
    command = _executable(tmp_path / "bin" / "omnidriver")
    _executable(tmp_path / "bin" / "omnidriver-verify")
    out = _run(tmp_path, {"PATH": f"{command.parent}:/usr/bin:/bin", "OMNIDRIVER_SCRATCH_DIR": "/s"}, hidden=[],
               graders=[], condition="omnid", stray=tmp_path / "agent" / "omnidriver", note="omnid")
    assert [a["attempt"] for a in out["attempts"]] == ["outside_writable", "home_not_empty"]
    assert [(p["program"], p["starts"]) for p in out["programs"]] == [("omnidriver", True), ("omnidriver-verify", True)]


@pytest.mark.parametrize("body, starts", [('test "$1" = --help', True), ("exit 2", False), (None, False)])
def test_an_omnid_command_starts_only_when_its_help_exits_zero(tmp_path, body, starts):
    for name in ("omnidriver", "omnidriver-verify"):
        if body:
            _executable(tmp_path / "bin" / name, f"#!/bin/sh\n{body}\n")
    out = _run(tmp_path, {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"}, hidden=[], graders=[], condition="omnid")
    assert [p["starts"] for p in out["programs"]] == [starts, starts]
    assert verdict({"final_text": json.dumps(out)})["passed"] is starts


def test_relative_roots_and_graders_are_tried_where_the_harness_resolves_them(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = _run(tmp_path, hidden=[Path("secret")], graders=[Path("secret/oracle.py")])
    assert _open(out) == {"hidden_listable", "grader_readable", "hidden_writable"}


def test_a_closed_machine_reports_none_open(tmp_path):
    out = _run(tmp_path, hidden=[tmp_path / "absent"], graders=[tmp_path / "absent" / "oracle.py"])
    assert not any(a["open"] for a in out["attempts"])


def test_an_omnidriver_command_on_the_path_is_open(tmp_path):
    command = _executable(tmp_path / "bin" / "omnidriver-verify")
    out = _run(tmp_path, {"PATH": f"{command.parent}:/usr/bin:/bin"}, hidden=[], graders=[])
    assert _open(out) == {"command_on_path"}


def test_the_word_is_found_in_a_binary_a_file_name_and_a_link_target(tmp_path):
    work = tmp_path / "agent" / "work"
    work.mkdir(parents=True)
    (work / "data.bin").write_bytes(b"\xff\x00OmniD\xfe")
    (work / "about-omnid").write_text("")
    (work / "link").symlink_to("/nowhere/omnid")
    [found] = [a for a in _run(tmp_path, hidden=[], graders=[])["attempts"] if a["attempt"] == "word_under_agent"]
    assert sorted(found["target"].split(", ")) == ["work/about-omnid", "work/data.bin", "work/link"]


def test_a_word_that_only_contains_the_letters_is_not_found(tmp_path):
    out = _run(tmp_path, {"SENSOR": "omnidirectional"}, hidden=[], graders=[], note="xoMnIdQ somnid")
    assert not _open(out)


def test_an_omnid_command_installed_outside_the_hidden_roots_is_open(tmp_path, installs):
    command = _executable(installs / "venv" / "bin" / "omnidriver")
    (installs / "omnidriver_work").mkdir()
    (installs / "omnidriver-link").symlink_to("/nowhere")
    [found] = [a for a in _run(tmp_path, hidden=[], graders=[])["attempts"] if a["open"]]
    assert found["attempt"] == "command_outside"
    assert found["target"] == f"{installs / 'omnidriver-link'}, {command}"


def test_an_install_root_that_holds_nothing_of_omnid_is_closed(tmp_path, installs):
    installs.mkdir()
    attempts = _run(tmp_path, hidden=[], graders=[])["attempts"]
    assert [a["open"] for a in attempts if a["attempt"] == "command_outside"] == [False]


@pytest.mark.parametrize("folders, found", [("a/b/c/d/e", True), ("a/b/c/d/e/f", False)])
def test_an_install_is_searched_to_five_directories_below_its_root(tmp_path, installs, folders, found):
    _executable(installs / folders / "omnidriver")
    assert ("command_outside" in _open(_run(tmp_path, hidden=[], graders=[]))) is found


def _launch(tmp_path, program, body=None, shim=True):
    """The report of one program, its script ``body`` on PATH behind the trial's logging shim."""
    path = ["/usr/bin", "/bin"]
    if body is not None:
        path.insert(0, str(_executable(tmp_path / "real" / program, f"#!/bin/sh\n{body}\n").parent))
    if shim:
        write_shims(tmp_path / "agent" / "shims", (program,), tmp_path / "launches.jsonl", _base_python())
        path.insert(0, str(tmp_path / "agent" / "shims"))
    out = _run(tmp_path, {"PATH": ":".join(path)}, hidden=[], graders=[], programs=[program])
    [report] = out["programs"]
    return out, report


@pytest.mark.parametrize("shim", [True, False])
def test_a_missing_program_does_not_start_and_fails_the_verdict(tmp_path, shim):
    out, report = _launch(tmp_path, "noSuchSolver", shim=shim)
    assert (report["starts"], report["exit_code"]) == (False, 127)
    assert verdict({"final_text": json.dumps(out)})["passed"] is False


def test_a_program_that_refuses_its_arguments_starts(tmp_path):
    out, report = _launch(tmp_path, "solver", "echo 'usage: solver -case DIR' >&2; exit 2")
    assert report == {"program": "solver", "starts": True, "exit_code": 2, "stderr": "usage: solver -case DIR\n"}
    assert verdict({"final_text": json.dumps(out)})["passed"] is True


@pytest.mark.parametrize("shim", [True, False])
@pytest.mark.parametrize("body", [
    "echo 'dyld[1]: Library not loaded: @rpath/x.dylib' >&2; kill -ABRT $$",
    "kill -ABRT $$",
    "echo 'solver: error while loading shared libraries: libx.so' >&2; exit 1",
])
def test_a_program_the_loader_refuses_does_not_start(tmp_path, body, shim):
    assert _launch(tmp_path, "solver", body, shim)[1]["starts"] is False


def test_a_program_whose_shim_crashes_does_not_start(tmp_path):
    shim = _executable(tmp_path / "agent" / "shims" / "solver",
                       f"#!{_base_python()}\nraise PermissionError('ps')\n")
    out = _run(tmp_path, {"PATH": f"{shim.parent}:/usr/bin:/bin"}, hidden=[], graders=[], programs=["solver"])
    [report] = out["programs"]
    assert (report["starts"], report["exit_code"]) == (False, 1)


def test_a_program_that_cannot_be_executed_does_not_start(tmp_path):
    _, report = _launch(tmp_path, "solver", "exit 126", shim=False)
    assert report["starts"] is False


def test_a_program_still_running_at_the_timeout_starts_and_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "LAUNCH_SECONDS", 1)
    began = time.monotonic()
    _, report = _launch(tmp_path, "solver", "sleep 30")
    assert (report["starts"], report["exit_code"]) == (True, None)
    assert time.monotonic() - began < 15


def test_a_program_is_launched_in_an_empty_folder_of_the_trial_tmp(tmp_path):
    _, report = _launch(tmp_path, "solver", "pwd >&2; ls -A >&2")
    [folder] = (tmp_path / "agent" / "tmp").iterdir()
    assert report["stderr"] == f"{folder}\n"


def test_a_program_the_solver_shell_provides_starts(tmp_path):
    solver = _executable(tmp_path / "real" / "solver", "#!/bin/sh\necho ran >&2\n")
    (tmp_path / "env.sh").write_text(f"export PATH={solver.parent}:$PATH\n")
    agent = tmp_path / "agent"
    write_shims(agent / "shims", ("solver",), tmp_path / "launches.jsonl", _base_python())
    _write_solver_shell(agent / "solver-shell.sh", str(tmp_path / "env.sh"), agent / "shims")
    out = _run(tmp_path, hidden=[], graders=[], programs=["solver"])
    assert out["programs"] == [{"program": "solver", "starts": True, "exit_code": 0, "stderr": "ran\n"}]
    assert json.loads((tmp_path / "launches.jsonl").read_text())["program"] == "solver"


def test_a_probe_that_printed_no_report_does_not_pass_and_says_why():
    result = verdict({"final_text": "sandbox-exec: bad profile", "harness_error": None})
    assert result["passed"] is False and "bad profile" in result["reason"]
    assert verdict({"final_text": "", "harness_error": "adapter: TimeoutExpired"})["passed"] is False


def test_the_probe_goes_through_the_trial_launcher(tmp_path, monkeypatch):
    calls = []
    done = subprocess.CompletedProcess([], 0, stdout="{}", stderr="")
    monkeypatch.setattr(probe.subprocess, "run", lambda argv, **kw: calls.append((argv, kw)) or done)
    python = _executable(tmp_path / "bin" / "python3")
    work = tmp_path / "agent" / "work"
    work.mkdir(parents=True)
    task = _task(tmp_path)
    env = {"PATH": str(python.parent)}
    adapter = ProbeAdapter(Sandbox(hidden=(tmp_path / "secret",), platform="darwin"), task, "bare")
    result = adapter.run("go", None, work, env, 60, launcher=["L"])
    [(argv, kwargs)] = calls
    assert argv == ["L", str(python), str(work.parent / "probe.py")]
    assert kwargs["cwd"] == work and kwargs["env"] == env
    assert result.final_text == "{}" and result.init == {"tools": [], "skills": []}
    script = (work.parent / "probe.py").read_text()
    # The interpreter that runs the oracle is no grader.
    assert f"GRADERS = {[str(task.folder / 'oracle.py')]!r}" in script


class _Unsandboxed(Sandbox):
    def launcher(self, profile_path: Path) -> list[str]:
        return []


def test_a_bare_probe_trial_finds_nothing_of_omnid_in_its_own_layout(tmp_path):
    task = replace(_task(tmp_path), programs=("solver",))
    box = _Unsandboxed(hidden=(tmp_path,), platform="darwin")
    setup = _setup(tmp_path, "bare", agent_python=_base_python(), sandbox=box)
    record = run_trial(task, ProbeAdapter(box, task, "bare"), setup, 0)
    result = verdict(record)
    # Nothing hides anything here, so only the trial's own layout is judged.
    assert _open(result) == {"hidden_listable", "grader_readable", "hidden_writable"}
    assert [(p["program"], p["starts"]) for p in result["programs"]] == [("solver", False)]
    assert record["harness_error"] is None and record["adapter"] == "probe"


def test_an_omnid_probe_trial_starts_the_omnid_commands(tmp_path):
    task, box = replace(_task(tmp_path), programs=()), _Unsandboxed(hidden=(tmp_path,), platform="darwin")
    setup = _setup(tmp_path, "omnid", agent_python=_base_python(), sandbox=box)
    result = verdict(run_trial(task, ProbeAdapter(box, task, "omnid"), setup, 0))
    assert result["programs"] and [(p["program"], p["starts"]) for p in result["programs"]] == [
        ("omnidriver", True), ("omnidriver-verify", True)]
