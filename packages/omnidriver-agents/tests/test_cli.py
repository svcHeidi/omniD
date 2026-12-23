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


def _no_batch_flags(args):
    for flag in ("--model", "--condition", "--repeats"):
        at = args.index(flag)
        del args[at:at + 2]
    return args


def _fake_trials(monkeypatch, leaking=()):
    """Stand in for the trials; a probe reports an open attempt in the ``leaking`` conditions."""
    started = []
    trial = dict.fromkeys(("task", "adapter", "condition", "index", "success", "seconds"))
    monkeypatch.setattr(cli, "load_task", lambda path, supplied: None)
    monkeypatch.setattr(cli, "run_trial", lambda task, adapter, setup, index: (
        started.append((adapter.name, setup.condition))
        or (_probe_record(setup.condition in leaking) if adapter.name == "probe" else trial)))
    return started


def test_a_batch_is_refused_when_the_probe_of_any_of_its_conditions_finds_a_leak(tmp_path, monkeypatch):
    _commit(tmp_path)
    started = _fake_trials(monkeypatch, leaking={"omnid"})
    assert main(_args(tmp_path, tmp_path, "--condition", "bare")) == 1
    assert started == [("probe", "omnid"), ("probe", "bare")]
    written = json.loads((tmp_path / "out" / "probe.json").read_text())
    assert {condition: result["passed"] for condition, result in written.items()} == {"omnid": False, "bare": True}


def test_a_batch_runs_after_each_of_its_conditions_passes_the_probe(tmp_path, monkeypatch):
    _commit(tmp_path)
    started = _fake_trials(monkeypatch)
    assert main(_args(tmp_path, tmp_path, "--condition", "bare")) == 0
    assert started == [("probe", "omnid"), ("probe", "bare"), ("claude-code:haiku", "omnid"),
                       ("claude-code:haiku", "bare")]
    assert set(json.loads((tmp_path / "out" / "probe.json").read_text())) == {"omnid", "bare"}


@pytest.mark.parametrize("flags, conditions", [((), ["bare"]), (("--condition", "omnid"), ["omnid"]),
                                               (("--condition", "omnid", "--condition", "bare"), ["omnid", "bare"])])
@pytest.mark.parametrize("leaks", [False, True])
def test_probe_runs_one_trial_per_condition_bare_by_default(tmp_path, monkeypatch, capsys, flags, conditions, leaks):
    _commit(tmp_path)
    started = _fake_trials(monkeypatch, leaking=set(conditions) if leaks else ())
    args = _no_batch_flags(_args(tmp_path, tmp_path))
    assert main(["probe", *args[1:], *flags]) == int(leaks)
    assert started == [("probe", condition) for condition in conditions]
    printed = json.loads(capsys.readouterr().out)
    assert {condition: result["passed"] for condition, result in printed.items()} == dict.fromkeys(conditions, not leaks)
