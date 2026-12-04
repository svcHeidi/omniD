"""``omnidriver catalog``: the entries of one dictionary for one solver.

One query over the stack's key catalogue (``get_record_key_catalog``), with ``cxx_values`` from the stack's scanner when the C++ source root is supplied; ``scan_query`` lists what the C++ reads and the catalogue lacks (``uncatalogued``) or no longer reads (``unread``), and the same for the utility manifests' command lines. Core names no solver or document."""
from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping

from .case_signature import resolve_record_case
from .repository import source_prefix
from .runtime.record_surface import ANY_KEY, key_pattern, lists_key, record_key_partition
from .tutorial_records import TutorialRecordError, lookup_record

if TYPE_CHECKING:
    from .plugin_interface import DriverContext
    from .tutorial_records import TutorialRecord


def _matches(entry: Mapping[str, Any], document: str | None, key: str | None) -> bool:
    if document is not None and entry.get("document") != document:
        return False
    if key is None:
        return True
    if document is not None:
        return lists_key(entry, document, key)
    listed = str(entry.get("key", ""))
    return listed != ANY_KEY and (listed == key or key_pattern(listed).fullmatch(key) is not None)


def cxx_evidence(
    driver_context: "DriverContext", environ: Mapping[str, str], *,
    cache_root: Path | None = None, force: bool = False,
) -> dict[str, Any] | None:
    """What the stack's scanner reports for its supplied C++ source, or
    ``None`` for a stack that declares no C++ mapping (openCARP: its catalogue
    is generated from the binary itself)."""
    mapping = driver_context.stack.call("get_profile").cxx_mapping
    if mapping is None:
        return None
    root = mapping.source_root(environ)
    evidence: dict[str, Any] = {
        "variable": mapping.source_root_variable,
        "relative": mapping.source_root_relative,
        "root": str(root) if root is not None else None,
    }
    scanner = driver_context.stack.call("get_dict_key_scanner")
    if root is None or not root.is_dir() or scanner is None:
        evidence["scanned"] = False
        evidence["reason"] = (
            "source root not supplied" if root is None
            else "not a directory" if not root.is_dir() else "the stack has no key scanner"
        )
        return evidence
    report = scanner(
        root, allowlist_path=mapping.allowlist_path,
        catalogue=driver_context.stack.call("get_dictionary_catalog"),
        cache_root=cache_root, force=force,
        source_prefix=source_prefix(driver_context.repository, root),
    ).to_json()
    evidence["scanned"] = True
    evidence.update(report)
    return evidence


_UNCATALOGUED_HOW = (
    "Each uncatalogued key carries `entry`: the DictEntry arguments the scan establishes "
    "(driver_path when its block is placed, value_kind, required, typical_value, source_refs). "
    "Write the description, unit and applicable_when/required_when from the C++ at `source`, "
    "then add the entry to the plugin's catalogue; `selected_as` names the selection-table "
    "class that reads it, and `required` is true when the read has no default and is not "
    "tested first. A `menu_value` or `selection_table` item names a model to add to an enum's "
    "enum_values, and a `compared_value` item a literal the C++ compares the enum's value against."
)
_UNREAD_HOW = (
    "Each key is catalogued, and the supplied C++ no longer reads it, so setting it has no "
    "effect. Delete the entry, or correct its driver_path if the C++ moved the key; its "
    "description and source_refs say what it was for."
)
_UTILITY_HOW = {
    "uncatalogued": (
        "Each utility_manifests finding compares a utility's manifest with the command line its C++ declares: "
        "an `uncatalogued` option the manifest lacks, or a `disagreement` on a default or on the positional "
        "arguments. Correct the manifest from the C++ at `source`."
    ),
    "unread": (
        "Each utility_manifests finding is a flag the manifest lists and the utility's C++ declares no option "
        "for. Delete it from the manifest."
    ),
}


def _utility_manifest_findings(driver_context: "DriverContext", *, kinds: tuple[str, ...]) -> dict[str, Any]:
    """The manifests compared with the supplied repository's C++, or why they were not."""
    scanner = driver_context.stack.call("get_utility_manifest_scanner")
    manifests = driver_context.stack.call("get_utility_manifests")
    repository = driver_context.repository
    reason = (
        "the stack has no utility manifests" if not manifests
        else "the stack has no utility manifest scanner" if scanner is None
        else "no repository was supplied (--repo)" if repository is None
        else None
    )
    if reason is not None:
        return {"compared": False, "reason": reason}
    report = scanner(repository.root, manifests)
    return {
        "compared": True,
        "findings": [item for item in report["findings"] if item["kind"] in kinds],
        "not_built": list(report["not_built"]),
    }


def scan_query(driver_context: "DriverContext", *, cache_root: Path | None, unread: bool = False) -> dict[str, Any]:
    """``omnidriver catalog --uncatalogued`` (every read the C++ makes that the
    catalogue lacks, with its scanned type, default, scope, source location and
    the entry arguments the scan can fill) or, with ``unread``, ``catalog
    --unread`` (every catalogued key the C++ no longer reads); each with the
    utility manifests' findings of the same kind under ``utility_manifests``. Refused
    (``TutorialRecordError``) when the stack has no C++ or none was supplied:
    an empty list would read as "everything is catalogued"."""
    cxx = cxx_evidence(driver_context, os.environ, cache_root=cache_root)
    if cxx is None:
        raise TutorialRecordError("the stack declares no C++ source, so there is nothing to scan")
    if not cxx["scanned"]:
        raise TutorialRecordError(
            f"nothing was scanned ({cxx['reason']}): pass --repo, or set {cxx['variable']} to the tutorials "
            "folder beside the C++ source"
        )
    listed = ("unread",) if unread else ("uncatalogued", "unresolved")
    return {
        "plugin": [provider["id"] for provider in driver_context.identity.to_json()["providers"]],
        "cxx_source": {
            key: value for key, value in cxx.items()
            if key not in ("uncatalogued", "unresolved", "unread", "disagreements", "selector_values")
        },
        "how": _UNREAD_HOW if unread else _UNCATALOGUED_HOW,
        **{name: cxx[name] for name in listed},
        **({} if unread else {"disagreements": cxx["disagreements"]}),
        "utility_manifests": {
            "how": _UTILITY_HOW["unread" if unread else "uncatalogued"],
            **_utility_manifest_findings(
                driver_context, kinds=("unread",) if unread else ("uncatalogued", "disagreement"),
            ),
        },
    }


def catalog_query(
    entry: "str | TutorialRecord",
    *,
    cases_root: Path,
    document: str | None = None,
    key: str | None = None,
    group: str | None = None,
    driver_context: "DriverContext",
) -> dict[str, Any]:
    """``omnidriver catalog --entry``: the record's catalogue entries, narrowed by ``document``/``key``, or by
    ``group`` to one reachable group's keys (``describe`` names each group). An unknown ``group`` is refused
    (``TutorialRecordError``) with the record's group names."""
    record, _resolution = resolve_record_case(
        lookup_record(entry, driver_context=driver_context), Path(cases_root), driver_context=driver_context,
    )
    native_case_root = Path(cases_root) / record.native_case_relpath
    cxx = cxx_evidence(driver_context, os.environ)
    values = (cxx or {}).get("selector_values", {})
    if group is None:
        catalogue = driver_context.stack.call("get_record_key_catalog", native_case_root, driver_context=driver_context)
    else:
        groups = {g.name: g for g in record_key_partition(native_case_root, driver_context=driver_context).reachable}
        if group not in groups:
            raise TutorialRecordError(
                f"record {record.name!r} has no reachable group {group!r}; its groups are {sorted(groups)}"
            )
        catalogue = groups[group].keys
    entries = []
    for listed in catalogue:
        if not _matches(listed, document, key):
            continue
        listed = dict(listed)
        if listed.get("driver_path") in values:
            listed["cxx_values"] = values[listed["driver_path"]]
        entries.append(listed)
    if cxx is not None and cxx["scanned"]:
        cxx.pop("selector_values")
        for name in ("uncatalogued", "unresolved", "unread", "disagreements"):
            cxx[name] = len(cxx[name])
    return {
        "entry": record.name,
        "plugin": [provider["id"] for provider in driver_context.identity.to_json()["providers"]],
        "native_case_root": str(native_case_root),
        "document": document,
        "key": key,
        "group": group,
        "cxx_source": cxx,
        "entries": entries,
    }
