"""The guidance an agent receives for a role, resolved from the repository's manifest with each file's hash."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import yaml

MANIFEST = "agent-handbook/guidance-manifest.yaml"


class GuidanceError(ValueError):
    """The manifest names a role or a file that does not exist."""


@dataclass(frozen=True)
class Guidance:
    text: str
    files: tuple[tuple[str, str], ...]
    optional: tuple[tuple[str, str, bytes], ...]


def _read(repo: Path, relpath: str) -> tuple[str, str, bytes]:
    path = repo / relpath
    if not path.is_file():
        raise GuidanceError(f"{MANIFEST} lists {relpath}, which does not exist")
    data = path.read_bytes()
    return relpath, hashlib.sha256(data).hexdigest(), data


def load_guidance(repo: Path, role: str) -> Guidance:
    """The manifest's ``common`` files, then the role's ``required`` ones, concatenated, each hashed.

    The role's ``optional`` files are returned with their content and left out of the text.
    """
    manifest = yaml.safe_load((repo / MANIFEST).read_text())
    if role not in manifest["roles"]:
        raise GuidanceError(f"{MANIFEST} has no role {role!r}")
    entry = manifest["roles"][role]
    required = [_read(repo, relpath) for relpath in [*manifest["common"], *entry["required"]]]
    optional = tuple(_read(repo, relpath) for relpath in entry.get("optional", []))
    text = "\n\n".join(f"<file path=\"{relpath}\">\n{data.decode()}\n</file>" for relpath, _, data in required)
    return Guidance(text=text, files=tuple((relpath, digest) for relpath, digest, _ in required), optional=optional)
