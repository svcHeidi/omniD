import json
import os
import subprocess
import sys

import pytest

from omnidriver_agents.shims import write_shims


def test_a_shim_runs_the_real_program_and_logs_it(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "solver").write_text("#!/bin/sh\necho ran \"$@\"\nexit 3\n")
    (real / "solver").chmod(0o755)
    shims = tmp_path / "shims"
    log = tmp_path / "launches.jsonl"
    write_shims(shims, ("solver",), log, sys.executable)
    env = {**os.environ, "PATH": f"{shims}:{real}:/usr/bin:/bin"}
    result = subprocess.run(["solver", "-x", "1"], env=env, capture_output=True, text=True)
    assert result.returncode == 3
    assert result.stdout == "ran -x 1\n"
    entry = json.loads(log.read_text())
    assert entry["program"] == "solver" and entry["argv"] == ["-x", "1"] and entry["exit_code"] == 3
    assert entry["parent"]["pid"] == os.getpid() and entry["parent"]["command"]
    assert shims.joinpath("solver").read_text().startswith(f"#!{sys.executable}\n")


def test_a_missing_program_is_logged_as_127(tmp_path):
    shims, log = tmp_path / "shims", tmp_path / "launches.jsonl"
    write_shims(shims, ("ghost",), log, sys.executable)
    env = {**os.environ, "PATH": f"{shims}:/usr/bin:/bin"}
    assert subprocess.run(["ghost"], env=env, capture_output=True).returncode == 127
    assert json.loads(log.read_text())["exit_code"] == 127


@pytest.mark.parametrize("ps", ["absent", "not executable"])
def test_a_shim_that_cannot_run_ps_still_runs_the_program_and_logs_it(tmp_path, ps):
    real = tmp_path / "real"
    real.mkdir()
    (real / "solver").write_text("#!/bin/sh\nexit 3\n")
    (real / "solver").chmod(0o755)
    if ps == "not executable":
        (real / "ps").write_text("")
    shims, log = tmp_path / "shims", tmp_path / "launches.jsonl"
    write_shims(shims, ("solver",), log, sys.executable)
    env = {**os.environ, "PATH": f"{shims}:{real}"}
    assert subprocess.run([str(shims / "solver")], env=env, capture_output=True).returncode == 3
    entry = json.loads(log.read_text())
    assert entry["parent"] == {"pid": os.getpid(), "command": None} and entry["exit_code"] == 3
