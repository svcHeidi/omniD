"""Find a record's case by what it physically is, inside a supplied cases root.

A record with a :class:`~omnidriver.core.tutorial_records.CaseSignature` names its case path only as a hint: a solver
moves its tutorials, and a record that followed the path alone would run whatever now sits there, or nothing. The
case's files are read through the stack's config-value reader and compared through its case-value comparator, so
core names no file format and no solver's vocabulary.
"""
from __future__ import annotations

import dataclasses
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from .planning_types import diagnostic
from .provider_stack import MemberAbsent
from .tutorial_records import ABSENT, CaseSignature, TutorialRecord, TutorialRecordError

if TYPE_CHECKING:
    from .plugin_interface import DriverContext

REGRESSION_ROLE = "case.regression_test"
_REGRESSION_SLOT = "regression"
_ABSENT_SHOWN = "absent"
_PRESENT_SHOWN = "present"


def regression_script(driver_context: "DriverContext", case: Path) -> Path | None:
    """The case's regression script, where the stack's case-file rules put it, or ``None``."""
    for rule in driver_context.stack.call("get_profile").case_files:
        if rule.role == REGRESSION_ROLE and (case / rule.path).is_file():
            return case / rule.path
    return None


def _shown(value: Any) -> Any:
    return value if value is None or isinstance(value, (str, int, float, bool)) else str(value)


class _Unreadable(Exception):
    """A document a signature reads exists and the stack's reader refused it."""

    def __init__(self, document: Path, error: Exception) -> None:
        super().__init__(f"{document}: {error}")
        self.document = document
        self.error = error


class _Reading:
    """What one directory declares at each slot of a signature, and which slots disagree with it.

    A key the reader finds no value for in a document the case holds is absent, a fact a signature may require; a
    missing document is no absence, and a document the reader refuses is unreadable, never absent.
    """

    def __init__(
        self, case: Path, signature: CaseSignature, read: Callable[..., Any], agree: Callable[..., bool],
        driver_context: "DriverContext",
    ) -> None:
        self.declares: dict[str, Any] = {}
        self.differs: list[str] = []
        for slot, document, key_path, values in signature.slots():
            path = case / document
            if not path.is_file():
                self.declares[slot] = None
                self.differs.append(slot)
                continue
            try:
                current = read(case, document, key_path)
            except (ValueError, OSError) as exc:
                raise _Unreadable(path, exc) from exc
            if current is None:
                self.declares[slot] = _ABSENT_SHOWN
                matches = ABSENT in values
            else:
                present = [value for value in values if value is not ABSENT]
                # Where only absence matches, what the case sets there is no part of the comparison.
                self.declares[slot] = _shown(current) if present else _PRESENT_SHOWN
                matches = any(agree("enum", value, current) for value in present)
            if not matches:
                self.differs.append(slot)
        for document in signature.documents:
            self.declares[document] = (case / document).is_file()
            if not self.declares[document]:
                self.differs.append(document)
        if signature.regression:
            script = regression_script(driver_context, case)
            self.declares[_REGRESSION_SLOT] = script is not None
            if script is None:
                self.differs.append(_REGRESSION_SLOT)

    @property
    def matches(self) -> bool:
        return not self.differs


def _candidates(cases_root: Path, signature: CaseSignature, excluded: Path | None) -> list[Path]:
    """Every directory under the root holding all the documents the signature reads; hidden directories and the
    repository's configuration checks are not walked. A directory lacking one of the signature's ``documents`` is
    still a candidate, so a refusal lists it as a near miss."""
    documents = {document for _slot, document, _key, _values in signature.slots()}
    found = []
    for directory, subdirectories, _files in os.walk(cases_root):
        here = Path(directory)
        subdirectories[:] = sorted(
            name for name in subdirectories
            if not name.startswith(".") and (excluded is None or (here / name).resolve() != excluded)
        )
        if all((here / document).is_file() for document in documents):
            found.append(here)
    return found


def _configuration_checks(driver_context: "DriverContext") -> Path | None:
    repository = driver_context.repository
    return None if repository is None else repository.configuration_checks


def _refusal(record: TutorialRecord, code: str, message: str, detail: dict[str, Any]) -> TutorialRecordError:
    return TutorialRecordError(
        f"tutorial record {record.name!r}: {message}", code=code,
        diagnostics=(diagnostic("error", code, message, source="record", field=record.name, detail=detail),),
    )


def resolve_record_case(
    record: TutorialRecord, cases_root: Path, *, driver_context: "DriverContext",
) -> tuple[TutorialRecord, dict[str, Any]]:
    """The record with ``native_case_relpath`` set to its case under ``cases_root``, and how it was found.

    A record with no signature is returned unchanged (``by: path``). Otherwise the hinted case is used when its
    physics matches (``by: hint``); when there is no hinted case, the one case under the root that matches is used
    and named (``by: signature``, with the ``hint`` it replaces). Refused by name: a hinted case whose physics
    differs (``record_case_differs``), no match (``record_case_not_found``), several (``record_case_ambiguous``),
    and a stack that cannot read a case or a document it refuses (``record_case_unreadable``). Each refusal lists what
    the cases declare. The search skips the supplied repository's ``configuration_checks``; a hint may point into it.
    """
    hint = record.native_case_relpath
    signature = record.signature
    if signature is None:
        return record, {"by": "path", "path": hint}
    try:
        read = driver_context.stack.call("get_config_value_reader")
        agree = driver_context.stack.call("get_case_value_comparator")
    except MemberAbsent as exc:
        raise TutorialRecordError(
            f"tutorial record {record.name!r} declares a case signature the stack cannot read: {exc}",
            code="record_case_unreadable",
        ) from exc
    root = Path(cases_root)
    expected = signature.to_json()
    excluded = _configuration_checks(driver_context)

    def reading(case: Path) -> _Reading:
        try:
            return _Reading(case, signature, read, agree, driver_context)
        except _Unreadable as exc:
            raise _refusal(
                record, "record_case_unreadable",
                f"{relpath(exc.document)} cannot be read, so whether it sets the signature's keys is unknown",
                {"path": relpath(case), "document": relpath(exc.document), "error": str(exc.error)},
            ) from exc

    def relpath(case: Path) -> str:
        return case.relative_to(root).as_posix()

    def matching_elsewhere(skip: Path | None = None) -> list[tuple[Path, _Reading]]:
        return [
            (case, found) for case in _candidates(root, signature, excluded) if case != skip
            for found in (reading(case),) if found.matches
        ]

    hinted = root / hint if hint else None
    if hinted is not None and hinted.is_dir():
        found = reading(hinted)
        if found.matches:
            return record, {"by": "hint", "path": hint, "signature": expected}
        raise _refusal(
            record, "record_case_differs",
            f"the case at {hint!r} declares other physics than the record's signature ({', '.join(found.differs)})",
            {
                "path": hint, "signature": expected, "declares": found.declares, "differs": found.differs,
                "matching_elsewhere": [relpath(case) for case, _ in matching_elsewhere(skip=hinted)],
            },
        )
    matches = matching_elsewhere()
    if len(matches) == 1:
        case = relpath(matches[0][0])
        # An input that is the record's own case folder (a variant file overlaid onto the name the solver reads)
        # moves with it.
        inputs = tuple(
            dataclasses.replace(item, native_relpath=case) if hint and item.native_relpath == hint else item
            for item in record.inputs
        )
        return dataclasses.replace(record, native_case_relpath=case, inputs=inputs), {
            "by": "signature", "path": case, "hint": hint, "signature": expected,
        }
    where = f"the hinted case {hint!r} is gone, and " if hint else ""
    searched = {"excluded": str(excluded)} if excluded is not None else {}
    if not matches:
        candidates = []
        for case in _candidates(root, signature, excluded):
            found = reading(case)
            candidates.append({"path": relpath(case), "declares": found.declares, "differs": found.differs})
        candidates.sort(key=lambda item: (len(item["differs"]), item["path"]))
        raise _refusal(
            record, "record_case_not_found",
            f"{where}no case under {str(root)!r} matches the record's signature",
            {"hint": hint, "signature": expected, "candidates": candidates, **searched},
        )
    raise _refusal(
        record, "record_case_ambiguous",
        f"{where}{len(matches)} cases under {str(root)!r} match the record's signature; omniD does not guess",
        {
            "hint": hint, "signature": expected,
            "candidates": [{"path": relpath(case), "declares": found.declares} for case, found in matches], **searched,
        },
    )


def case_resolution_note(resolution: dict[str, Any]) -> tuple:
    """A plan note when the record's case was found away from its hint, so an agent sees the move."""
    if resolution.get("by") != "signature":
        return ()
    hint = resolution.get("hint")
    moved = f"is not at its hint {hint!r}" if hint else "names no path"
    return (diagnostic(
        "info", "record_case_found_by_signature",
        f"the record's case {moved}; its signature found it at {resolution['path']!r}",
        source="record", detail=dict(resolution),
    ),)
