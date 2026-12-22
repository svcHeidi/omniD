"""The tutorial-record key validator shared by every OpenFOAM-based plugin.

A plugin supplies how a key path finds its catalogue entry (:class:`CataloguedDocument`).
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable

from omnidriver.core.contracts.dictionary import bound_reasons, bound_violations, numeric_bounds, validate_value_shape
from omnidriver.core.plugin_interface import KeyPartition, ReachableGroup
from omnidriver.core.tutorial_records import TutorialRecordError
from omnidriver.core.runtime.record_surface import ANY_KEY, group_name

from .dict_keys_scanner import cxx_value_kind, document_scans, supplied_scan

from .mutators import check_dictionary_word_is_safe


def infer_unvalidated_value_kind(value: Any) -> str:
    """Best-effort, purely descriptive shape tag for an OpenFOAM-owned key no
    plugin catalogs; never checked against anything.

    `bool` is checked before `int` because `bool` is an `int` subclass.
    """
    if isinstance(value, Mapping):
        return "mapping"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "scalar"
    if isinstance(value, (list, tuple)):
        if all(isinstance(item, int) and not isinstance(item, bool) for item in value):
            return "integer_list"
        return "scalar_list"
    if isinstance(value, str) and value.split() != [value]:
        return "string"
    return "word"


def _listed_relation(relation: Mapping[str, Any]) -> dict[str, Any]:
    return {name: list(value) if isinstance(value, tuple) else value for name, value in relation.items()}


def listed_entry(document: str, key: str, entry: Any) -> dict[str, Any]:
    """One key-catalogue listing (`record_surface`'s grammar) for a
    catalogued `DictEntry`: what `describe` and `omnidriver catalog` show
    for it, including the relations ``case_rules`` judges a case by, so an
    agent reads a rule before a plan refuses it. A `typical_value` is what a
    built case writes; a `default` is stated only for a selector whose absence
    the rules read as that value. A field the entry leaves empty is not
    listed."""
    listing = {
        "document": document, "key": key, "driver_path": entry.driver_path,
        "value_kind": entry.value_kind, "unit": entry.unit,
        "description": entry.description, "menu": list(entry.enum_values),
        "typical_value": entry.typical_value,
        "applicable_when": _listed_relation(entry.applicable_when),
        "source_refs": list(entry.source_refs),
    }
    extras = {
        "required": entry.required,
        "required_when": _listed_relation(entry.required_when),
        "forbidden_when": _listed_relation(entry.forbidden_when),
        "mutually_exclusive_with": list(entry.mutually_exclusive_with),
        "co_required_with": list(entry.co_required_with),
        "required_one_of": list(entry.required_one_of),
        "default": entry.default,
        "allowed_bindings": {name: None if domain is None else list(domain) for name, domain in entry.allowed_bindings.items()},
        "menu_attributes": {value: dict(attributes) for value, attributes in entry.menu_attributes.items()},
        # The selectors only: a menu per selector value can outweigh the rest of the catalogue, and the
        # entry's constraints say where its menus are listed.
        "menu_when": sorted(entry.menu_when),
        "constraints": list(entry.constraints),
        "examples": list(entry.examples),
        "notes": entry.notes,
    }
    from .scheme_tables import OpenFoamTableEntry, listed_menu

    if isinstance(entry, OpenFoamTableEntry):
        listing["menu"], listing["menu_source"] = listed_menu(entry, os.environ)
    bounds = {"minimum": entry.minimum, "exclusive_minimum": entry.exclusive_minimum}
    return {
        **listing, **{name: value for name, value in extras.items() if value},
        **{name: value for name, value in bounds.items() if value is not None},
    }


def scanned_key(
    document: str, catalog_path: "tuple[str, ...]", value: Any, *, mapping: Any, entries: Iterable[Any],
) -> "tuple[str, bool]":
    """``(value_kind, True)`` for a key the catalogue lacks that the
    plugin's supplied C++ reads at exactly ``catalog_path``: a read whose
    root ``dict_keys_scanner.locate`` places in ``document`` (catalogued by
    ``entries``) so that place, its scope and its key spell that path.
    ``catalog_path`` is in the catalogue's spelling (a ``$TOKEN`` first
    segment for a scoped block). Raises ``KeyError`` saying why when no read
    matches, and ``ValueError`` when the value does not fit the scanned
    type."""
    from .dict_keys_scanner import _segment_matches, locate, value_kind_of

    scan = supplied_scan(mapping)
    if scan is None:
        variable = mapping.source_root_variable if mapping is not None else "the source root"
        raise KeyError(f"the C++ source is not supplied ({variable}), so no uncatalogued key can be checked")
    name = document.rsplit("/", 1)[-1]
    reads = [
        read for read in scan.reads
        if read.value_read and read.key == catalog_path[-1]
        and (not read.root.startswith("document:") or read.root == f"document:{name}")
    ]
    if not reads:
        raise KeyError(f"the supplied C++ reads no key named {catalog_path[-1]!r}")
    placed = locate(scan, entries, document=name)
    spelled = [
        (read, place + read.scope + (read.key,)) for read in reads for place in placed.get(read.root, ())
    ]
    matching = [
        read for read, path in spelled
        if len(path) == len(catalog_path) and all(_segment_matches(key, listed) for listed, key in zip(path, catalog_path))
    ]
    if not matching:
        if spelled:
            raise KeyError(
                f"the supplied C++ reads {catalog_path[-1]!r} at "
                f"{', '.join(sorted({'.'.join(path) for _read, path in spelled}))}, not at {'.'.join(catalog_path)}"
            )
        raise KeyError(
            f"the supplied C++ reads {catalog_path[-1]!r} only through dictionaries the scan cannot place ("
            + ", ".join(sorted({f"{read.file}:{read.line}" for read in reads})) + ")"
        )
    kinds = {value_kind_of(read.type) for read in matching} - {None}
    if len(kinds) != 1:
        return infer_unvalidated_value_kind(value), True
    (kind,) = kinds
    reasons = validate_value_shape(kind, value)
    if reasons:
        raise ValueError(
            f"this uncatalogued key is read by the C++ as "
            f"{matching[0].type} ({matching[0].file}:{matching[0].line}): {'; '.join(reasons)}"
        )
    return kind, True


#: An OpenFOAM value that is computed when the dictionary is read: ``$name``, ``#eval``, ``#calc``.
_DIRECTIVE = re.compile(r"^\s*\$|#(?:eval|calc)\b")


def _numeric_spelling(kind: str, value: Any) -> "tuple[Any, bool]":
    """``(value, computed)`` for a number a study spells as text: a numeric string is read as the number,
    and a directive is ``computed``, so nothing can be checked of it."""
    if kind not in ("scalar", "integer") or not isinstance(value, str):
        return value, False
    if _DIRECTIVE.search(value):
        return value, True
    try:
        return (int(value) if kind == "integer" else float(value)), False
    except ValueError:
        return value, False


def case_variable_prefix(mapping: Any) -> str | None:
    """The prefix of the keys the plugin's solver skips at any depth, its reviewed ``case_variables`` fact: a case
    variable read only through a ``$`` macro, written as asked and never judged. ``None`` when it states none."""
    if mapping is None or not Path(mapping.allowlist_path).is_file():
        return None
    import json

    reviewed = json.loads(Path(mapping.allowlist_path).read_text())
    return reviewed.get("case_variables", {}).get("prefix")


def check_binding(entry: Any, placeholder: str, bound_value: str) -> None:
    """Refuse a dynamic-path binding the entry's own ``allowed_bindings``
    does not sanction: an undeclared placeholder, an open domain whose value
    is not a safe word (it becomes a dictionary key), or a value outside a
    closed domain."""
    if placeholder not in entry.allowed_bindings:
        raise ValueError(
            f"{entry.driver_path!r} declares no binding domain for {placeholder!r}; "
            f"refusing to accept {bound_value!r} rather than treating an undeclared "
            "placeholder as unconstrained"
        )
    domain = entry.allowed_bindings[placeholder]
    if domain is None:
        reasons = validate_value_shape("word", bound_value)
        if reasons:
            raise ValueError(
                f"{placeholder!r} bound to {bound_value!r} in {entry.driver_path!r}, "
                f"which is not a valid word: {'; '.join(reasons)}"
            )
        check_dictionary_word_is_safe(bound_value)
    elif bound_value not in domain:
        raise ValueError(
            f"{placeholder!r} bound to {bound_value!r} in {entry.driver_path!r}, "
            f"which is not one of {list(domain)}"
        )


@dataclass(frozen=True)
class CataloguedDocument:
    """How one catalogued document resolves a key path.

    ``match`` returns the ``(entry, binding)`` a key path addresses, or
    ``None``. ``scan`` returns the catalogue spelling the C++ scan is asked
    about (a ``$TOKEN`` first segment for a scoped block). ``members`` says
    whether the catalogue declares a path's members as one dynamic segment,
    which a whole mapping value then fills.
    """

    label: str
    entries: Callable[[], Iterable[Any]]
    match: Callable[[tuple[str, ...]], "tuple[Any, dict[str, str]] | None"]
    scan: Callable[[tuple[str, ...]], tuple[str, ...]]
    members: Callable[[tuple[str, ...]], bool] = lambda key_path: False
    #: A key neither the catalogue nor the C++ places is written as asked, unvalidated,
    #: as in a document OpenFOAM reads optionally (``controlDict``) whose catalogue is partial.
    open: bool = False


def make_validator(
    documents: Mapping[str, CataloguedDocument], *, mapping: Callable[[], Any], owner: str,
) -> Callable[[str, "tuple[str, ...]", Any], "tuple[str, bool]"]:
    """The ``get_record_key_validator`` answer for a plugin whose
    catalogued ``documents`` are given, beside the layer's own ``controlDict``
    and ``fvSchemes``. ``mapping`` returns the plugin's ``cxx_mapping``;
    ``owner`` names the plugin in refusals."""
    from .layer_documents import layer_validator_documents

    documents = {**layer_validator_documents(), **documents}

    # A key of a catalogued document is checked against its entry's ``value_kind``;
    # a key the catalogue lacks passes only when the plugin's C++ reads it there
    # (``scanned_key``). Any other ``system/`` or ``constant/<region>/`` document is written as asked,
    # ``validated=False``, tagged by an inferred shape; anything else is refused.
    views: dict[str, Any] = {}

    def validate(document: str, key_path: "tuple[str, ...]", value: Any) -> "tuple[str, bool]":
        dotted = ".".join(key_path)
        catalogued = documents.get(document)
        if catalogued is not None:
            prefix = case_variable_prefix(mapping())
            if prefix is not None and any(segment.startswith(prefix) for segment in key_path):
                return infer_unvalidated_value_kind(value), False
            match = catalogued.match(key_path)
            if match is None and isinstance(value, Mapping) and catalogued.members(key_path):
                for member, member_value in value.items():
                    validate(document, key_path + (str(member),), member_value)
                return "mapping", True
            if match is None:
                try:
                    return scanned_key(
                        document, catalogued.scan(key_path), value,
                        mapping=mapping(), entries=catalogued.entries(),
                    )
                except KeyError as exc:
                    if catalogued.open:
                        return infer_unvalidated_value_kind(value), False
                    elsewhere = sorted(
                        name for name, other in documents.items()
                        if other is not catalogued and not other.open and other.match(key_path) is not None
                    )
                    raise TutorialRecordError(
                        f"{document}:{dotted} is not declared by the {catalogued.label} key catalog"
                        + (f"; the catalogue places {dotted} in {' or '.join(elsewhere)}" if elsewhere else "")
                        + f", and {exc.args[0]} (omnidriver catalog --uncatalogued lists what it reads)",
                        code="unknown_key",
                    ) from None
            entry, binding = match
            for placeholder, bound_value in binding.items():
                check_binding(entry, placeholder, bound_value)
            scan = supplied_scan(mapping())
            if scan is not None and scan.digest not in views:
                views[scan.digest] = document_scans(scan, {
                    name.rsplit("/", 1)[-1]: listed.entries() for name, listed in documents.items()
                })
            kind = (
                scan is not None and cxx_value_kind(views[scan.digest][document.rsplit("/", 1)[-1]].scan, entry)
            ) or entry.value_kind
            value, computed = _numeric_spelling(kind, value)
            if computed:
                return kind, True
            reasons = validate_value_shape(kind, value)
            if not reasons and (broken := bound_violations(numeric_bounds(entry), value)):
                raise TutorialRecordError(
                    f"{document}:{dotted} = {value!r} is outside the catalogue's bounds: " + "; ".join(bound_reasons(broken)),
                    code="catalog_rule", rule=broken,
                )
            if reasons:
                raise TutorialRecordError(
                    f"{document}:{dotted} does not fit "
                    + (
                        f"value_kind {kind!r}, which the supplied C++ reads it as (the catalogue says {entry.value_kind!r})"
                        if kind != entry.value_kind else f"catalogued value_kind {entry.value_kind!r}"
                    )
                    + f": {'; '.join(reasons)}",
                    code="catalog_rule", rule={"value_kind": kind},
                )
            return kind, True
        if document.startswith("system/") or document.startswith("constant/") and document.count("/") == 2:
            return infer_unvalidated_value_kind(value), False
        raise TutorialRecordError(
            f"{document}:{dotted} is neither a {owner}-catalogued document ({', '.join(sorted(documents))}) "
            "nor an OpenFOAM-owned 'system/' or 'constant/<region>/' document; refusing rather than silently treating an "
            "unrecognised document as an unvalidated OpenFOAM key", code="unknown_document",
        )

    return validate


def open_system_documents(case_root: Path, *, exclude: Iterable[str] = ()) -> "tuple[dict[str, Any], ...]":
    """Every ``system/`` file of the case, listed once as an open document
    (any key, ``validated: False``) in ``record_surface``'s grammar, except
    the catalogued ones in ``exclude``."""
    case_root = Path(case_root)
    skipped = set(exclude)
    return tuple(
        {"document": path.relative_to(case_root).as_posix(), "key": ANY_KEY, "validated": False}
        for path in sorted((case_root / "system").rglob("*"))
        if path.is_file() and path.relative_to(case_root).as_posix() not in skipped
    )


def _values(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _both(held: Any, value: Any) -> Any:
    """What meets both conditions on one key (value lists, ``{"not": v}``, or a block path), or ``None`` when nothing
    does."""
    if held == value:
        return held
    held_not, value_not = (isinstance(item, Mapping) for item in (held, value))
    if held_not and value_not:
        excluded = _values(held["not"])
        return {"not": [*excluded, *(item for item in _values(value["not"]) if item not in excluded)]}
    if isinstance(held, str) or isinstance(value, str):
        return None
    if held_not:
        held, value = value, held
    if value_not:
        return [item for item in held if item not in _values(value["not"])] or None
    return [item for item in held if item in value] or None


def _inside(name: str, value: Any, block: str) -> bool:
    path = value if name == "block" else name
    return path == block or path.startswith(block + ".")


def partition_by_case(
    partition: KeyPartition, *,
    document: str, entries: Mapping[str, Any], selectors: tuple[str, ...] = (),
    context: Mapping[str, Any] | None = None, virtual_sources: Mapping[str, Mapping[str, Any]] | None = None,
) -> KeyPartition:
    """``partition`` with each active key of ``document`` sorted by the case's ``context`` (its leaves, as
    ``case_rules.judge_entry`` reads them; ``None`` when the case holds no readable ``document``, which leaves its keys
    active). One group is returned per key; ``record_key_partition`` merges groups of one name.

    ``entries`` gives the document's ``DictEntry`` by ``driver_path``; ``selectors`` names the keys a record fixes (a
    solver's model selector). A key is ruled out when a predicate on a selector does not hold. Otherwise it is
    reachable when the case lacks a block of its path (the outermost one) or a predicate does not hold, grouped by
    the block and every unmet predicate outside it, each virtual key shown as ``virtual_sources[key]``, what a study
    writes to set it; a virtual key the context sets from a block marks that block held, empty or not. Two
    conditions on one key are met together, and a key no value meets both of is ruled out. A key is active, with the
    case's value, otherwise."""
    from .case_rules import judge_entry

    if context is None:
        return partition
    virtual_sources = virtual_sources or {}
    empty_blocks = frozenset(
        source["block"] for virtual, source in virtual_sources.items()
        if set(source) == {"block"} and context.get(virtual) is True
    )
    catalogue = tuple(entries.values())
    active: list[Mapping[str, Any]] = []
    reachable: list[ReachableGroup] = []
    ruled_out: list[Mapping[str, Any]] = []
    conflicts: list[str] = []
    for item in partition.active:
        entry = entries.get(item.get("driver_path")) if item["document"] == document else None
        if entry is None:
            active.append(item)
            continue
        judged = judge_entry(entry, context, entries=catalogue, empty_blocks=empty_blocks)
        if any(key in selectors for key in judged.unmet):
            ruled_out.append(item)
            continue
        block = judged.absent_block
        enabled_by: dict[str, Any] = {} if block is None else {"block": block}
        conflict = None
        for key, expected in judged.unmet.items():
            for name, value in virtual_sources.get(key, {key: expected}).items():
                if block is not None and _inside(name, value, block):
                    continue
                if name not in enabled_by:
                    enabled_by[name] = value
                elif (both := _both(enabled_by[name], value)) is not None:
                    enabled_by[name] = both
                elif conflict is None:
                    conflict = (
                        f"{document}:{item['key']} is switched on only when {name!r} is both "
                        f"{enabled_by[name]!r} and {value!r}, which no study can write"
                    )
        if conflict is not None:
            ruled_out.append(item)
            conflicts.append(conflict)
        elif enabled_by:
            enabled_by = dict(sorted(enabled_by.items()))
            reachable.append(ReachableGroup(name=group_name(enabled_by), enabled_by=enabled_by, keys=(item,)))
        else:
            active.append(item if judged.value is None else {**item, "value": judged.value})
    fixed = len(ruled_out) > len(conflicts)
    return replace(
        partition,
        active=tuple(active),
        reachable=(*partition.reachable, *reachable),
        ruled_out=(*partition.ruled_out, *ruled_out),
        ruled_out_why=(
            *partition.ruled_out_why,
            *((f"the record fixes {', '.join(selectors)}, which rules these keys of {document} out",) if fixed else ()),
            *conflicts,
        ),
    )
