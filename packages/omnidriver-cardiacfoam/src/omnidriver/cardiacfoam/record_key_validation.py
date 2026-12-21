"""cardiacFOAM's tutorial-record key catalogue and validator, on ``omnidriver-openfoam``'s shared validator (:func:`make_validator`).

Covers the files :func:`documents` places in a case; the OpenFOAM layer adds ``system/controlDict`` and
``system/fvSchemes``. A key of the cell model is catalogued once, in ionicProperties, and accepted in the files whose
entries the cell model also reads (myocardiumProperties, and the root for a single cell). ``record_key_catalog`` lists
what is accepted for one case."""

from __future__ import annotations

from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

from omnidriver.core.contracts.catalogue_paths import PLACEHOLDER, slot_key
from omnidriver.core.plugin_interface import KeyPartition, ReachableGroup
from omnidriver.core.runtime.record_surface import group_name
from omnidriver.openfoam.case_rules import match_dynamic_entry
from omnidriver.openfoam.record_key_validation import (
    CataloguedDocument, listed_entry, make_validator, partition_by_case,
)

from .common_dict_entries import (
    ELECTRO_MECHANICAL_PROPERTY_ENTRIES, PHYSICS_PROPERTY_ENTRIES, PRE_PACING_PROPERTY_ENTRIES,
)
from .dict_entries_catalog import ELECTRO_ENTRY_GROUPS
from .electro_files import (
    ACTIVE_TENSION, CONDUCTION_SYSTEM, ECG, ELECTRO_FILES, IONIC, MYOCARDIUM, ROOT, TORSO, read_electro_case,
)
from .physics_layout import region_of

PHYSICS = "physicsProperties"
PRE_PACING = "prePacingProperties"
ELECTRO_MECHANICAL = "electroMechanicalProperties"

_ENTRIES: dict[str, tuple[Any, ...]] = {
    **ELECTRO_ENTRY_GROUPS, PHYSICS: PHYSICS_PROPERTY_ENTRIES, PRE_PACING: PRE_PACING_PROPERTY_ENTRIES,
    ELECTRO_MECHANICAL: ELECTRO_MECHANICAL_PROPERTY_ENTRIES,
}


def documents(region: str | None) -> dict[str, str]:
    """Where a case keeps each catalogued file: in ``constant/<region>/``, its electro ``region``'s folder, or
    ``constant/`` for a file the regions share."""
    shared = (ACTIVE_TENSION, PHYSICS, ELECTRO_MECHANICAL)
    return {
        name: f"constant/{region}/{name}" if region and name not in shared else f"constant/{name}" for name in _ENTRIES
    }


#: Every electro file's entry, by ``driver_path`` (unique across the catalogue).
ELECTRO_ENTRIES_BY_PATH = {
    entry.driver_path: entry for entries in ELECTRO_ENTRY_GROUPS.values() for entry in entries
}
#: The files whose own entries the cell model reads beside ionicProperties'.
_CELL_MODEL_OWNERS = (MYOCARDIUM, ROOT)


def _token(name: str) -> str | None:
    """The scope token of ``name``'s paths, for a file whose flat paths would repeat another file's."""
    tokens = {path.split(".", 1)[0] for path in (entry.driver_path for entry in _ENTRIES[name])
              if path.startswith("$")}
    return next(iter(tokens), None)


def _accepted(name: str) -> tuple[Any, ...]:
    return _ENTRIES[name] + (ELECTRO_ENTRY_GROUPS[IONIC] if name in _CELL_MODEL_OWNERS else ())


def _document(name: str) -> CataloguedDocument:
    entries = _accepted(name)
    by_key = {slot_key(entry.driver_path): entry for entry in entries}
    token = _token(name)

    def match(key_path: "tuple[str, ...]"):
        dotted = ".".join(key_path)
        entry = by_key.get(dotted)
        return (entry, {}) if entry is not None else match_dynamic_entry(dotted, entries)

    def members(key_path: "tuple[str, ...]") -> bool:
        if name == PRE_PACING:
            return _pre_pacing_declares_members(key_path)
        parent = ".".join(key_path)
        return any(
            entry.dynamic_path and key.rpartition(".")[0] == parent and PLACEHOLDER.fullmatch(key.rpartition(".")[2])
            for key, entry in by_key.items()
        )

    return CataloguedDocument(
        label=name,
        entries=lambda: entries,
        match=match,
        scan=(lambda key_path: (token, *key_path)) if token else (lambda key_path: key_path),
        # A map whose members the catalogue declares as one dynamic <name>
        # segment is checked member by member and validates as "mapping";
        # the writer replaces the whole sub-dictionary with it.
        members=members,
    )


def _pre_pacing_declares_members(key_path: "tuple[str, ...]") -> bool:
    """A ``singleCellStimulus`` block, at the root or in a region, is the map of its catalogued keys."""
    return key_path[-1:] == ("singleCellStimulus",) and (len(key_path) == 1 or key_path[:1] == ("regions",) and len(key_path) == 3)


def cardiacfoam_mapping() -> Any:
    from .cardiacfoam_plugin import CardiacFoamPlugin

    return CardiacFoamPlugin.get_profile().cxx_mapping


@cache
def _validator(region: str | None) -> Any:
    return make_validator(
        {document: _document(name) for name, document in documents(region).items()},
        mapping=cardiacfoam_mapping, owner="cardiacFOAM",
    )


def record_key_validator(document: str, key_path: "tuple[str, ...]", value: Any) -> "tuple[str, bool]":
    """:func:`make_validator`'s answer, the electro region being the folder ``document`` names."""
    region = document.split("/")[1] if document.startswith("constant/") and document.count("/") == 2 else None
    return _validator(region)(document, key_path, value)


def record_key_catalog(case_root: Path) -> tuple[dict[str, Any], ...]:
    """Every key ``record_key_validator`` accepts for the case at ``case_root``: each catalogued file the case holds,
    its cell model's keys listed once, under ionicProperties."""
    case_root = Path(case_root)
    return tuple(
        listed_entry(document, slot_key(entry.driver_path), entry)
        for name, document in documents(region_of(case_root, "electro")).items() if (case_root / document).is_file()
        for entry in _ENTRIES[name]
    )


#: What a study writes to have the C++ read a topic file it holds; a file whose reading the record's own model
#: decides (myocardiumProperties, ionicProperties, a tissue's activeTensionProperties) is ruled out instead.
_SWITCHED_ON_BY: dict[str, dict[str, Any]] = {
    CONDUCTION_SYSTEM: {"conductionSystem": True},
    ECG: {"ecg": True},
    TORSO: {"torsoCoupling": ["bath", "leadField"]},
}


def _unread(partition: KeyPartition, document: str, name: str, selectors: dict[str, Any]) -> KeyPartition:
    """``partition`` with the active keys of a file the case holds and the C++ does not read moved to the group a
    study's switch reaches, or ruled out when the record's model decides it."""
    moved = tuple(item for item in partition.active if item["document"] == document)
    if not moved:
        return partition
    active = tuple(item for item in partition.active if item["document"] != document)
    enabled_by = _SWITCHED_ON_BY.get(name)
    if name == ACTIVE_TENSION and selectors.get("electroModel") == "singleCell":
        enabled_by = {"activeTension": True}
    if enabled_by is None:
        return replace(
            partition, active=active, ruled_out=(*partition.ruled_out, *moved),
            ruled_out_why=(
                *partition.ruled_out_why, f"the record's model does not read {document}, which rules its keys out",
            ),
        )
    group = ReachableGroup(name=group_name(enabled_by), enabled_by=enabled_by, keys=moved)
    return replace(partition, active=active, reachable=(*partition.reachable, group))


def partition_record_keys(partition: KeyPartition, case_root: Path) -> KeyPartition:
    """``partition`` with the keys of the files :func:`documents` places sorted by the case's own state: ruled out by
    its ``electroModel`` or ``myocardiumModel``, which a record fixes, reachable by what a study writes to switch them
    on (a topic file the root does not declare: the root's switch), or active. A file that cannot be read leaves its
    keys active; ``plan`` reports why. ``prePacingProperties`` is judged with the electro selectors, so it stays
    active when those are unread."""
    from omnidriver.openfoam.case_rules import held_leaves

    from .validation import VIRTUAL_KEY_SOURCES, infer_virtual_presence

    case_root = Path(case_root)
    placed = documents(region_of(case_root, "electro"))
    try:
        case = read_electro_case(case_root)
    except (OSError, ValueError, KeyError):
        case = None
    selectors = ("electroModel", "myocardiumModel")
    if case is not None:
        for name in ELECTRO_FILES:
            document = placed[name]
            if name not in case.read:
                if (case_root / document).is_file():
                    partition = _unread(partition, document, name, dict(case.selectors))
                continue
            partition = partition_by_case(
                partition, document=document,
                entries={entry.driver_path: entry for entry in ELECTRO_ENTRY_GROUPS[name]},
                selectors=selectors, context=case.context(name), virtual_sources=VIRTUAL_KEY_SOURCES,
            )
    held = {} if case is None else dict(case.selectors)
    for name in (PHYSICS, PRE_PACING, ELECTRO_MECHANICAL):
        leaves = held_leaves(case_root / placed[name])
        if leaves is not None:
            leaves = {**held, **leaves}
            infer_virtual_presence(leaves)
        partition = partition_by_case(
            partition, document=placed[name], entries={entry.driver_path: entry for entry in _ENTRIES[name]},
            selectors=selectors, context=leaves if case is not None or name == PHYSICS else None,
            virtual_sources=VIRTUAL_KEY_SOURCES,
        )
    return partition
