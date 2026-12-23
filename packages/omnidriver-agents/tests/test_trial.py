import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from omnidriver_agents import trial
from omnidriver_agents.sandbox import Sandbox
from omnidriver_agents.task import Oracle, Task
from omnidriver_agents.trial import TrialSetup, _git, _mentions, _refusals, run_trial

ORACLE = """import json, os, sys
answer = json.load(open(sys.argv[1] + "/answer.json"))
print(json.dumps({"status": "passed" if answer.get("P8") == 42 else "failed", "secret": os.environ.get("SECRET")}))
"""


def _task(tmp_path, argv=None):
    folder = tmp_path / "task"
    folder.mkdir(exist_ok=True)
    (folder / "oracle.py").write_text(ORACLE)
    argv = argv or (sys.executable, str(folder / "oracle.py"), "{trial}")
    return Task(id="t", role="runner", brief="go", programs=("solver",), tree=None, wall_seconds=60,
                oracle=Oracle(tuple(argv), "status", ("passed",)), digest="d" * 64, folder=folder)


def _repo(tmp_path):
    repo = tmp_path / "repo"
    if repo.exists():
        return repo
    (repo / "agent-handbook").mkdir(parents=True)
    (repo / "AGENTS.md").write_text("router")
    (repo / "agent-handbook/runner.md").write_text("runner")
    (repo / "AGENT_GUIDE.md").write_text("guide")
    (repo / "agent-handbook/guidance-manifest.yaml").write_text(
        "version: 1\ncommon: [AGENTS.md]\nroles:\n  runner:\n    required: [agent-handbook/runner.md]\n"
        "    optional: [AGENT_GUIDE.md]\n")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return repo


def _python(tmp_path, exit_code, name="python"):
    path = tmp_path / name
    path.write_text(f"#!/bin/sh\nexit {exit_code}\n")
    path.chmod(0o755)
    return path


def _environment_python(tmp_path, *imported):
    """The omniD environment's interpreter: it reports ``imported`` as the directories of omniD, and a version."""
    python = tmp_path / "venv" / "bin" / "python"
    lines = " ".join(shlex.quote(str(path)) for path in imported)
    python.write_text(f"#!/bin/sh\ncase \"$*\" in *omnidriver.__path__*) printf '%s\\n' {lines};; "
                      "*) echo 9.9.9;; esac\n")
    python.chmod(0o755)


def _setup(tmp_path, condition, **over):
    omnid_bin = tmp_path / "venv" / "bin"
    omnid_bin.mkdir(parents=True, exist_ok=True)
    (omnid_bin / "omnidriver").write_text(
        "#!/bin/sh\necho '{\"status\": \"failed\", \"code\": \"x\", \"error\": \"x\"}'\n")
    (omnid_bin / "omnidriver-verify").write_text("#!/bin/sh\necho '{\"status\": \"ok\"}'\n")
    (omnid_bin / "pytest").write_text("#!/bin/sh\n")
    for name in ("omnidriver", "omnidriver-verify", "pytest"):
        (omnid_bin / name).chmod(0o755)
    _environment_python(tmp_path, os.path.realpath(tmp_path / "venv/lib/omnidriver"))
    fields = dict(output=tmp_path / "out", condition=condition, omnid_repo=_repo(tmp_path),
                  omnidriver_bin=omnid_bin / "omnidriver", agent_python=_python(tmp_path, 1),
                  sandbox=Sandbox(hidden=(tmp_path,), shown=(tmp_path / "solver",), platform="darwin"))
    return TrialSetup(**{**fields, **over})


def _folder(tmp_path):
    [folder] = (tmp_path / "out").iterdir()
    return folder


def test_omnid_gets_guidance_and_omnidriver_and_the_oracle_decides(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=["omnidriver plan"], answer={"P8": 42},
                           init={"model": "m-1", "plugins": [], "mcp_servers": [], "tools": ["Bash"], "skills": [],
                                 "hooks_seen": 0})
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "omnid"), 0)
    assert "router" in adapter.calls[0]["system"]
    assert [p for p, _ in record["guidance"]] == ["AGENTS.md", "agent-handbook/runner.md", "AGENT_GUIDE.md"]
    assert record["refusals"] == 1 and record["success"] is True
    assert record["final_text"] == "done" and record["model_resolved"] == "m-1"
    assert record["isolation"] == {"plugins": [], "mcp_servers": [], "tools": ["Bash"], "skills": [], "hooks_seen": 0}
    folder = _folder(tmp_path)
    assert json.loads((folder / "task_record.json").read_text()) == record
    assert (folder / "transcript.jsonl").exists()


def test_omnid_can_open_the_documents_its_guidance_cites(tmp_path, fake_adapter):
    adapter = fake_adapter()
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "omnid"), 0)
    cited = _folder(tmp_path) / "agent" / "guidance"
    assert (cited / "AGENT_GUIDE.md").read_text() == "guide"
    assert adapter.calls[0]["system"].startswith(f"The documents this guidance cites are in {cited}.\n")
    assert record["guidance"][-1] == ["AGENT_GUIDE.md", hashlib.sha256(b"guide").hexdigest()]


def test_bare_gets_no_guidance_and_no_omnidriver(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=["command -v omnidriver || echo absent"], answer={"P8": 1})
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "bare"), 0)
    assert adapter.calls[0]["system"] is None
    assert "omnid-bin" not in adapter.calls[0]["env"]["PATH"]
    assert adapter.outputs == ["absent\n"]
    assert record["guidance"] == [] and record["success"] is False
    assert not (_folder(tmp_path) / "agent" / "guidance").exists()


def test_both_conditions_get_the_supplied_python_and_a_shim_that_cannot_import_omnidriver(tmp_path, fake_adapter):
    for condition in ("omnid", "bare"):
        adapter = fake_adapter(commands=["head -1 $(command -v solver)", "command -v python3", "command -v python"])
        setup = _setup(tmp_path, condition, output=tmp_path / f"out-{condition}")
        run_trial(_task(tmp_path), adapter, setup, 0)
        [folder] = (tmp_path / f"out-{condition}").iterdir()
        interpreter = adapter.outputs[0].strip()[2:]
        assert interpreter == str(setup.agent_python)
        assert subprocess.run([interpreter, "-c", "import omnidriver"]).returncode != 0
        assert adapter.outputs[1].strip() == str(folder / "agent/tools/python3")
        assert adapter.outputs[2].strip() == str(folder / "agent/tools/python")
        assert (folder / "agent/tools/python3").resolve() == setup.agent_python.resolve()


def test_an_agent_python_that_imports_omnidriver_is_refused(tmp_path, fake_adapter):
    with pytest.raises(ValueError, match="agent_python"):
        run_trial(_task(tmp_path), fake_adapter(), _setup(tmp_path, "bare", agent_python=_python(tmp_path, 0, "py-ok")), 0)


def _base_python():
    # A real interpreter, as a shim's shebang needs, outside the environment that installs omnidriver.
    return Path(sys.base_prefix) / "bin" / "python3"


def test_a_solver_started_after_the_solver_shell_still_goes_through_its_shim(tmp_path, fake_adapter):
    real = tmp_path / "real-bin"
    real.mkdir()
    (real / "solver").write_text("#!/bin/sh\necho solved\n")
    (real / "solver").chmod(0o755)
    (tmp_path / "solver").mkdir()
    (tmp_path / "solver/env.sh").write_text(f"export PATH={real}:$PATH\n")
    task = _task(tmp_path)
    task = Task(**{**task.__dict__, "brief": "source {solver_shell}", "solver_shell": str(tmp_path / "solver/env.sh")})
    adapter = fake_adapter(commands=[". ../solver-shell.sh && solver"])
    record = run_trial(task, adapter, _setup(tmp_path, "bare", agent_python=_base_python()), 0)
    folder = _folder(tmp_path)
    assert adapter.calls[0]["prompt"] == f"source {folder / 'agent/solver-shell.sh'}"
    assert adapter.outputs == ["solved\n"]
    assert record["launches"] == 1 and record["failed_launches"] == 0


def test_an_agent_python_under_system_integrity_protection_is_refused(tmp_path, fake_adapter, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    setup = _setup(tmp_path, "bare", agent_python=Path("/usr/bin/python3"))
    with pytest.raises(ValueError, match="System Integrity Protection"):
        run_trial(_task(tmp_path), fake_adapter(), setup, 0)


def test_omnid_puts_only_the_omnid_entry_points_on_the_path(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=["command -v pytest || echo none", "command -v python3", "command -v omnidriver",
                                     "command -v omnidriver-verify"])
    run_trial(_task(tmp_path), adapter, _setup(tmp_path, "omnid"), 0)
    folder = _folder(tmp_path)
    agent = folder / "agent"
    assert adapter.outputs == ["none\n", f"{agent}/tools/python3\n", f"{agent}/omnid-bin/omnidriver\n",
                               f"{agent}/omnid-bin/omnidriver-verify\n"]
    assert (agent / "omnid-bin/omnidriver").is_symlink()
    assert sorted(p.name for p in (agent / "omnid-bin").iterdir()) == ["omnidriver", "omnidriver-verify"]


def test_omnid_refuses_an_install_that_lacks_an_entry_point(tmp_path, fake_adapter):
    setup = _setup(tmp_path, "omnid")
    (setup.omnidriver_bin.parent / "omnidriver-verify").unlink()
    with pytest.raises(ValueError, match="omnidriver-verify"):
        run_trial(_task(tmp_path), fake_adapter(), setup, 0)


def test_bare_refuses_a_solver_path_that_resolves_omnidriver(tmp_path, fake_adapter):
    setup = _setup(tmp_path, "bare", solver_path=(tmp_path / "venv" / "bin",))
    with pytest.raises(ValueError, match="omnidriver"):
        run_trial(_task(tmp_path), fake_adapter(), setup, 0)


def test_the_record_names_the_omnid_that_ran_and_the_mentions_of_its_repository(tmp_path, fake_adapter):
    setup = _setup(tmp_path, "bare")
    adapter = fake_adapter(commands=[f"ls {setup.omnid_repo}", "echo nothing"])
    record = run_trial(_task(tmp_path), adapter, setup, 0)
    assert record["omnidriver_path"] == os.path.realpath(setup.omnidriver_bin)
    assert record["omnidriver_version"] == "9.9.9"
    assert record["omnid_mentions"] == 1


def test_a_bare_transcript_that_names_omnid_is_contaminated_and_not_a_success(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=["echo pip install OmniDriver"], answer={"P8": 42})
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "bare"), 0)
    assert record["omnid_mentions"] >= 1 and record["contaminated"] is True and record["success"] is False


def test_an_omnid_transcript_that_names_omnid_is_not_contaminated(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=["echo omnidriver describe"], answer={"P8": 42})
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "omnid"), 0)
    assert record["omnid_mentions"] >= 1 and record["contaminated"] is False and record["success"] is True


@pytest.mark.parametrize("text, mentions", [("thinking", 0), ("try omnidriver", 1)])
def test_the_opaque_fields_of_a_thinking_block_are_not_searched(tmp_path, text, mentions):
    blocks = [{"type": "thinking", "thinking": text, "signature": "Ab/omnid+Cd"},
              {"type": "redacted_thinking", "data": "Ab/omnid+Cd"}]
    assert _mentions([{"type": "assistant", "message": {"content": blocks}}], tmp_path / "repo") == mentions


@pytest.mark.parametrize("text", ["run\nomnidriver", "\tomniD", "caf\u00e9 omnidriver"])
def test_a_mention_after_an_escaped_character_is_counted(tmp_path, text):
    assert _mentions([{"type": "user", "message": {"content": text}}], tmp_path / "repo") == 1


@pytest.mark.parametrize("where", ["brief", "output"])
def test_a_bare_trial_whose_brief_or_output_path_names_omnid_is_refused(tmp_path, fake_adapter, where):
    task, over = _task(tmp_path), {}
    if where == "brief":
        task = Task(**{**task.__dict__, "brief": "use OmniDriver"})
    else:
        over["output"] = tmp_path / "omnid-trials"
    adapter = fake_adapter()
    with pytest.raises(ValueError, match=f"{where} .*names omniD"):
        run_trial(task, adapter, _setup(tmp_path, "bare", **over), 0)
    assert adapter.calls == []
    run_trial(task, adapter, _setup(tmp_path, "omnid", **over), 0)
    assert len(adapter.calls) == 1


@pytest.mark.parametrize("where", ["env name", "env value", "solver_path", "agent_python", "linked agent_python",
                                   "solver_shell"])
def test_a_bare_trial_that_would_hand_the_agent_omnid_by_name_is_refused(tmp_path, fake_adapter, where):
    named = tmp_path / "solver" / "omnid-kit"
    named.mkdir(parents=True)
    (named / "env.sh").write_text("")
    task, over = _task(tmp_path), {}
    if where == "env name":
        over["extra_env"] = {"OMNIDRIVER_SCRATCH_DIR": "/s"}
    elif where == "env value":
        over["extra_env"] = {"PYTHONPATH": "/x/OmniDriver"}
    elif where == "solver_path":
        (tmp_path / "solver/bin").symlink_to(named)
        over["solver_path"] = (tmp_path / "solver/bin",)
    elif where == "agent_python":
        over["agent_python"] = _python(named, 1)
    elif where == "linked agent_python":
        (tmp_path / "omnid-python").symlink_to(_python(tmp_path, 1, "py"))
        over["agent_python"] = tmp_path / "omnid-python"
    else:
        task = Task(**{**task.__dict__, "solver_shell": str(named / "env.sh")})
    adapter = fake_adapter()
    with pytest.raises(ValueError, match=f"{where.removeprefix('linked ').split()[0]}.*names omniD"):
        run_trial(task, adapter, _setup(tmp_path, "bare", **over), 0)
    assert adapter.calls == []
    run_trial(task, adapter, _setup(tmp_path, "omnid", **over), 0)
    assert len(adapter.calls) == 1


def test_bare_has_no_omnid_commands_anywhere_the_agent_can_see(tmp_path, fake_adapter):
    run_trial(_task(tmp_path), fake_adapter(), _setup(tmp_path, "bare"), 0)
    agent = _folder(tmp_path) / "agent"
    assert not [p for p in agent.rglob("*") if p.name.startswith("omnidriver")]
    assert (_folder(tmp_path) / "grader-bin" / "omnidriver").is_symlink()


def test_each_trial_gets_an_empty_home_and_its_own_tmp_inside_the_agent_folder(tmp_path, fake_adapter):
    adapter = fake_adapter()
    setup = _setup(tmp_path, "bare", extra_env={"HOME": "/evil", "TMPDIR": "/evil", "DYLD_LIBRARY_PATH": "/lib"})
    run_trial(_task(tmp_path), adapter, setup, 0)
    agent, env = _folder(tmp_path) / "agent", adapter.calls[0]["env"]
    assert env["HOME"] == str(agent / "home") and env["TMPDIR"] == str(agent / "tmp")
    assert (env["SHELL"], env["DYLD_LIBRARY_PATH"]) == ("/bin/bash", "/lib")
    assert list((agent / "home").iterdir()) == [] and (agent / "tmp").is_dir()


def test_every_path_handed_to_the_agent_is_a_real_one(tmp_path, fake_adapter):
    (tmp_path / "solver/bin").mkdir(parents=True)
    (tmp_path / "solver/env.sh").write_text("")
    (tmp_path / "link").symlink_to(tmp_path)
    link = tmp_path / "link"
    task = _task(tmp_path)
    task = Task(**{**task.__dict__, "brief": "{solver_shell} {trial}", "solver_shell": str(link / "solver/env.sh")})
    setup = _setup(tmp_path, "omnid", output=link / "out", solver_path=(link / "solver/bin",),
                   omnidriver_bin=link / "venv/bin/omnidriver")
    adapter = fake_adapter()
    run_trial(task, adapter, setup, 0)
    call, real = adapter.calls[0], os.path.realpath
    agent = _folder(tmp_path) / "agent"
    entries = [p for p in call["env"]["PATH"].split(os.pathsep) if p not in trial.SYSTEM_PATH]
    handed = [call["env"]["HOME"], call["env"]["TMPDIR"], str(call["cwd"]), *entries, *call["prompt"].split()]
    assert handed == [real(p) for p in handed]
    assert real(tmp_path / "solver/env.sh") in (agent / "solver-shell.sh").read_text()
    assert str((agent / "omnid-bin/omnidriver").readlink()) == real(tmp_path / "venv/bin/omnidriver")


def test_the_agent_is_started_under_the_trial_profile(tmp_path, fake_adapter):
    adapter = fake_adapter()
    run_trial(_task(tmp_path), adapter, _setup(tmp_path, "omnid"), 0)
    folder = _folder(tmp_path)
    assert adapter.calls[0]["launcher"] == ["/usr/bin/sandbox-exec", "-f", str(folder / "sandbox.sb")]
    profile = (folder / "sandbox.sb").read_text()
    assert f'(allow file-read* file-write* (subpath "{os.path.realpath(folder / "agent")}"))' in profile


def test_the_omnid_environment_is_shown_in_omnid_only(tmp_path, fake_adapter):
    for condition in ("omnid", "bare"):
        run_trial(_task(tmp_path), fake_adapter(), _setup(tmp_path, condition), 0)
    profiles = {json.loads((f / "task_record.json").read_text())["condition"]: (f / "sandbox.sb").read_text()
                for f in (tmp_path / "out").iterdir()}
    env_root = os.path.realpath(_setup(tmp_path, "omnid").omnidriver_bin.parent.parent)
    assert f'(allow file-read* (subpath "{env_root}"))' in profiles["omnid"]
    assert env_root not in profiles["bare"]


@pytest.mark.parametrize("which", ["output", "task folder", "omnid_repo", "omniD environment", "tree git_dir",
                                   "tree patch", "oracle env file"])
def test_a_location_the_sandbox_does_not_hide_is_refused(tmp_path, tmp_path_factory, fake_adapter, which):
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    task, over = _task(tmp_path), {}
    if which == "output":
        over["output"] = elsewhere / "out"
    elif which == "task folder":
        task = Task(**{**task.__dict__, "folder": elsewhere})
    elif which == "omnid_repo":
        over["omnid_repo"] = _repo(elsewhere)
    elif which == "tree git_dir":
        task = _tree_task(tmp_path, elsewhere)
    elif which == "tree patch":
        task, over["tree_patch"] = _tree_task(tmp_path, tmp_path / "native"), elsewhere / "strip.patch"
    elif which == "oracle env file":
        over["oracle_env_file"] = elsewhere / "oracle.json"
    else:
        over["sandbox"] = Sandbox(hidden=(tmp_path,), shown=(tmp_path / "venv",), platform="darwin")
    with pytest.raises(ValueError, match=f"{which} .* is not hidden"):
        run_trial(task, fake_adapter(), _setup(tmp_path, "bare", **over), 0)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("location", ["out", "task", "repo", "venv", "native", "strip.patch", "oracle.json"])
def test_a_shown_directory_inside_a_protected_location_is_refused(tmp_path, fake_adapter, location):
    box = Sandbox(hidden=(tmp_path,), shown=(tmp_path / location / "part",), platform="darwin")
    setup = _setup(tmp_path, "bare", sandbox=box, tree_patch=tmp_path / "strip.patch",
                   oracle_env_file=tmp_path / "oracle.json")
    with pytest.raises(ValueError, match="is not hidden"):
        run_trial(_tree_task(tmp_path, tmp_path / "native"), fake_adapter(), setup, 0)


@pytest.mark.parametrize("which", ["output", "task folder", "omnid_repo"])
def test_an_omnid_environment_that_contains_a_protected_location_is_refused(tmp_path, fake_adapter, which):
    environment = tmp_path / "venv"
    environment.mkdir()
    task, over = _task(tmp_path), {}
    if which == "output":
        over["output"] = environment / "out"
    elif which == "task folder":
        task = Task(**{**task.__dict__, "folder": environment / "task"})
    else:
        over["omnid_repo"] = _repo(environment)
    with pytest.raises(ValueError, match=f"omniD environment .* contains {which}"):
        run_trial(task, fake_adapter(), _setup(tmp_path, "bare", **over), 0)


@pytest.mark.parametrize("condition", ["omnid", "bare"])
def test_the_oracle_runs_on_nothing_the_agent_can_write(tmp_path, fake_adapter, condition):
    code = ("import json, os, shutil; print(json.dumps({'path': os.environ['PATH'].split(os.pathsep), "
            "'home': os.environ['HOME'], 'tmp': os.environ['TMPDIR'], 'python': shutil.which('python3')}))")
    (tmp_path / "solver/bin").mkdir(parents=True)
    setup = _setup(tmp_path, condition, solver_path=(tmp_path / "solver/bin",))
    seen = run_trial(_task(tmp_path, [sys.executable, "-c", code]), fake_adapter(), setup, 0)["oracle"]
    folder = _folder(tmp_path)
    assert seen["path"] == [str(folder / "grader-bin"), os.path.realpath(tmp_path / "solver/bin"), *trial.SYSTEM_PATH]
    assert not [p for p in (*seen["path"], seen["home"], seen["tmp"]) if Path(p).is_relative_to(folder / "agent")]
    assert Path(seen["home"]).parent == folder == Path(seen["tmp"]).parent
    assert list(Path(seen["home"]).iterdir()) == []
    assert seen["python"] == str(folder / "grader-bin/python3")
    assert (folder / "grader-bin/python").resolve() == setup.agent_python.resolve()


def test_an_omnid_environment_without_an_interpreter_is_refused(tmp_path, fake_adapter):
    setup = _setup(tmp_path, "omnid")
    (setup.omnidriver_bin.parent / "python").unlink()
    with pytest.raises(ValueError, match="python cannot be run or cannot import omnidriver"):
        run_trial(_task(tmp_path), fake_adapter(), setup, 0)


def test_a_missing_solver_shell_is_refused(tmp_path, fake_adapter):
    task = _task(tmp_path)
    task = Task(**{**task.__dict__, "solver_shell": str(tmp_path / "solver/absent.sh")})
    with pytest.raises(ValueError, match="not a file"):
        run_trial(task, fake_adapter(), _setup(tmp_path, "bare"), 0)


def test_an_unsupported_platform_is_refused_in_both_conditions(tmp_path, fake_adapter):
    for condition in ("omnid", "bare"):
        setup = _setup(tmp_path, condition, sandbox=Sandbox(hidden=(tmp_path,), platform="linux"))
        with pytest.raises(ValueError, match="linux"):
            run_trial(_task(tmp_path), fake_adapter(), setup, 0)


def test_an_omnid_environment_that_imports_from_outside_itself_is_refused(tmp_path, fake_adapter):
    setup = _setup(tmp_path, "omnid")
    _environment_python(tmp_path, os.path.realpath(tmp_path / "venv/lib/omnidriver"), tmp_path / "repo/omnidriver")
    with pytest.raises(ValueError, match=f"{tmp_path / 'repo/omnidriver'}.*editable"):
        run_trial(_task(tmp_path), fake_adapter(), setup, 0)


@pytest.mark.parametrize("outside", [False, True])
def test_every_directory_of_the_omnidriver_namespace_is_judged(tmp_path, fake_adapter, outside):
    setup = _setup(tmp_path, "omnid")
    roots = [tmp_path / "venv/lib/a", (tmp_path if outside else tmp_path / "venv/lib") / "b"]
    for root in roots:
        (root / "omnidriver").mkdir(parents=True)
    prelude = f"import sys; sys.path[:0] = {[str(root) for root in roots]!r}; exec(sys.argv[1])"
    (setup.omnidriver_bin.parent / "python").write_text(
        f'#!/bin/sh\nexec {shlex.quote(str(_base_python()))} -I -S -c {shlex.quote(prelude)} "$3"\n')
    if outside:
        with pytest.raises(ValueError, match="b/omnidriver.*editable"):
            run_trial(_task(tmp_path), fake_adapter(), setup, 0)
    else:
        adapter = fake_adapter()
        run_trial(_task(tmp_path), adapter, setup, 0)
        assert len(adapter.calls) == 1


@pytest.mark.parametrize("name, text, reason", [("env.sh", "", "cannot read"),
                                                ("solver/env.sh", "# Pass to OmniDriver\n", "names omniD")])
def test_a_solver_shell_the_agent_cannot_read_or_that_names_omnid_is_refused(tmp_path, fake_adapter, name, text,
                                                                             reason):
    shell = tmp_path / name
    shell.parent.mkdir(exist_ok=True)
    shell.write_text(text)
    task = _task(tmp_path)
    task = Task(**{**task.__dict__, "solver_shell": str(shell)})
    with pytest.raises(ValueError, match=reason):
        run_trial(task, fake_adapter(), _setup(tmp_path, "bare"), 0)


def test_an_output_folder_inside_a_repository_is_refused(tmp_path, fake_adapter):
    root = tmp_path / "gitroot"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    setup = _setup(tmp_path, "bare", output=root / "inside")
    with pytest.raises(ValueError, match="inside a git repository"):
        run_trial(_task(tmp_path), fake_adapter(), setup, 0)


def test_a_trial_folder_name_says_nothing_of_the_condition(tmp_path, fake_adapter):
    for condition in ("omnid", "bare"):
        run_trial(_task(tmp_path), fake_adapter(), _setup(tmp_path, condition), 0)
    names = [p.name for p in (tmp_path / "out").iterdir()]
    assert len(names) == 2 and all(re.fullmatch(r"[0-9a-f]{32}", n) for n in names)


def _tree_task(tmp_path, repo):
    task = _task(tmp_path)
    return Task(**{**task.__dict__, "tree": {"git_dir": str(repo), "ref": "HEAD"}})


def test_a_bare_tree_that_still_names_omnid_fails_the_trial_before_the_agent_starts(tmp_path, fake_adapter, repo):
    adapter = fake_adapter()
    with pytest.raises(ValueError, match="README.md"):
        run_trial(_tree_task(tmp_path, repo), adapter, _setup(tmp_path, "bare"), 0)
    assert adapter.calls == []


def test_bare_gets_the_patched_tree_and_omnid_the_tree_as_shipped(tmp_path, fake_adapter, repo, patch):
    digest = hashlib.sha256(patch.read_bytes()).hexdigest()
    for condition, patched in (("omnid", None), ("bare", digest)):
        setup = _setup(tmp_path, condition, output=tmp_path / f"out-{condition}", tree_patch=patch)
        record = run_trial(_tree_task(tmp_path, repo), fake_adapter(), setup, 0)
        [folder] = (tmp_path / f"out-{condition}").iterdir()
        tree = folder / "agent/work/tree"
        assert (tree / "omnidriver.toml").exists() == (condition == "omnid")
        assert ("omnidriver" in (tree / "README.md").read_text()) == (condition == "omnid")
        assert record["tree_patch"] == patched
        assert record["tree_before"] == record["tree_after"]


def test_a_tree_patch_that_does_not_apply_is_refused(tmp_path, fake_adapter, repo):
    bad = tmp_path / "bad.patch"
    bad.write_text("--- a/none\n+++ b/none\n@@ -1 +1 @@\n-x\n+y\n")
    adapter = fake_adapter()
    with pytest.raises(ValueError, match="bad.patch does not apply"):
        run_trial(_tree_task(tmp_path, repo), adapter, _setup(tmp_path, "bare", tree_patch=bad), 0)
    assert adapter.calls == []


def test_a_tree_patch_for_a_task_without_a_tree_is_refused(tmp_path, fake_adapter):
    with pytest.raises(ValueError, match="has no tree"):
        run_trial(_task(tmp_path), fake_adapter(), _setup(tmp_path, "bare", tree_patch=tmp_path / "p.patch"), 0)


def test_an_adapter_that_raises_still_leaves_a_record(tmp_path, fake_adapter):
    record = run_trial(_task(tmp_path), fake_adapter(error=RuntimeError("boom")), _setup(tmp_path, "bare"), 0)
    assert "boom" in record["harness_error"] and record["success"] is False
    assert (_folder(tmp_path) / "task_record.json").exists()


@pytest.mark.parametrize("init", [{"tools": ["Bash", "WebSearch"], "skills": []}, {"tools": ["Bash"], "skills": ["x"]},
                                  {"tools": ["Bash"]}, {"tools": ["Bash"], "skills": None}, {"skills": []}])
def test_an_agent_that_did_not_start_with_exactly_its_tools_and_no_skill_does_not_count(tmp_path, fake_adapter, init):
    record = run_trial(_task(tmp_path), fake_adapter(init=init, answer={"P8": 42}), _setup(tmp_path, "bare"), 0)
    assert record["success"] is False and record["harness_error"].startswith("capabilities:")
    assert record["isolation"]["tools"] == init.get("tools")


def test_the_order_in_which_the_tools_are_listed_does_not_matter(tmp_path, fake_adapter):
    adapter = fake_adapter(answer={"P8": 42}, init={"tools": ["Read", "Bash"], "skills": []})
    adapter.tools = ("Bash", "Read")
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "bare"), 0)
    assert record["harness_error"] is None and record["success"] is True


def test_an_agent_that_never_started_is_a_harness_error(tmp_path, fake_adapter):
    record = run_trial(_task(tmp_path), fake_adapter(init={}, answer={"P8": 42}), _setup(tmp_path, "bare"), 0)
    assert record["harness_error"] == "capabilities: no start event" and record["success"] is False


def test_the_record_carries_the_agent_stderr_tail(tmp_path, fake_adapter):
    class Failing(fake_adapter):
        def run(self, *args, **kwargs):
            return replace(super().run(*args, **kwargs), stderr_tail="Invalid API key")

    record = run_trial(_task(tmp_path), Failing(), _setup(tmp_path, "bare"), 0)
    assert record["stderr_tail"] == "Invalid API key"


def test_the_oracle_alone_gets_the_oracle_env(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=["echo ${SECRET:-unset}"], answer={"P8": 42})
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "bare", oracle_env={"SECRET": "s"}), 0)
    assert adapter.outputs == ["unset\n"] and "SECRET" not in adapter.calls[0]["env"]
    assert record["oracle"]["secret"] == "s" and record["success"] is True


@pytest.mark.parametrize("argv", [["/no/such/oracle"], [sys.executable, "-c", "import sys; sys.exit(3)"],
                                  [sys.executable, "-c", "print('not json')"]])
def test_an_oracle_that_cannot_judge_is_an_oracle_error(tmp_path, fake_adapter, argv):
    record = run_trial(_task(tmp_path, argv), fake_adapter(answer={"P8": 42}), _setup(tmp_path, "bare"), 0)
    assert "oracle_error" in record["oracle"] and record["success"] is False


def test_an_oracle_that_times_out_is_an_oracle_error(tmp_path, fake_adapter, monkeypatch):
    monkeypatch.setattr(trial, "ORACLE_TIMEOUT", 1)
    argv = [sys.executable, "-c", "import time; time.sleep(30)"]
    record = run_trial(_task(tmp_path, argv), fake_adapter(), _setup(tmp_path, "bare"), 0)
    assert "oracle_error" in record["oracle"] and record["success"] is False


@pytest.mark.parametrize("plant, named", [
    ("ln -s {secret} answer.json", "answer.json"),
    ("mkdir results && ln -s ../../../../secret.json results/P8", "results/P8"),
    ("ln -s /nowhere/at-all dangling", "dangling"),
    ("cd .. && rmdir work && ln -s {hidden} work", "work"),
])
def test_a_link_out_of_the_trial_keeps_the_oracle_from_running(tmp_path, fake_adapter, plant, named):
    secret = tmp_path / "secret.json"
    secret.write_text('{"P8": 42}')
    command = plant.format(secret=secret, hidden=tmp_path / "task")
    record = run_trial(_task(tmp_path), fake_adapter(commands=[command]), _setup(tmp_path, "bare"), 0)
    assert record["harness_error"].startswith("oracle:") and named in record["harness_error"]
    assert record["oracle"] == {} and record["success"] is False


def test_links_inside_the_trial_and_into_supplied_directories_are_followed(tmp_path, fake_adapter):
    for name in ("solver", "tools-used"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "lib").write_text("")
    command = (f"ln -s {tmp_path}/solver/lib shown && ln -s {tmp_path}/tools-used/lib path && "
               "ln -s ../home home && echo x > real && ln -s real near")
    setup = _setup(tmp_path, "bare", solver_path=(tmp_path / "tools-used",))
    record = run_trial(_task(tmp_path), fake_adapter(commands=[command], answer={"P8": 42}), setup, 0)
    assert record["harness_error"] is None and record["success"] is True


def test_a_folder_the_harness_cannot_list_keeps_the_oracle_from_running(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=["mkdir shut && chmod 111 shut"], answer={"P8": 42})
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "bare"), 0)
    assert record["harness_error"].startswith("oracle:") and record["success"] is False


def test_only_a_decoded_launch_with_a_non_zero_exit_is_a_failed_launch(tmp_path, fake_adapter):
    lines = r'''printf '\377\n{"exit_code": 2}\n{"exit_code": 0}\nnot json\n[1]\n' > ../launches.jsonl'''
    record = run_trial(_task(tmp_path), fake_adapter(commands=[lines]), _setup(tmp_path, "bare"), 0)
    assert (record["launches"], record["failed_launches"], record["undecodable_launches"]) == (2, 1, 3)
    assert record["harness_error"] is None


@pytest.mark.parametrize("plant", ["mkfifo ../launches.jsonl", "ln -s /dev/zero ../launches.jsonl",
                                   "mkdir ../launches.jsonl"])
def test_a_launch_log_that_is_no_plain_file_is_a_harness_error_in_a_written_record(tmp_path, fake_adapter, plant):
    record = run_trial(_task(tmp_path), fake_adapter(commands=[plant]), _setup(tmp_path, "bare"), 0)
    assert record["harness_error"].startswith("record:") and record["success"] is False
    assert (_folder(tmp_path) / "task_record.json").exists()


def test_a_tree_the_harness_cannot_digest_still_leaves_a_record(tmp_path, fake_adapter, repo, patch):
    adapter = fake_adapter(commands=["chmod 000 tree/src/a.txt"], answer={"P8": 42})
    record = run_trial(_tree_task(tmp_path, repo), adapter, _setup(tmp_path, "bare", tree_patch=patch), 0)
    assert record["harness_error"].startswith("record:") and record["tree_after"] is None
    assert record["success"] is False and (_folder(tmp_path) / "task_record.json").exists()


def test_git_failure_is_raised(tmp_path):
    with pytest.raises(subprocess.CalledProcessError):
        _git(tmp_path, "rev-parse", "HEAD")


def _call(number, command):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": number, "name": "Bash", "input": {"command": command}}]}}


def _result(number, content):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": number, "content": content}]}}


def test_only_an_omnidriver_call_can_be_refused(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=['echo \'{"status": "failed"}\'', "omnidriver plan"])
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "omnid"), 0)
    assert record["refusals"] == 1


def test_refusals_read_compact_json_and_text_blocks_and_ignore_other_ids():
    transcript = [
        _call("a", "omnidriver run"), _result("a", '{"status":"failed","code":"x"}'),
        _call("b", "omnidriver run"), _result("b", [{"type": "text", "text": "note"}, {"type": "text", "text": '{"status": "failed", "code": "y"}'}]),
        _call("c", "omnidriver run"), _result("c", '{"status": "passed"}'),
        _call("f", "omnidriver sweep-run"), _result("f", '{"status": "failed", "cases_failed": 1}'),
        _call("d", "ls"), _result("d", '{"status": "failed"}'),
        _result("e", '{"status": "failed"}'),
    ]
    assert _refusals(transcript) == 2


def test_refusals_skip_an_event_whose_message_is_text():
    assert _refusals([{"type": "system", "subtype": "permission_denied", "message": "refused"}]) == 0
