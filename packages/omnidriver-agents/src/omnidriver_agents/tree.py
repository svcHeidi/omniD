"""A trial's native tree: exported from git, patched and checked for omniD's name, digested before and after."""

from __future__ import annotations

import hashlib
import io
import os
import re
import stat
import subprocess
import tarfile
from pathlib import Path

# Bounded, so that "omnidirectional" and chance letters inside an encoded string do not match.
OMNID_WORD = re.compile(rb"(?<![A-Za-z0-9])omnid(?:river\w*)?(?![A-Za-z])", re.IGNORECASE)


def names_omnid(text: str) -> bool:
    """Whether ``text`` names omniD."""
    return OMNID_WORD.search(os.fsencode(text)) is not None


def export_tree(git_dir: Path, ref: str, dest: Path) -> str:
    """Write ``git archive <ref>`` of ``git_dir`` into ``dest``; return the commit it resolved to."""
    commit = subprocess.run(["git", "-C", str(git_dir), "rev-parse", f"{ref}^{{commit}}"],
                            check=True, capture_output=True, text=True).stdout.strip()
    archive = subprocess.run(["git", "-C", str(git_dir), "archive", commit], check=True, capture_output=True).stdout
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(dest, filter="data")
    return commit


def apply_patch(tree: Path, patch: Path) -> str:
    """``git apply`` ``patch`` inside ``tree``; return its SHA-256. CalledProcessError if it does not apply."""
    subprocess.run(["git", "apply", str(patch.resolve())], cwd=tree, check=True, capture_output=True)
    return hashlib.sha256(patch.read_bytes()).hexdigest()


def omnid_names(tree: Path) -> list[str]:
    """The paths under ``tree`` whose name, content or link target names omniD, sorted."""
    found = []
    for path in tree.rglob("*"):
        if path.is_symlink():
            content = os.fsencode(path.readlink())
        else:
            content = path.read_bytes() if path.is_file() else b""
        if names_omnid(path.name) or OMNID_WORD.search(content):
            found.append(path.relative_to(tree).as_posix())
    return sorted(found)


def restore_file(git_dir: Path, commit: str, relpath: str, tree: Path) -> None:
    """Write ``relpath`` as ``commit`` holds it into ``tree``; ValueError if the commit has no such file."""
    done = subprocess.run(["git", "-C", str(git_dir), "show", f"{commit}:{relpath}"], capture_output=True)
    if done.returncode != 0:
        raise ValueError(f"{commit} of {git_dir} holds no {relpath}")
    (tree / relpath).write_bytes(done.stdout)


def digest_tree(root: Path) -> str:
    """SHA-256 over every path under ``root``, its mode bits and its content; times are ignored."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relpath = path.relative_to(root).as_posix().encode()
        if path.is_symlink():
            digest.update(b"L" + relpath + b"\0" + str(path.readlink()).encode() + b"\0")
        elif path.is_file():
            mode = f"{stat.S_IMODE(path.stat().st_mode):o}".encode()
            digest.update(b"F" + relpath + b"\0" + mode + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()
