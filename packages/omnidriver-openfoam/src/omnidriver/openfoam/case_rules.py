"""The one evaluator of a catalogue's conditional logic and of the keys the C++ requires, over one resolved dictionary.

:func:`rule_diagnostics` names each violated relation per ``<name>`` instance, each missing C++ key, each enum value outside the menu
and each value outside the menu another key's value selects.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from omnidriver.core.contracts.catalogue_paths import PLACEHOLDER, slot_key
from omnidriver.core.contracts.dictionary import Spelling, bound_reasons, bound_violations, numeric_bounds
from omnidriver.core.planning_types import StrictDiagnostic, diagnostic

from .literals import switch_value
from .scheme_tables import SOURCE_ROOT_VARIABLE, OpenFoamTableEntry, table_menu


def flatten(node: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    """Every leaf of a parsed dictionary, keyed by its dotted path. Walks
    ``keys()``: foamlib's ``items()`` on a file also yields its header and
    every nested entry again."""
    leaves: dict[str, Any] = {}
    for name in node.keys():
        if name is None:
            continue
        value = node[name]
        if hasattr(value, "keys"):
            leaves.update(flatten(value, f"{prefix}{name}."))
        else:
            leaves[f"{prefix}{name}"] = value
    return leaves


def read_leaves(path: Path, scope: tuple[str, ...] = ()) -> dict[str, Any]:
    """The leaves of the dictionary at ``path``, or of its ``scope`` block."""
    from foamlib import FoamFile

    node: Any = FoamFile(path)
    for segment in scope:
        node = node[segment]
    return flatten(node)


def held_leaves(path: Path) -> dict[str, Any] | None:
    """:func:`read_leaves` of the dictionary at ``path``, or ``None`` when the case does not hold it or it cannot be
    read."""
    if not Path(path).is_file():
        return None
    try:
        return read_leaves(path)
    except (OSError, ValueError, KeyError):
        return None


def _magnitude(value: Any) -> Any:
    from foamlib import Dimensioned

    return value.value if isinstance(value, Dimensioned) else value


def _present(value: Any) -> bool:
    return value is not None and not (isinstance(value, str) and value == "")


def _word(value: Any) -> Any:
    if isinstance(value, str) and len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _matches(actual: Any, expected: str | bool | tuple) -> bool:
    options = expected if isinstance(expected, tuple) else (expected,)
    actual = _word(actual)
    if isinstance(actual, bool):
        return any(switch_value(option) is actual for option in options)
    return actual in tuple(_word(option) for option in options)


def _listed(predicate: Mapping[str, Any]) -> dict[str, Any]:
    return {key: list(value) if isinstance(value, tuple) else value for key, value in predicate.items()}


def _format(predicate: Mapping[str, Any]) -> str:
    return " and ".join(
        f"{key} in ({', '.join(value)})" if isinstance(value, tuple) else f"{key}={value}"
        for key, value in predicate.items()
    )


def _instances(prefix: str, reserved: set[str], context: Mapping[str, Any]) -> list[str]:
    """Names under ``prefix`` with a leaf that no catalogued template spells literally."""
    names = set()
    for key in context:
        if key.startswith(prefix):
            name, _dot, rest = key[len(prefix):].partition(".")
            if rest and name not in reserved:
                names.add(name)
    return sorted(names)


class _Instance:
    """One entry bound to one concrete instance name of its ``<name>`` block, or to none outside any block.

    A predicate on a key the context lacks sees the key's ``default`` where the catalogue states one."""

    def __init__(
        self, context: Mapping[str, Any], defaults: Mapping[str, str],
        template: str | None = None, name: str | None = None, empty_blocks: Iterable[str] = (),
    ):
        self.context = context
        self.defaults = defaults
        self.template = template
        self.name = name
        self.empty_blocks = tuple(empty_blocks)
        self.bound = None if template is None else PLACEHOLDER.sub(name, template, count=1)

    def resolve(self, path: str) -> str:
        key = slot_key(path)
        if self.template is not None and key.startswith(self.template):
            return self.bound + key[len(self.template):]
        return key

    def holds(self, path: str, expected: Any) -> bool:
        key = self.resolve(path)
        if not PLACEHOLDER.search(key):
            value = self.context[key] if key in self.context else self.defaults.get(slot_key(path))
            return value is not None and _matches(value, expected)
        pattern = re.compile(PLACEHOLDER.sub("[^.]+", re.escape(key)))
        return any(
            pattern.fullmatch(name) and _present(value) and _matches(value, expected)
            for name, value in self.context.items()
        )

    def is_set(self, path: str) -> bool:
        key = self.resolve(path)
        return _present(self.context.get(key)) or any(name.startswith(key + ".") for name in self.context)

    def holds_block(self, path: str) -> bool:
        key = self.resolve(path)
        held = PLACEHOLDER.sub("[^.]+", re.escape(key))
        return any(re.match(held + r"\.", name) for name in self.context) or any(
            re.fullmatch(held, name) for name in self.empty_blocks
        )

    def forbidden_by(self, entry: Any) -> dict[str, Any]:
        return {k: v for k, v in entry.forbidden_when.items() if self.holds(k, v)}

    def applies(self, entry: Any) -> bool:
        return not self.forbidden_by(entry) and all(self.holds(k, v) for k, v in entry.applicable_when.items())

    def requires(self, entry: Any) -> bool:
        if entry.required_when:
            return any(self.holds(k, v) for k, v in entry.required_when.items())
        return entry.required


def _defaults(entries: Iterable[Any]) -> dict[str, str]:
    return {slot_key(entry.driver_path): entry.default for entry in entries if entry.default}


def _templates(entries: Iterable[Any]) -> set[str]:
    return {
        key[: match.end()]
        for entry in entries if entry.dynamic_path
        for key in (slot_key(entry.driver_path),)
        for match in (PLACEHOLDER.search(key),) if match
    }


def _bound(
    entry: Any, context: Mapping[str, Any], defaults: Mapping[str, str], templates: set[str],
    empty_blocks: Iterable[str] = (),
) -> list[_Instance]:
    """``entry`` bound to each instance of its ``<name>`` block the context holds, or unbound outside any block."""
    key = slot_key(entry.driver_path)
    match = PLACEHOLDER.search(key) if entry.dynamic_path else None
    if match is None:
        return [_Instance(context, defaults, empty_blocks=empty_blocks)]
    prefix = key[: match.start()]
    reserved = {
        segment for template in templates if template.startswith(prefix)
        for segment in (template[len(prefix):].split(".")[0],)
        if not PLACEHOLDER.fullmatch(segment)
    }
    return [
        _Instance(context, defaults, key[: match.end()], name, empty_blocks)
        for name in _instances(prefix, reserved, context)
    ]


def applicable_entries(entries: Iterable[Any], context: Mapping[str, Any]) -> list[Any]:
    """The entries whose ``applicable_when`` holds in ``context`` and whose
    ``forbidden_when`` does not."""
    entries = tuple(entries)
    instance = _Instance(context, _defaults(entries))
    return [entry for entry in entries if instance.applies(entry)]


def forbidden_in(entries: Iterable[Any], context: Mapping[str, Any]) -> list[tuple[Any, dict[str, Any]]]:
    """Each entry ``context`` sets that its own ``forbidden_when`` forbids,
    with the predicates that hold."""
    entries = tuple(entries)
    instance = _Instance(context, _defaults(entries))
    return [(entry, forbidden) for entry in entries if instance.is_set(entry.driver_path) and (forbidden := instance.forbidden_by(entry))]


@dataclass(frozen=True)
class EntryJudgement:
    """How a case stands toward one catalogue entry (:func:`judge_entry`).

    ``unmet`` maps each predicate key that does not hold, in the case's own spelling, to the values it expects, and a
    ``forbidden_when`` predicate that holds to ``{"not": value}``. ``absent_block`` is the outermost block of the
    entry's path (a ``<name>`` template included) the case does not hold, for every instance judged. ``value`` is the
    case's value as plain data, for a ``<name>`` template ``{instance: value}``, and ``None`` when unset."""

    unmet: Mapping[str, Any]
    absent_block: str | None
    value: Any


def _plain(value: Any) -> Any:
    value = _magnitude(value)
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if hasattr(value, "tolist"):
        return value.tolist()
    if isinstance(value, str):
        return _word(value)
    return value if value is None or isinstance(value, (bool, int, float)) else str(value)


def _unmet(instance: _Instance, entry: Any) -> dict[str, Any]:
    # One spelling per predicate (a list, or a scalar under "not"), so that two entries with the same condition
    # land in one reachable group whatever tuple-or-word form their catalogue gave it.
    unmet = {
        slot_key(key): list(expected) if isinstance(expected, tuple) else [expected]
        for key, expected in entry.applicable_when.items() if not instance.holds(key, expected)
    }
    for key, held in instance.forbidden_by(entry).items():
        if isinstance(held, tuple):
            held = held[0] if len(held) == 1 else list(held)
        unmet[slot_key(key)] = {"not": held}
    return dict(sorted(unmet.items()))


def _absent_block(instance: _Instance, path: str) -> str | None:
    segments = slot_key(path).split(".")
    for depth in range(1, len(segments)):
        block = ".".join(segments[:depth])
        if not instance.holds_block(block):
            return block
    return None


def _value_at(instance: _Instance, path: str, literal: frozenset[str] = frozenset()) -> Any:
    """The case's value at ``path``; for a template, by instance, less the ``literal`` paths the catalogue names."""
    key = instance.resolve(path)
    if not PLACEHOLDER.search(key):
        value = instance.context.get(key)
        return _plain(value) if _present(value) else None
    pattern = re.compile(PLACEHOLDER.sub("([^.]+)", re.escape(key)))
    found = {
        ".".join(match.groups()): _plain(value)
        for name, value in sorted(instance.context.items())
        if name not in literal and (match := pattern.fullmatch(name)) and _present(value)
    }
    return found or None


def judge_entry(
    entry: Any, context: Mapping[str, Any], *, entries: Iterable[Any] = (), empty_blocks: Iterable[str] = (),
) -> EntryJudgement:
    """How ``context`` (a dictionary's leaves, keyed by dotted path below the catalogue's scope token) stands toward
    ``entry``. A ``<name>`` template is judged per instance the context holds and is met when any instance meets it
    and holds its path; with none held it is judged against any. ``entries``, the rest of the entry's catalogue, gives
    the defaults a predicate on an absent key sees and the literal siblings that are not instances. ``empty_blocks``
    names the blocks the case holds with no leaf, which a context of leaves cannot show; each counts as held."""
    catalogue = (*entries, entry)
    defaults = _defaults(catalogue)
    instances = _bound(entry, context, defaults, _templates(catalogue), empty_blocks) or [
        _Instance(context, defaults, empty_blocks=empty_blocks)
    ]
    literal = frozenset(
        key for item in catalogue for key in (slot_key(item.driver_path),) if not PLACEHOLDER.search(key)
    )
    judged = [(instance, _unmet(instance, entry), _absent_block(instance, entry.driver_path)) for instance in instances]
    held = [instance for instance, unmet, block in judged if not unmet and block is None]
    if held and held[0].template is None:
        return EntryJudgement(unmet={}, absent_block=None, value=_value_at(held[0], entry.driver_path, literal))
    if held:
        values = {
            instance.name: value
            for instance in held if (value := _value_at(instance, entry.driver_path, literal)) is not None
        }
        return EntryJudgement(unmet={}, absent_block=None, value=values or None)
    within = [(unmet, block) for _instance, unmet, block in judged if block is None]
    if within:
        return EntryJudgement(unmet=min((unmet for unmet, _block in within), key=len), absent_block=None, value=None)
    return EntryJudgement(
        unmet=min((unmet for _instance, unmet, _block in judged), key=len),
        absent_block=min((block for _instance, _unmet, block in judged), key=lambda block: (block.count("."), block)),
        value=None,
    )


def match_dynamic_entry(key: str, entries: Iterable[Any]) -> tuple[Any, dict[str, str]] | None:
    """Match ``key`` against a ``dynamic_path`` entry's template, returning the
    entry and the concrete value each placeholder captured, or ``None``. The
    first match wins."""
    normalized = slot_key(key)
    for entry in entries:
        if not getattr(entry, "dynamic_path", False):
            continue
        entry_key = slot_key(entry.driver_path)
        placeholders = PLACEHOLDER.findall(entry_key)
        match = re.fullmatch(PLACEHOLDER.sub(r"([^.]+)", re.escape(entry_key)), normalized)
        if match:
            return entry, dict(zip(placeholders, match.groups()))
    return None


def _scan_facts(mapping: Any, entries: tuple[Any, ...], document: str, catalogue: Any):
    """What the supplied C++ adds to the catalogue's rules; nothing when the source is not supplied.
    ``catalogue`` is the plugin's, so that a read is told from one of another document."""
    from .dict_keys_scanner import (
        built_when, compared_menus, document_scans, registered_menus, required_reads, supplied_scan, unread_entries,
    )

    scan = supplied_scan(mapping)
    if scan is None:
        return {}, {}, {}, {}, set()
    reviewed = json.loads(Path(mapping.allowlist_path).read_text())
    name = document.rsplit("/", 1)[-1]
    documents = {**(catalogue.documents if catalogue is not None else {}), name: entries}
    found = document_scans(scan, documents)[name]
    compared = compared_menus(found, entries, reviewed)
    return (
        required_reads(scan, entries, document=name, others=documents),
        registered_menus(reviewed, scan, entries),
        {path: menu.values for path, menu in compared.items()},
        built_when(reviewed, scan),
        {entry.driver_path for entry in unread_entries(found.scan, entries, reviewed)},
    )


def _scan_requirement(
    path: tuple[str, ...], reads: list[Any], context: Mapping[str, Any], document: str,
    built: Mapping[str, frozenset[str]],
) -> list[StrictDiagnostic]:
    """A key the C++ requires and the case lacks, in each block of the case that a class the case builds reads it from."""
    # A class is built when a selection table registers it under a name the case
    # selects, or when the scan or the plugin's reviewed ``built_when`` ties it to
    # a selector value the case holds. Inside a ``<name>`` block only that block's
    # values and those outside every block of its family count. A class nothing
    # ties to the case, and a read under a branch of its function, are noted, not judged.
    from .dict_keys_scanner import owner_of

    def ties(read: Any) -> frozenset[str] | None:
        if read.selected_as:
            return frozenset(name for _base, name in read.selected_as)
        return built.get(owner_of(read))

    segments = path[1:] if path[0].startswith("$") else path
    block, key = segments[:-1], segments[-1]
    wild = [PLACEHOLDER.fullmatch(s) is not None or s == "*" for s in block]
    pattern = re.compile(r"\.".join(r"[^.]+" if w else re.escape(s) for s, w in zip(block, wild)))
    blocks = sorted({
        ".".join(name.split(".")[:len(block)]) for name in context
        if len(name.split(".")) > len(block) and pattern.fullmatch(".".join(name.split(".")[:len(block)]))
    }) if block else [""]
    first = wild.index(True) if True in wild else None
    family = ".".join(block[:first]) + "." if first else ""
    reasons = {
        "not_tied": "the scan cannot tell whether this case builds the class that reads it",
        "branch": "the C++ reads it only under a condition of its own function",
    }
    found = []
    for scope in blocks:
        concrete = f"{scope}.{key}" if scope else key
        if _present(context.get(concrete)) or any(name.startswith(concrete + ".") for name in context):
            continue
        if first is not None:
            instance = ".".join(scope.split(".")[:first + 1]) + "."
            values = [v for k, v in context.items() if k.startswith(instance) or not k.startswith(family)]
        else:
            values = list(context.values())
        selected = {str(_word(value)) for value in values}
        groups: dict[str, list[Any]] = {"judged": [], "branch": [], "not_tied": []}
        for read in reads:
            names = ties(read)
            if (read.root or "").startswith("document:") or (names is not None and names & selected):
                groups["branch" if read.conditional else "judged"].append(read)
            elif names is None:
                groups["not_tied"].append(read)
        for name, group in groups.items():
            if not group:
                continue
            sources = ", ".join(sorted({f"{read.file}:{read.line} ({read.function})" for read in group}))
            lead = group[0]
            head = (
                f"{concrete} is read as {lead.method}<{lead.type or 'an unresolved type'}> with no default at "
                f"{sources}, and the catalogue does not list it (omnidriver catalog --uncatalogued describes it); "
            )
            tail = f" (below {path[0]})" if path[0].startswith("$") else ""
            if name == "judged":
                found.append(diagnostic(
                    "error", "cxx_required_key",
                    head + (
                        "the utility reads this document" if (lead.root or "").startswith("document:")
                        else "this case builds the class that reads it"
                    ) + f", so set {concrete} in {document}{tail}.",
                    source=document, field=concrete,
                ))
            else:
                found.append(diagnostic(
                    "info", "cxx_required_key_unjudged",
                    head + f"{reasons[name]}; if it applies, set {concrete} in {document}{tail}.",
                    source=document, field=concrete,
                ))
    return found


#: What follows a scheme's name in an ``fvSchemes`` value, by table and name: the table each following scheme word belongs to,
#: read from the constructors of the named schemes in OpenFOAM's source (``Foam::fv::gaussGrad`` reads an interpolation
#: scheme, ``cellLimitedGrad`` a gradient scheme, ``gaussLaplacianScheme`` an interpolation scheme and then an snGrad scheme).
#: A word no listed table follows is not judged, and a number is skipped: an interpolation scheme's own arguments are not
#: told apart from the schemes after it.
SCHEME_ARGUMENTS: dict[str, dict[str, tuple[str, ...]]] = {
    "ddtSchemes": {"bounded": ("ddtSchemes",)},
    "gradSchemes": {
        "Gauss": ("interpolationSchemes",), "iterativeGauss": ("interpolationSchemes",),
        **{name: ("gradSchemes",) for name in ("cellLimited", "faceLimited", "cellMDLimited", "faceMDLimited")},
    },
    "divSchemes": {"Gauss": ("interpolationSchemes",), "bounded": ("divSchemes",)},
    "laplacianSchemes": {name: ("interpolationSchemes", "snGradSchemes") for name in ("Gauss", "relaxedNonOrthoGauss")},
    "snGradSchemes": {"limited": ("snGradSchemes",)},
    "interpolationSchemes": {"skewCorrected": ("interpolationSchemes",)},
}


def _scheme_words(value: Any) -> list[str] | None:
    if isinstance(value, str):
        return value.split()
    if isinstance(value, (tuple, list)):
        return [str(word) for word in value if not isinstance(word, Mapping)]
    return None


def _is_number(word: str) -> bool:
    try:
        float(word)
    except ValueError:
        return False
    return True


def scheme_parts(table: str, value: Any) -> list[tuple[str, str, tuple[str, ...]]]:
    """``(table, name, arguments)`` for the scheme that opens an ``fvSchemes`` value and for each scheme it reads
    (:data:`SCHEME_ARGUMENTS`), ``arguments`` being the numbers written right after the name. A scheme that reads a
    number after the schemes it reads (``cellLimited Gauss linear 1``) has it taken for the last of those."""
    words = _scheme_words(value)
    return _scheme_parts(table, words)[0] if words else []


def _scheme_parts(table: str, words: list[str], at: int = 0) -> tuple[list[tuple[str, str, tuple[str, ...]]], int]:
    while at < len(words) and _is_number(words[at]):
        at += 1
    if at == len(words):
        return [], at
    name, at = words[at], at + 1
    arguments = []
    while at < len(words) and _is_number(words[at]):
        arguments.append(words[at])
        at += 1
    parts = [(table, name, tuple(arguments))]
    for follower in SCHEME_ARGUMENTS.get(table, {}).get(name.split("<")[0], ()):
        nested, at = _scheme_parts(follower, words, at)
        parts += nested
    return parts, at


def scheme_diagnostics(
    values: Mapping[str, Mapping[str, Any]], menus: Mapping[str, Iterable[str]], *, document: str, source_root: str,
) -> list[StrictDiagnostic]:
    """A note for each scheme name in an ``fvSchemes`` dictionary that the table it belongs to does not register.

    ``values`` is ``{table: {key: value}}`` as read, ``menus`` the names each table registers in the sources
    ``source_root`` names (OpenFOAM's, and the solver's own when supplied). A composite value (``Gauss linear corrected``) is judged by its parts: the name against its table, then
    each scheme it reads against that scheme's table (:data:`SCHEME_ARGUMENTS`). A note is a warning, never a refusal,
    and a ``default`` of ``none`` is OpenFOAM's own."""
    found = []
    for table, entries in values.items():
        for key, value in entries.items():
            words = _scheme_words(value)
            if not words or (key == "default" and words == ["none"]):
                continue
            for part_table, name, _arguments in _scheme_parts(table, words)[0]:
                menu = sorted(set(menus.get(part_table, ())))
                if not menu or name in menu:
                    continue
                near = get_close_matches(name, menu, n=3)
                found.append(diagnostic(
                    "warning", "openfoam_scheme_uncatalogued",
                    f"{table}.{key} names {name!r}, which the {part_table} table of {source_root} does not register"
                    + (f"; did you mean {', '.join(repr(item) for item in near)}?" if near else "")
                    + f" Its menu: {', '.join(menu)}.",
                    source=document, field=f"{table}.{key}",
                    detail={"table": part_table, "value": name, "menu": menu},
                ))
    return found


def _off_menu(value: Any, menu: Iterable[str], spelling: Spelling | None) -> list[str]:
    """The value, or each element of a list value, that ``menu`` does not hold under ``spelling``."""
    spell = spelling or (lambda name: name)
    known = {spell(name) for name in menu}
    items = value if isinstance(value, (list, tuple)) else [value]
    return [str(_word(item)) for item in items if spell(str(_word(item))) not in known]


def _openfoam_table_check(entry: Any, concrete: str, value: Any, violated: Any) -> None:
    # Without a supplied source the menu is the snapshot's, which nothing is refused against; the listing says so.
    names, root = table_menu(entry.table, os.environ)
    if root is not None and str(value) not in names:
        violated(
            concrete, f"{concrete} is {value!r}, not one of the names OpenFOAM's {entry.table} table registers in "
            f"{SOURCE_ROOT_VARIABLE}={root}: {sorted(names)}.",
            {"menu": sorted(names)},
        )


def rule_diagnostics(
    entries: Iterable[Any], context: Mapping[str, Any], *, document: str, mapping: Any = None,
    catalogue: Any = None,
) -> list[StrictDiagnostic]:
    """Every catalogue relation ``context`` (a dictionary's leaves, keyed by
    dotted path below the catalogue's scope token) violates, each enum value
    outside its menu, each value (or list element) outside the ``menu_when``
    menu its selector's value picks and, when the plugin's ``mapping`` supplies its C++
    source, each key that C++ requires and ``context`` lacks. A menu is the names
    the C++ registers for the enum when its source is supplied and maps it to a
    selection table; otherwise the catalogue's, with the literals the C++ compares the value against.
    ``catalogue``, the plugin's ``DictionaryCatalog``, tells a read of this
    document from one of another."""
    entries = tuple(entries)
    requirements, registered, compared, built, unread = _scan_facts(mapping, entries, document, catalogue)
    templates = _templates(entries)
    defaults = _defaults(entries)
    found: list[StrictDiagnostic] = []
    unmet_groups: set[frozenset[str]] = set()

    def violated(field: str, message: str, rule: Mapping[str, Any]) -> None:
        found.append(diagnostic("error", "catalog_rule", message, source=document, field=field, detail={"rule": rule}))

    for entry in entries:
        for instance in _bound(entry, context, defaults, templates):
            concrete = instance.resolve(entry.driver_path)
            if PLACEHOLDER.search(concrete):
                continue
            set_here = instance.is_set(entry.driver_path)
            forbidden = instance.forbidden_by(entry)
            if set_here and forbidden:
                violated(concrete, f"{concrete} is forbidden when {_format(forbidden)}.", {"forbidden_when": _listed(forbidden)})
            if not instance.applies(entry):
                continue
            if entry.required_one_of:
                members = (entry.driver_path, *entry.required_one_of)
                group = frozenset(instance.resolve(member) for member in members)
                if group not in unmet_groups and not any(instance.is_set(member) for member in members):
                    unmet_groups.add(group)
                    violated(concrete, f"one of {', '.join(sorted(group))} is required.", {"required_one_of": sorted(group)})
            if instance.requires(entry) and not set_here and entry.driver_path not in unread:
                condition = f" when {_format(entry.required_when)}" if entry.required_when else ""
                violated(
                    concrete, f"{concrete} is required{condition}.",
                    {"required_when": _listed(entry.required_when)} if entry.required_when else {"required": True},
                )
            if not set_here:
                continue
            named = compared.get(entry.driver_path, frozenset())
            menu = registered.get(entry.driver_path) or set(entry.enum_values) | named
            value = _word(context.get(instance.resolve(entry.driver_path)))
            if entry.value_kind == "enum" and menu and _present(value) and value not in menu:
                source = (
                    "the supplied C++ registers" if entry.driver_path in registered
                    else "the catalogue lists or the supplied C++ compares" if named else "the catalogue lists"
                )
                violated(
                    concrete, f"{concrete} is {value!r}, not one of the values {source}: {sorted(menu)}.",
                    {"menu": sorted(menu)},
                )
            for selector, menus in entry.menu_when.items():
                selected = _word(instance.context.get(instance.resolve(selector), defaults.get(slot_key(selector))))
                if not isinstance(selected, str) or selected not in menus:
                    continue
                menu = menus[selected]
                if stray := _off_menu(value, menu, entry.menu_spelling):
                    near = sorted({match for item in stray for match in get_close_matches(item, menu, n=3)})
                    violated(
                        concrete, f"{concrete} holds {', '.join(map(repr, stray))}, which {slot_key(selector)}={selected} does not "
                        "offer" + (f"; did you mean {', '.join(map(repr, near))}?" if near else ".")
                        + f" Its menu: {', '.join(menu)}.",
                        {"menu_when": {selector: {selected: list(menu)}}},
                    )
            if isinstance(entry, OpenFoamTableEntry) and _present(value):
                _openfoam_table_check(entry, concrete, value, violated)
            number = _magnitude(value)
            if broken := bound_violations(numeric_bounds(entry), number):
                violated(
                    concrete, f"{concrete} is {number!r}, outside the catalogue's bounds: {'; '.join(bound_reasons(broken))}.",
                    broken,
                )
            for sibling in entry.mutually_exclusive_with:
                if instance.is_set(sibling):
                    violated(
                        concrete, f"{concrete} is mutually exclusive with {instance.resolve(sibling)}.",
                        {"mutually_exclusive_with": [instance.resolve(sibling)]},
                    )
            for sibling in entry.co_required_with:
                if not instance.is_set(sibling):
                    violated(
                        concrete, f"{concrete} requires {instance.resolve(sibling)} to be set as well.",
                        {"co_required_with": [instance.resolve(sibling)]},
                    )
    for path, reads in requirements.items():
        found += _scan_requirement(path, reads, context, document, built)
    return found


_INCLUDE_IF_PRESENT = re.compile(r'^\s*#includeIfPresent\s+"(?P<path>[^"]+)"', re.MULTILINE)
_REQUIREMENTS = ("required", "required_when", "required_one_of")


def _absent_includes(case_root: Path, relpath: str) -> list[str]:
    try:
        text = (case_root / relpath).read_text()
    except OSError:
        return []
    named = (
        match["path"].replace("<case>/", "").replace("<constant>/", "constant/").replace("<system>/", "system/")
        for match in _INCLUDE_IF_PRESENT.finditer(text)
    )
    return sorted({path for path in named if not (case_root / path).exists()})


def awaiting_absent_includes(case_root: Path, found: Iterable[StrictDiagnostic]) -> tuple[StrictDiagnostic, ...]:
    """``found``, with each missing required key of a document that includes, if present, files the case does not
    hold saying so (``detail["awaits"]``): a case script that writes them may supply the key."""
    case_root = Path(case_root)
    marked: list[StrictDiagnostic] = []
    for item in found:
        rule = (item.detail or {}).get("rule", {})
        absent = (
            _absent_includes(case_root, item.source)
            if item.level == "error" and item.source and any(name in rule for name in _REQUIREMENTS) else []
        )
        marked.append(diagnostic(
            item.level, item.code, item.message, source=item.source, field=item.field,
            detail={**item.detail, "awaits": absent},
        ) if absent else item)
    return tuple(marked)


def document_rule_diagnostics(
    case_root: Path, documents: Mapping[str, Iterable[Any]], *, mapping: Any = None, catalogue: Any = None,
) -> tuple[StrictDiagnostic, ...]:
    """:func:`rule_diagnostics` over each document the case holds, ``documents`` mapping a case-relative path to the
    entries that catalogue it; a document the case does not hold is skipped, and one that cannot be read is an error."""
    found: list[StrictDiagnostic] = []
    for relpath, entries in documents.items():
        path = Path(case_root) / relpath
        if not path.is_file():
            continue
        try:
            leaves = read_leaves(path)
        except (OSError, ValueError, KeyError) as exc:
            found.append(diagnostic("error", "case_unreadable", f"{path} cannot be read: {exc}", source=relpath))
            continue
        found += rule_diagnostics(entries, leaves, document=relpath, mapping=mapping, catalogue=catalogue)
    return tuple(found)
