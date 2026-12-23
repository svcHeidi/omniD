import json
import subprocess
from pathlib import Path

import pytest

from omnidriver_agents.adapters import AdapterResult


class FakeAdapter:
    """Plays a script: each step is a shell command run in the trial folder, then a final answer."""

    name = "fake"
    tools = ("Bash",)

    def __init__(self, commands=(), answer=None, init=None, error=None):
        self.commands, self.answer, self.error = commands, answer, error
        self.init = {"tools": list(self.tools), "skills": []} if init is None else init
        self.calls, self.outputs = [], []

    def version(self):
        return "fake-1"

    def run(self, prompt, system, cwd, env, wall_seconds, launcher=()):
        self.calls.append({"prompt": prompt, "system": system, "cwd": cwd, "env": env, "launcher": list(launcher)})
        if self.error:
            raise self.error
        transcript = []
        for number, command in enumerate(self.commands):
            out = subprocess.run(command, shell=True, cwd=cwd, env=env, capture_output=True, text=True)
            self.outputs.append(out.stdout)
            transcript.append({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": f"t{number}", "name": "Bash", "input": {"command": command}}]}})
            transcript.append({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"t{number}", "content": out.stdout}]}})
        if self.answer is not None:
            (Path(cwd) / "answer.json").write_text(json.dumps(self.answer))
        return AdapterResult(final_text="done", transcript=transcript, turns=len(self.commands) + 1, cost_usd=0.0,
                             init=self.init)


@pytest.fixture
def tmp_path(tmp_path_factory):
    # pytest names the folder after the test, and a bare trial is refused under a path that names omniD.
    return tmp_path_factory.mktemp("trial")


@pytest.fixture
def fake_adapter():
    return FakeAdapter


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, check=True,
                          capture_output=True).stdout


@pytest.fixture
def repo(tmp_path):
    """A native solver repository that names omniD in a text file, a file name and a binary file."""
    path = tmp_path / "native"
    (path / "src").mkdir(parents=True)
    (path / "README.md").write_text("run it\nuse omnidriver describe\n")
    (path / "omnidriver.toml").write_text('plugin = "toy"\n')
    (path / "data.bin").write_bytes(b"\xff\x00OmniD\xfe")
    (path / "src/a.txt").write_text("a\n")
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        _git(path, *args)
    return path


@pytest.fixture
def patch(tmp_path, repo):
    """The patch that takes every mention of omniD out of ``repo``."""
    (repo / "omnidriver.toml").unlink()
    (repo / "data.bin").unlink()
    (repo / "README.md").write_text("run it\n")
    path = tmp_path / "strip.patch"
    path.write_bytes(_git(repo, "diff", "--binary"))
    _git(repo, "checkout", "-q", "--", ".")
    return path
