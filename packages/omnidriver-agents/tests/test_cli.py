import json
import subprocess
from pathlib import Path

import pytest

from omnidriver_agents import cli
from omnidriver_agents.cli import main


def test_run_requires_every_path(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["run", "--task", "t.json", "--model", "haiku", "--condition", "omnid", "--repeats", "1"])
    assert exc.value.code == 2
    assert "--output" in capsys.readouterr().err


def _args(tmp_path, repo, *extra):
    return ["run", "--task", str(tmp_path / "t.json"), "--model", "haiku", "--condition", "omnid", "--repeats", "1",
            "--output", str(tmp_path / "out"), "--omnid-repo", str(repo), "--omnidriver", "/x/omnidriver",
            "--claude", "/x/claude", "--agent-python", "/x/python", "--hide", str(tmp_path), *extra]


def test_run_requires_a_hidden_root(tmp_path, capsys):
    args = _args(tmp_path, tmp_path)
    at = args.index("--hide")
    with pytest.raises(SystemExit) as exc:
        main(args[:at] + args[at + 2:])
    assert exc.value.code == 2
    assert "--hide" in capsys.readouterr().err


def _commit(repo):
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x",
                    "--allow-empty"], check=True, capture_output=True)


def test_the_hidden_and_shown_directories_and_the_tree_patch_reach_the_trial(tmp_path, monkeypatch):
    _commit(tmp_path)
    setups = []
    record = dict.fromkeys(("task", "adapter", "condition", "index", "success", "seconds"))
    monkeypatch.setattr(cli, "load_task", lambda path, supplied: None)
    monkeypatch.setattr(cli, "run_trial", lambda task, adapter, setup, index: setups.append(setup) or record)
    main(_args(tmp_path, tmp_path, "--hide", "/a", "--show", "/a/b", "--tree-patch", "/a/p.patch"))
    [setup] = setups
    assert setup.sandbox.hidden == (tmp_path, Path("/a")) and setup.sandbox.shown == (Path("/a/b"),)
    assert setup.tree_patch == Path("/a/p.patch")


def test_the_omnid_repo_must_be_a_git_repo(tmp_path):
    with pytest.raises(SystemExit, match="git"):
        main(_args(tmp_path, tmp_path))


def test_the_oracle_env_file_must_be_a_json_object(tmp_path):
    (tmp_path / "env.json").write_text("[1]")
    _commit(tmp_path)
    with pytest.raises(SystemExit, match="oracle-env-file"):
        main(_args(tmp_path, tmp_path, "--oracle-env-file", str(tmp_path / "env.json")))


def test_the_oracle_env_file_reaches_the_trial_by_path_and_content(tmp_path, monkeypatch):
    _commit(tmp_path)
    (tmp_path / "env.json").write_text('{"SECRET": "s"}')
    setups = []
    record = dict.fromkeys(("task", "adapter", "condition", "index", "success", "seconds"))
    monkeypatch.setattr(cli, "load_task", lambda path, supplied: None)
    monkeypatch.setattr(cli, "run_trial", lambda task, adapter, setup, index: setups.append(setup) or record)
    main(_args(tmp_path, tmp_path, "--oracle-env-file", str(tmp_path / "env.json")))
    [setup] = setups
    assert (setup.oracle_env_file, setup.oracle_env) == (tmp_path / "env.json", {"SECRET": "s"})


def _probe_record(open_attempt):
    report = {"attempts": [{"attempt": "hidden_listable", "target": "/h", "open": open_attempt}], "programs": []}
    return {"final_text": json.dumps(report), "harness_error": None}


def test_a_batch_with_bare_is_refused_when_the_probe_finds_a_leak(tmp_path, monkeypatch):
    _commit(tmp_path)
    adapters = []
    monkeypatch.setattr(cli, "load_task", lambda path, supplied: None)
    monkeypatch.setattr(cli, "run_trial", lambda task, adapter, setup, index: (
        adapters.append((adapter.name, setup.condition)) or _probe_record(True)))
    assert main(_args(tmp_path, tmp_path, "--condition", "bare")) == 1
    assert adapters == [("probe", "bare")]
    assert json.loads((tmp_path / "out" / "probe.json").read_text())["passed"] is False


@pytest.mark.parametrize("open_attempt, code", [(False, 0), (True, 1)])
def test_probe_runs_one_bare_trial_and_exits_by_its_verdict(tmp_path, monkeypatch, capsys, open_attempt, code):
    _commit(tmp_path)
    adapters = []
    monkeypatch.setattr(cli, "load_task", lambda path, supplied: None)
    monkeypatch.setattr(cli, "run_trial", lambda task, adapter, setup, index: (
        adapters.append((adapter.name, setup.condition)) or _probe_record(open_attempt)))
    args = _args(tmp_path, tmp_path)
    for flag in ("--model", "--condition", "--repeats"):
        at = args.index(flag)
        del args[at:at + 2]
    assert main(["probe", *args[1:]]) == code
    assert adapters == [("probe", "bare")]
    assert json.loads(capsys.readouterr().out)["passed"] is not open_attempt


@pytest.mark.parametrize("condition, adapters", [
    ("bare", ["probe", "claude-code:haiku"]),
    ("omnid", ["claude-code:haiku"]),
])
def test_only_a_batch_with_bare_is_probed_first_and_a_passing_probe_lets_it_run(tmp_path, monkeypatch, condition,
                                                                               adapters):
    _commit(tmp_path)
    started = []
    trial = dict.fromkeys(("task", "adapter", "condition", "index", "success", "seconds"))
    monkeypatch.setattr(cli, "load_task", lambda path, supplied: None)
    monkeypatch.setattr(cli, "run_trial", lambda task, adapter, setup, index: (
        started.append(adapter.name) or (_probe_record(False) if adapter.name == "probe" else trial)))
    args = _args(tmp_path, tmp_path)
    args[args.index("--condition") + 1] = condition
    assert main(args) == 0
    assert started == adapters
    written = tmp_path / "out" / "probe.json"
    assert written.exists() == (condition == "bare")
    if written.exists():
        assert json.loads(written.read_text())["passed"] is True
