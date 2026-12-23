import hashlib

import pytest

from omnidriver_agents.guidance import GuidanceError, load_guidance


def _repo(tmp_path, runner_required=("agent-handbook/runner.md",), runner_optional=()):
    (tmp_path / "agent-handbook").mkdir()
    (tmp_path / "AGENTS.md").write_text("router\n")
    (tmp_path / "agent-handbook/runner.md").write_text("runner\n")
    required = "\n".join(f"      - {p}" for p in runner_required)
    optional = "".join(f"      - {p}\n" for p in runner_optional)
    if optional:
        optional = f"    optional:\n{optional}"
    (tmp_path / "agent-handbook/guidance-manifest.yaml").write_text(
        f"version: 1\ncommon:\n  - AGENTS.md\nroles:\n  runner:\n    required:\n{required}\n{optional}"
    )
    return tmp_path


def test_common_then_required_files_with_their_hashes(tmp_path):
    guidance = load_guidance(_repo(tmp_path), "runner")
    assert [p for p, _ in guidance.files] == ["AGENTS.md", "agent-handbook/runner.md"]
    assert guidance.files[0][1] == hashlib.sha256(b"router\n").hexdigest()
    assert guidance.text.index("router") < guidance.text.index("runner")


def test_optional_files_are_returned_apart_from_the_injected_text(tmp_path):
    (tmp_path / "GUIDE.md").write_text("guide\n")
    guidance = load_guidance(_repo(tmp_path, runner_optional=("GUIDE.md",)), "runner")
    assert guidance.optional == (("GUIDE.md", hashlib.sha256(b"guide\n").hexdigest(), b"guide\n"),)
    assert [p for p, _ in guidance.files] == ["AGENTS.md", "agent-handbook/runner.md"]
    assert "guide\n" not in guidance.text


def test_a_role_with_no_optional_key_has_no_optional_files(tmp_path):
    assert load_guidance(_repo(tmp_path), "runner").optional == ()


@pytest.mark.parametrize("key", ["runner_required", "runner_optional"])
def test_a_missing_listed_file_fails(tmp_path, key):
    with pytest.raises(GuidanceError, match="nope.md"):
        load_guidance(_repo(tmp_path, **{key: ("agent-handbook/nope.md",)}), "runner")


def test_an_unknown_role_fails(tmp_path):
    with pytest.raises(GuidanceError, match="pilot"):
        load_guidance(_repo(tmp_path), "pilot")
