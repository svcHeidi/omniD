import hashlib
import subprocess

import pytest

from omnidriver_agents.tree import apply_patch, digest_tree, export_tree, names_omnid, omnid_names, restore_file


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_export_is_the_committed_tree_only(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    _git(src, "init", "-q")
    (src / "a.txt").write_text("a")
    _git(src, "add", "a.txt")
    _git(src, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "a")
    (src / "untracked.txt").write_text("u")
    commit = export_tree(src, "HEAD", tmp_path / "out")
    assert len(commit) == 40
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["a.txt"]


def test_digest_changes_with_content_and_not_with_mtime(tmp_path):
    (tmp_path / "f").write_text("x")
    before = digest_tree(tmp_path)
    (tmp_path / "f").touch()
    assert digest_tree(tmp_path) == before
    (tmp_path / "f").write_text("y")
    assert digest_tree(tmp_path) != before


def test_digest_changes_with_the_mode_bits(tmp_path):
    (tmp_path / "f").write_text("x")
    (tmp_path / "f").chmod(0o644)
    before = digest_tree(tmp_path)
    (tmp_path / "f").chmod(0o755)
    assert digest_tree(tmp_path) != before


@pytest.fixture
def exported(tmp_path, repo):
    export_tree(repo, "HEAD", tmp_path / "export")
    return tmp_path / "export"


def test_omnid_names_reads_names_and_bytes(exported):
    assert omnid_names(exported) == ["README.md", "data.bin", "omnidriver.toml"]


def test_omnid_names_reads_directory_names_and_link_targets(tmp_path):
    (tmp_path / ".OmniD").mkdir()
    (tmp_path / "link").symlink_to("omnidriver-scratch")
    assert omnid_names(tmp_path) == [".OmniD", "link"]


def test_a_text_names_omnid_in_any_case():
    assert names_omnid("Pass to OmniDriver") and not names_omnid("omni driver")


@pytest.mark.parametrize("text", ["omnidriver", "omniD", "OmniD", "omnidriver-verify", "OMNIDRIVER_SCRATCH_DIR",
                                  "omnid-agent-trials", "omnid_repo", "import omnidriver.core", "omnidrivers"])
def test_omnids_own_names_name_omnid(text):
    assert names_omnid(text)


@pytest.mark.parametrize("text", ["omnidirectional", "somnid", "xoMnIdQ"])
def test_a_word_that_only_contains_the_letters_does_not_name_omnid(text):
    assert not names_omnid(text)


def test_a_patch_is_applied_and_its_digest_returned(exported, patch):
    assert apply_patch(exported, patch) == hashlib.sha256(patch.read_bytes()).hexdigest()
    assert omnid_names(exported) == []


def test_a_patch_that_does_not_apply_raises(exported, tmp_path):
    bad = tmp_path / "bad.patch"
    bad.write_text("--- a/none\n+++ b/none\n@@ -1 +1 @@\n-x\n+y\n")
    with pytest.raises(subprocess.CalledProcessError):
        apply_patch(exported, bad)


def test_restore_file_writes_the_committed_content(repo, exported, patch):
    apply_patch(exported, patch)
    restore_file(repo, "HEAD", "omnidriver.toml", exported)
    assert (exported / "omnidriver.toml").read_text() == 'plugin = "toy"\n'


def test_restoring_a_file_the_commit_lacks_is_refused(repo, exported):
    with pytest.raises(ValueError, match="absent.toml"):
        restore_file(repo, "HEAD", "absent.toml", exported)
