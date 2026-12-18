"""What describe tells an agent about a tutorial record, the same for every solver (C10)."""
from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..contracts.catalogue_paths import PLACEHOLDER
from ..plugin_interface import KeyPartition, ReachableGroup
from ..tutorial_records import PLAIN_FILE_FORMAT

DOCUMENTATION_ROLE = "case.documentation"

#: The key of a document-level entry: every key of its document.
ANY_KEY = "<any>"

_INDEX = re.escape("[Int]")


def _segment_pattern(segment: str) -> str:
    if PLACEHOLDER.fullmatch(segment):
        return r"[^.]+"
    return re.escape(segment).replace(_INDEX, r"\[\d+\]")


def key_pattern(key: str) -> re.Pattern[str]:
    """``key``, a catalogue key using ``[Int]`` (any index) and ``<name>``
    (any single dot-free segment) placeholders, as a pattern that matches
    exactly the concrete keys it lists."""
    return re.compile(r"\.".join(_segment_pattern(segment) for segment in key.split(".")))


def lists_key(entry: Mapping[str, Any], document: str, key: str) -> bool:
    """Whether catalogue ``entry`` lists ``document:key``."""
    if entry.get("document") != document:
        return False
    if entry.get("key") == ANY_KEY:
        return entry.get("validated") is False
    return key_pattern(str(entry.get("key", ""))).fullmatch(key) is not None


#: The fields of a key ``describe`` lists; ``catalog`` lists every field.
LIGHT_KEY_FIELDS = ("document", "key", "value_kind", "unit", "menu", "default", "required", "validated", "value")


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, (str, list, tuple, dict)) and not value)


def light_key(entry: Mapping[str, Any]) -> dict[str, Any]:
    """``entry``'s :data:`LIGHT_KEY_FIELDS`, less the empty ones and
    ``validated: True``; an open document keeps ``validated: False``."""
    return {
        field: entry[field] for field in LIGHT_KEY_FIELDS
        if field in entry and not _empty(entry[field]) and not (field == "validated" and entry[field] is True)
    }


def _spelled(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "|".join(sorted(_spelled(item) for item in value))
    return value if isinstance(value, str) else json.dumps(value)


def group_name(enabled_by: Mapping[str, Any]) -> str:
    """The name of the :class:`ReachableGroup` that ``enabled_by`` switches on:
    the predicates sorted by key, joined with ``;`` (``k=v``, ``k=v1|v2`` for a
    list, ``k!=v`` for ``{"not": v}``), after ``when:``, or after
    ``block:<path>;`` when a ``"block"`` is named (``block:<path>`` alone for
    ``{"block": <path>}``)."""
    predicates = [
        f"{key}!={_spelled(value['not'])}" if isinstance(value, Mapping) and set(value) == {"not"}
        else f"{key}={_spelled(value)}"
        for key, value in sorted(enabled_by.items()) if key != "block"
    ]
    if "block" in enabled_by:
        return ";".join((f"block:{enabled_by['block']}", *predicates))
    return "when:" + ";".join(predicates)


def _merged_groups(groups: tuple[ReachableGroup, ...]) -> tuple[ReachableGroup, ...]:
    by_name: dict[str, ReachableGroup] = {}
    for group in groups:
        held = by_name.get(group.name)
        if held is not None and dict(held.enabled_by) != dict(group.enabled_by):
            raise ValueError(
                f"two reachable groups are named {group.name!r} but are switched on by "
                f"{dict(held.enabled_by)!r} and {dict(group.enabled_by)!r}"
            )
        by_name[group.name] = group if held is None else ReachableGroup(
            name=held.name, enabled_by=held.enabled_by, keys=(*held.keys, *group.keys),
        )
    return tuple(
        ReachableGroup(
            name=group.name, enabled_by=group.enabled_by,
            keys=tuple(sorted(group.keys, key=lambda entry: (entry["document"], entry["key"]))),
        )
        for group in sorted(by_name.values(), key=lambda group: group.name)
    )


def record_key_partition(native_case_root: Path, *, driver_context) -> KeyPartition:
    """The stack's key catalogue for the case at ``native_case_root`` in
    tiers: every key active unless a provider's ``partition_record_keys``
    moves it. Groups of one name are merged and sorted by name, and their
    keys by ``(document, key)``, so the same case gives the same tiers; two
    groups of one name that differ in ``enabled_by`` raise ``ValueError``."""
    stack = driver_context.stack
    root = Path(native_case_root)
    listed = tuple(stack.call("get_record_key_catalog", root, driver_context=driver_context))
    partition = stack.call("partition_record_keys", KeyPartition(active=listed), root)
    return KeyPartition(
        active=partition.active, reachable=_merged_groups(partition.reachable),
        ruled_out=partition.ruled_out, ruled_out_why=partition.ruled_out_why,
    )


def _listed_points(points: Mapping[str, Any] | None) -> dict[str, list[float]] | None:
    return None if points is None else {label: list(point) for label, point in points.items()}


def conformance_quantity(record, benchmarks: Path | None = None) -> dict[str, Any] | None:
    """The quantity ``omnidriver check`` compares for the record, or ``None``: the study its runs take, and its
    points (``at``, in ``at_unit``, which is also ``max_sampling_offset``'s unit). Points the reference supplies
    are read from it under ``benchmarks`` when that is given, and are ``null`` otherwise."""
    conformance = record.conformance
    quantity = conformance.quantity if conformance is not None else None
    if quantity is None:
        return None
    points_from = "reference" if quantity.at is None else "declared"
    if benchmarks is not None:
        quantity = quantity.resolved(benchmarks)
    return {
        "compared_by": "omnidriver check (C13: serial against parallel; C14: across its sweep)",
        "artifact_format": quantity.artifact_format, "study": {**conformance.base_study, **quantity.study},
        "points_from": points_from, "max_sampling_offset": quantity.max_sampling_offset,
        "reference": str(quantity.reference), "at": _listed_points(quantity.at),
        "pairs": None if quantity.pairs is None else dict(quantity.pairs),
        "at_unit": quantity.at_unit, "max_sampling_offset_unit": quantity.at_unit,
    }


def record_readers(record, stack) -> list[dict[str, Any]]:
    """For each format the record's steps declare on what they produce, the steps producing it and the reader
    the stack reads it with; ``reader`` is ``None`` for a format no reader takes."""
    steps: dict[str, list[str]] = {}
    for step in record.workflow_steps:
        for path in step.produces:
            artifact_format = step.produced_format(path)
            if artifact_format != PLAIN_FILE_FORMAT and step.step_id not in steps.setdefault(artifact_format, []):
                steps[artifact_format].append(step.step_id)
    listed = []
    for artifact_format, producers in steps.items():
        reader = stack.call("get_artifact_value_reader", artifact_format)
        listed.append({
            "format": artifact_format, "steps": producers,
            "reader": None if reader is None else {
                "value_unit": reader.value_unit, "sampling_rule": reader.sampling_rule,
                "coordinate_unit": reader.coordinate_unit, "takes_points": reader.takes_points,
                "sentinels": sorted(reader.sentinels),
            },
        })
    return listed


def _catalog_call(record, native_case_root: Path, stack) -> list[str]:
    # A record the stack does not register under its name (a case folder's ad hoc record) is reached by its folder.
    registered = {name.casefold(): listed for name, listed in stack.call("get_tutorial_records").items()}
    listed = registered.get(record.name.casefold())
    # A registered record arrives here with its case resolved, so its path may differ from the one it lists.
    if listed is not None and dataclasses.replace(record, native_case_relpath=listed.native_case_relpath) == listed:
        return ["catalog", "--entry", record.name]
    return ["catalog", "--case", str(native_case_root)]


def record_surface(
    record, *, native_case_root: Path, driver_context,
    supplied: Mapping[str, Any] | None = None, benchmarks: Path | None = None, studies: Sequence[str] = (),
) -> dict[str, Any]:
    axes = [axis.to_json() for axis in sorted(record.axes, key=lambda axis: axis.name)]
    stack = driver_context.stack
    documentation = []
    for rule in stack.call("get_profile").case_files:
        path = Path(native_case_root) / rule.path
        if rule.role == DOCUMENTATION_ROLE and path.is_file():
            documentation.append(str(path))
    supplied = supplied or {}
    inputs = [
        {
            "name": input_.name,
            "files": [list(pair) for pair in input_.files],
            "native_location": input_.native_relpath,
            "supplied": input_.name in supplied,
        }
        for input_ in sorted(record.inputs, key=lambda input_: input_.name)
    ]
    partition = record_key_partition(native_case_root, driver_context=driver_context)
    catalog = _catalog_call(record, native_case_root, stack)
    return {
        "axes": axes,
        "derivations": [derivation.to_json() for derivation in record.derivations],
        "keys": [light_key(entry) for entry in partition.active],
        "reachable": [
            {
                "group": group.name, "enabled_by": dict(group.enabled_by), "count": len(group.keys),
                "catalog": [*catalog, "--group", group.name],
            }
            for group in partition.reachable
        ],
        **({"ruled_out": {
            "count": len(partition.ruled_out), "why": "; ".join(partition.ruled_out_why),
            "catalog": catalog,
        }} if partition.ruled_out else {}),
        "conformance_quantity": conformance_quantity(record, benchmarks),
        "readers": record_readers(record, stack),
        "guidance": [dict(item) for item in stack.call("get_agent_guidance")],
        "case_documentation": documentation,
        "studies": list(studies),
        "inputs": inputs,
    }
