"""A case keeps each option of a dictionary as ``constant/<file>.<variant>`` and the plain ``constant/<file>`` as a
tracked link to its default. A record's ``variant_links`` names the file each link points at for a study's options,
as the case's ``Allrun`` links them whatever its options; staging makes the links, and the tracked tree is never
written."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from omnidriver.core.tutorial_records import AxisContract, AxisResult, TutorialRecordError


def variant(document: str, word: str) -> dict[str, str]:
    """The link of ``document`` to its variant ``<file>.<word>``."""
    return {document: f"{PurePosixPath(document).name}.{word}"}


def variant_axis(name: str, *, variants: tuple[str, ...], description: str) -> AxisContract:
    """An axis whose value is one of ``variants``; the record's ``variant_links`` links the document to it."""
    menu = {"menu": list(variants)}

    def resolve(value: Any, staged_case_root) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        if value not in variants:
            raise TutorialRecordError(f"{name} axis: {value!r} is not one of {list(variants)}", code="axis_rule", rule=menu)
        return AxisResult()

    return AxisContract(name=name, value_kind="word", unit=None, resolve=resolve, description=description)
