import os
from pathlib import Path

import pytest

from omnidriver_agents.sandbox import Sandbox, SandboxError


def _box(tmp_path, **over):
    return Sandbox(hidden=(tmp_path / "home",), shown=(tmp_path / "home" / "build",), platform="darwin", **over)


def test_the_profile_denies_hidden_roots_then_allows_shown_ones_and_the_writable_folder(tmp_path):
    text = _box(tmp_path).profile(also_shown=[tmp_path / "home" / "env"], writable=tmp_path / "home" / "t" / "agent")
    home = os.path.realpath(tmp_path / "home")
    deny = text.index(f'(deny file-read* (subpath "{home}"))')
    assert text.startswith("(version 1)\n(allow default)\n")
    assert deny < text.index(f'(allow file-read* (subpath "{home}/build"))')
    assert f'(allow file-read* (subpath "{home}/env"))' in text


def test_writes_are_denied_everywhere_but_the_writable_folder_and_the_shell_devices(tmp_path):
    lines = _box(tmp_path).profile(also_shown=[], writable=tmp_path / "home" / "t" / "agent").splitlines()
    home = os.path.realpath(tmp_path / "home")
    tail = lines[lines.index("(deny file-write*)"):]
    assert tail[:3] == [
        "(deny file-write*)",
        f'(allow file-read* file-write* (subpath "{home}/t/agent"))',
        '(allow file-write* (literal "/dev/null") (literal "/dev/tty") (literal "/dev/dtracehelper") '
        '(regex #"^/dev/ttys[0-9]+$") (regex #"^/dev/fd/"))',
    ]
    assert [line for line in lines if line.startswith("(allow") and "file-write" in line] == tail[1:3]


def test_no_program_can_be_started_outside_the_profile_by_a_system_service(tmp_path):
    lines = _box(tmp_path).profile(also_shown=[], writable=tmp_path / "agent").splitlines()
    assert lines[-3:] == ["(deny job-creation)", "(deny lsopen)", "(deny appleevent-send)"]


def test_every_ancestor_of_a_shown_directory_inside_a_hidden_root_keeps_its_metadata(tmp_path):
    text = _box(tmp_path).profile(also_shown=[], writable=tmp_path / "home" / "t" / "agent")
    assert f'(allow file-read-metadata (literal "{os.path.realpath(tmp_path / "home")}"))' in text


def test_a_hidden_root_given_through_a_symlink_is_named_by_its_real_path(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    text = Sandbox(hidden=(tmp_path / "link",), platform="darwin").profile([], tmp_path / "real" / "agent")
    assert f'(subpath "{os.path.realpath(tmp_path / "real")}")' in text and "link" not in text


def test_a_quote_or_backslash_in_a_path_is_escaped(tmp_path):
    text = Sandbox(hidden=(tmp_path / 'a"b\\c',), platform="darwin").profile([], tmp_path / "agent")
    assert 'a\\"b\\\\c' in text


def test_hides_is_true_under_a_hidden_root_and_false_under_a_shown_directory(tmp_path):
    box = _box(tmp_path)
    assert box.hides(tmp_path / "home" / "tasks") and not box.hides(tmp_path / "home" / "build" / "lib")
    assert not box.hides(tmp_path / "elsewhere")
    assert not Sandbox(hidden=(tmp_path,), shown=box.shown, platform="darwin").hides(tmp_path / "home")


@pytest.mark.parametrize("box", [Sandbox(hidden=(Path("/h"),), platform="linux"), Sandbox(hidden=(), platform="darwin")])
def test_a_platform_without_the_sandbox_or_no_hidden_root_is_refused(box):
    with pytest.raises(SandboxError):
        box.check()


def test_the_launcher_names_the_profile_file(tmp_path):
    assert _box(tmp_path).launcher(tmp_path / "p.sb") == ["/usr/bin/sandbox-exec", "-f", str(tmp_path / "p.sb")]
