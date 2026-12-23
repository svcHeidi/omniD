"""The macOS sandbox profile a trial's agent runs under."""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


class SandboxError(ValueError):
    """A trial that cannot be isolated."""


def _real(path: Path) -> Path:
    return Path(os.path.realpath(path))


def _quoted(path: Path) -> str:
    text = str(path).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


# The devices a shell and its pipes write to.
_DEVICE_WRITES = ('(allow file-write* (literal "/dev/null") (literal "/dev/tty") (literal "/dev/dtracehelper") '
                  '(regex #"^/dev/ttys[0-9]+$") (regex #"^/dev/fd/"))')
# A program started by launchd, Launch Services or an Apple event runs outside the profile.
_SERVICE_DENIES = ("(deny job-creation)", "(deny lsopen)", "(deny appleevent-send)")


@dataclass(frozen=True)
class Sandbox:
    """A macOS sandbox that hides the `hidden` roots except the `shown` directories."""

    hidden: tuple[Path, ...]
    shown: tuple[Path, ...] = ()
    platform: str = sys.platform

    def check(self) -> None:
        """Raise SandboxError unless the platform has the sandbox and a hidden root is supplied."""
        if self.platform != "darwin":
            raise SandboxError(f"no sandbox on platform {self.platform!r}: trials are isolated on darwin only")
        if not self.hidden:
            raise SandboxError("no hidden root was supplied: there is nothing to isolate the trial from")

    def hides(self, path: Path) -> bool:
        """Whether the agent can read nothing of `path`: it is hidden, and no shown directory holds or lies in it."""
        real = _real(path)
        if not any(real.is_relative_to(_real(root)) for root in self.hidden):
            return False
        return not any(real.is_relative_to(shown) or shown.is_relative_to(real) for shown in map(_real, self.shown))

    def profile(self, also_shown: Sequence[Path], writable: Path) -> str:
        """The profile text: `also_shown` is readable beside `shown`; only `writable` and the devices are written."""
        hidden = [_real(root) for root in self.hidden]
        readable = [_real(path) for path in (*self.shown, *also_shown)]
        writable = _real(writable)
        # Resolving a path below a denied root needs the metadata of each directory on the way down.
        ancestors = sorted({
            parent
            for path in (*readable, writable)
            for parent in path.parents
            if any(parent.is_relative_to(root) for root in hidden)
        })
        # The last matching rule wins, so the allows follow the denies.
        lines = [
            "(version 1)",
            "(allow default)",
            *(f"(deny file-read* (subpath {_quoted(root)}))" for root in hidden),
            *(f"(allow file-read-metadata (literal {_quoted(parent)}))" for parent in ancestors),
            *(f"(allow file-read* (subpath {_quoted(path)}))" for path in readable),
            "(deny file-write*)",
            f"(allow file-read* file-write* (subpath {_quoted(writable)}))",
            _DEVICE_WRITES,
            *_SERVICE_DENIES,
        ]
        return "\n".join(lines) + "\n"

    def launcher(self, profile_path: Path) -> list[str]:
        """The argv prefix that runs a command under the profile file."""
        return ["/usr/bin/sandbox-exec", "-f", str(profile_path)]
