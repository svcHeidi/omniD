"""The variant axis: a case keeps each option of a dictionary as ``constant/<file>.<variant>`` and the plain
``constant/<file>`` as a tracked link to its default; the axis re-points the staged link, as the case's ``Allrun``
does, and never writes the tracked tree."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from omnidriver.core.tutorial_records import AxisContract, AxisResult, TutorialRecordError


def variant_axis(name: str, *, document: str, variants: tuple[str, ...], description: str) -> AxisContract:
    """An axis whose value, one of ``variants``, links the staged ``document`` to ``<document>.<value>``."""
    menu = {"menu": list(variants)}

    def resolve(value: Any, staged_case_root) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value not in variants:
            raise TutorialRecordError(f"{name} axis: {value!r} is not one of {list(variants)}", code="axis_rule", rule=menu)
        return AxisResult(links={document: f"{PurePosixPath(document).name}.{value}"})

    return AxisContract(name=name, value_kind="word", unit=None, resolve=resolve, description=description)


def held_variant(staged_case_root, document: str, default: str) -> str:
    """The variant the staged ``document`` links to (``<file>.<variant>``), or ``default`` when it is a plain file,
    as a stager that copies a link's target leaves it."""
    import os
    from pathlib import Path

    path = Path(staged_case_root) / document
    prefix = f"{PurePosixPath(document).name}."
    if path.is_symlink() and os.readlink(path).startswith(prefix):
        return os.readlink(path)[len(prefix):]
    return default
