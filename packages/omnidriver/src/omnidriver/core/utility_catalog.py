"""A solver utility as the stack describes it from the supplied repository.

Core reads a utility's name, its outputs and whether the solver's description of it could be read; its description
and command line are passed through to the agent unread."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .runtime.models import _validate_path_pattern

if TYPE_CHECKING:
    from .plugin_interface import DriverContext

#: Why a stack lists no utility when no repository was supplied; ``describe`` and a refused command say it.
NO_REPOSITORY = "no repository was supplied (--repo), so none of its utilities is listed or authorized"


@dataclass(frozen=True)
class Utility:
    """A program the supplied repository builds.

    ``description``, ``purpose`` and ``example`` are the solver's own prose, empty when it wrote none.
    ``command_line`` is what the program's source declares, in the stack's JSON shape. ``outputs`` are the
    case-relative path patterns the solver says it writes; ``{instance}`` marks one written per instance directory.
    ``manifest_problem`` says why the solver's own description of it could not be read, empty when it could: the
    utility is then described from its source alone, and a step may not run it.
    """

    name: str
    description: str = ""
    purpose: str = ""
    example: str = ""
    command_line: dict[str, Any] = field(default_factory=dict)
    outputs: tuple[str, ...] = ()
    manifest_problem: str = ""

    def __post_init__(self) -> None:
        for pattern in self.outputs:
            _validate_path_pattern(pattern)

    def to_json(self) -> dict[str, Any]:
        return {
            "description": self.description, "purpose": self.purpose, "example": self.example,
            "command_line": self.command_line, "outputs": list(self.outputs),
            **({"manifest_problem": self.manifest_problem} if self.manifest_problem else {}),
        }


def repository_utilities(driver_context: "DriverContext | None") -> dict[str, Utility]:
    """The utilities the supplied repository builds, by name (the stack's ``get_utilities``); none without a
    repository."""
    repository = getattr(driver_context, "repository", None)
    if repository is None:
        return {}
    return driver_context.stack.call("get_utilities", repository=repository)
