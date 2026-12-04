"""A small cardiacFOAM repository on disk whose ``applications/utilities`` build the utilities a test names, each with
the one-line ``Make/files`` cardiacFOAM writes, for the stack to read the way it reads a supplied repository."""
from __future__ import annotations

import dataclasses
from pathlib import Path

from omnidriver.core.repository import Repository, read_repository


def write_repository(root: Path, *utilities: str, manifests: dict[str, str] | None = None) -> Repository:
    """``root`` as a repository building ``utilities``, with the given ``utility.manifest.toml`` texts by name."""
    for folder in ("tutorials", "src", "applications/scripts"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    (root / "omnidriver.toml").write_text(
        'plugin = "cardiacfoam"\ntutorials = "tutorials"\nsource = "src"\nscripts = "applications/scripts"\n'
    )
    for name in utilities:
        folder = root / "applications" / "utilities" / name
        (folder / "Make").mkdir(parents=True, exist_ok=True)
        (folder / "Make" / "files").write_text(f"{name}.C\n\nEXE = $(FOAM_USER_APPBIN)/{name}\n")
        if name in (manifests or {}):
            (folder / "utility.manifest.toml").write_text(manifests[name])
    return read_repository(root)


def with_utilities(context, root: Path, *utilities: str, manifests: dict[str, str] | None = None):
    """``context`` with a supplied repository building ``utilities``, as ``--repo`` supplies one."""
    return dataclasses.replace(context, repository=write_repository(root, *utilities, manifests=manifests))
