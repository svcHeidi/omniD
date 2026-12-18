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
from .plugin_interface import ConfigValueUndetermined
from .provider_stack import MemberAbsent
from .tutorial_records import ABSENT, PRESENT, CaseSignature, TutorialRecord, TutorialRecordError

if TYPE_CHECKING:
    from .plugin_interface import DriverContext

REGRESSION_ROLE = "case.regression_test"
_REGRESSION_SLOT = "regression"
_ABSENT_SHOWN = "absent"
_PRESENT_SHOWN = "present"
_UNDETERMINED_SHOWN = "undetermined"
_UNREADABLE_SHOWN = "unreadable"


def regression_script(driver_context: "DriverContext", case: Path) -> Path | None:
    """The case's regression script, where the stack's case-file rules put it, or ``None``."""
    for rule in driver_context.stack.call("get_profile").case_files:
        if rule.role == REGRESSION_ROLE and (case / rule.path).is_file():
            return case / rule.path
    return None


def _shown(value: Any) -> Any:
    return value if value is None or isinstance(value, (str, int, float, bool)) else str(value)


class _Reading:
    """What one directory declares at each slot of a signature, and which slots disagree with it.

    A key the reader finds no value for in a document the case holds is absent, a fact a signature may require; a
    missing document is no absence. A slot the reader cannot settle (it refuses the document, or the case alone
    cannot tell what the document sets there) is ``unresolved``: neither a match nor a difference.
    """

    def __init__(
        self, case: Path, signature: CaseSignature, read: Callable[..., Any], agree: Callable[..., bool],
        driver_context: "DriverContext",
    ) -> None:
        self.declares: dict[str, Any] = {}
        self.differs: list[str] = []
        self.unresolved: list[dict[str, str]] = []
        for slot, document, key_path, values in signature.slots():
            if not (case / document).is_file():
                self.declares[slot] = None
                self.differs.append(slot)
                continue
            try:
                current = read(case, document, key_path)
            except ConfigValueUndetermined as exc:
                self._unresolved(slot, document, _UNDETERMINED_SHOWN, exc)
                continue
            except (ValueError, OSError) as exc:
                self._unresolved(slot, document, _UNREADABLE_SHOWN, exc)
                continue
            if current is None:
                self.declares[slot] = _ABSENT_SHOWN
                matches = ABSENT in values
            else:
                present = [value for value in values if value is not ABSENT and value is not PRESENT]
                # Where only absence or presence matches, what the case sets there is no part of the comparison.
                self.declares[slot] = _shown(current) if present else _PRESENT_SHOWN
                matches = PRESENT in values or any(agree("enum", value, current) for value in present)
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

    def _unresolved(self, slot: str, document: str, status: str, error: Exception) -> None:
        self.declares[slot] = status
        self.unresolved.append({"slot": slot, "document": document, "status": status, "reason": str(error)})

    @property
    def matches(self) -> bool:
        return not self.differs and not self.unresolved

    @property
    def unchecked(self) -> bool:
        """Whether the directory might match, and only a slot the reader could not settle stands in the way."""
        return not self.differs and bool(self.unresolved)

    def unchecked_entry(self, path: str) -> dict[str, Any]:
        first = self.unresolved[0]
        return {
            "path": path, "document": first["document"], "status": first["status"], "reason": first["reason"],
            "slots": [item["slot"] for item in self.unresolved],
        }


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
    and a stack that cannot read a case, or a hinted case whose slots the reader cannot settle
    (``record_case_unreadable``). Each refusal lists what the cases declare. A searched directory the reader cannot
    settle is no match and no refusal: the search lists it as ``unchecked``. The search skips the supplied
    repository's ``configuration_checks``; a hint may point into it.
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

    def relpath(case: Path) -> str:
        return case.relative_to(root).as_posix()

    def search(skip: Path | None = None) -> list[tuple[Path, _Reading]]:
        return [
            (case, _Reading(case, signature, read, agree, driver_context))
            for case in _candidates(root, signature, excluded) if case != skip
        ]

    def unchecked(readings: list[tuple[Path, _Reading]]) -> list[dict[str, Any]]:
        return [found.unchecked_entry(relpath(case)) for case, found in readings if found.unchecked]

    hinted = root / hint if hint else None
    if hinted is not None and hinted.is_dir():
        found = _Reading(hinted, signature, read, agree, driver_context)
        if found.matches:
            return record, {"by": "hint", "path": hint, "signature": expected}
        if found.unchecked:
            entry = found.unchecked_entry(hint)
            raise _refusal(
                record, "record_case_unreadable",
                f"{entry['document']} in the hinted case {hint!r} is {entry['status']}, so whether it sets the "
                f"signature's keys is unknown",
                {**entry, "error": entry["reason"]},
            )
        raise _refusal(
            record, "record_case_differs",
            f"the case at {hint!r} declares other physics than the record's signature ({', '.join(found.differs)})",
            {
                "path": hint, "signature": expected, "declares": found.declares, "differs": found.differs,
                "matching_elsewhere": [relpath(case) for case, other in search(skip=hinted) if other.matches],
            },
        )
    readings = search()
    matches = [(case, found) for case, found in readings if found.matches]
    skipped = unchecked(readings)
    if len(matches) == 1:
        case = relpath(matches[0][0])
        # An input that is the record's own case folder (a variant file overlaid onto the name the solver reads)
        # moves with it.
        inputs = tuple(
            dataclasses.replace(item, native_relpath=case) if hint and item.native_relpath == hint else item
            for item in record.inputs
        )
        return dataclasses.replace(record, native_case_relpath=case, inputs=inputs), {
            "by": "signature", "path": case, "hint": hint, "signature": expected, "unchecked": skipped,
        }
    where = f"the hinted case {hint!r} is gone, and " if hint else ""
    searched = {"unchecked": skipped, **({"excluded": str(excluded)} if excluded is not None else {})}
    if not matches:
        candidates = [
            {"path": relpath(case), "declares": found.declares, "differs": found.differs}
            for case, found in readings if not found.unchecked
        ]
        candidates.sort(key=lambda item: (len(item["differs"]), item["path"]))
        raise _refusal(
            record, "record_case_not_found",
            f"{where}no case under {str(root)!r} matches the record's signature"
            + (f"; {len(skipped)} could not be checked" if skipped else ""),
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
    """Plan notes when the record's case was found away from its hint, so an agent sees the move, and a warning
    naming each searched directory that could not be checked."""
    if resolution.get("by") != "signature":
        return ()
    hint = resolution.get("hint")
    moved = f"is not at its hint {hint!r}" if hint else "names no path"
    notes = (diagnostic(
        "info", "record_case_found_by_signature",
        f"the record's case {moved}; its signature found it at {resolution['path']!r}",
        source="record", detail=dict(resolution),
    ),)
    skipped = resolution.get("unchecked") or ()
    if skipped:
        notes += (diagnostic(
            "warning", "record_case_search_unchecked",
            f"the signature search could not check {len(skipped)} case(s), any of which might also match: "
            + ", ".join(f"{item['path']} ({item['document']}: {item['reason']})" for item in skipped),
            source="record", detail={"unchecked": list(skipped)},
        ),)
    return notes
