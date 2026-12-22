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
