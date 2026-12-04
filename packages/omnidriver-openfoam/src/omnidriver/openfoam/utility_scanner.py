"""The utilities a supplied OpenFOAM repository builds, each described from its source: one reader for every
OpenFOAM-based solver.

A utility is found by the ``Make/files`` whose ``EXE`` rule builds it; nothing is searched for beyond it. Its command
line is read from its C++ (``argList::addOption``/``addBoolOption``, ``args.getOrDefault<T>`` and
``argList::addArgument``/``validArgs.append``, and the options OpenFOAM's headers add). Its prose and the files it
writes are the solver's ``utility.manifest.toml`` beside its ``Make``, when there is one; a malformed one is that
utility's problem alone.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, NamedTuple

from omnidriver.core.utility_catalog import Utility

from .build_products import _EXE_RULE, _walk
from .dict_keys_scanner import _close, _default_value, _literal, _split_args, _strip_comments

MANIFEST = "utility.manifest.toml"

_OPTION = re.compile(r"\bargList\s*::\s*add(?P<bool>Bool)?Option\s*\(")
_ARGUMENT = re.compile(r"\bargList\s*::\s*(?:addArgument\s*\(|validArgs\s*\.\s*append\s*\()")
_DEFAULT = re.compile(r"\bargs\s*\.\s*getOrDefault\s*<[^;()]*?>\s*\(")
_INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*"([^"]+)"', re.MULTILINE)
_SOURCE_LINE = re.compile(r"^\s*([^\s=#]+\.C)\s*$", re.MULTILINE)
_SOURCE_SUFFIXES = (".C", ".H")
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")

#: Options an OpenFOAM header or call adds to a utility's command line.
_STANDARD_OPTIONS = {
    "addRegionOption.H": ("region",),
    "addAllRegionsOption.H": ("allRegions",),
    "addDictOption.H": ("dict",),
    "addOverwriteOption.H": ("overwrite",),
    "timeSelector::addOptions": ("time", "latestTime", "noZero", "constant", "noConstant", "withZero"),
}

#: The manifest's text fields omniD reads; every other key but ``name`` and ``outputs`` is the solver's, neither read
#: nor refused.
_TEXT_FIELDS = ("description", "purpose", "example")


class UtilitySource(NamedTuple):
    """The folder holding a utility's ``Make``, and the C++ files it compiles and keeps beside it."""

    folder: Path
    sources: tuple[Path, ...]


@dataclass(frozen=True)
class UtilityCommandLine:
    """What a utility's C++ declares: each option with where (``switches`` are those taking no value), each
    ``args.getOrDefault`` default, its positional arguments in order, and the standard options its headers add."""

    name: str
    options: dict[str, str] = field(default_factory=dict)
    switches: frozenset[str] = frozenset()
    defaults: dict[str, tuple[str, str]] = field(default_factory=dict)
    arguments: tuple[str, ...] = ()
    standard: frozenset[str] = frozenset()

    def to_json(self) -> dict[str, Any]:
        def default(option: str) -> object:
            # A number keeps the C++'s own spelling (-1, not -1.0); an expression the scan cannot read is its text.
            text = self.defaults.get(option, ("", ""))[0].strip()
            value = _default_value(text, cxx=True) if text else None
            return text if value is None or isinstance(value, float) else value

        return {
            "options": [
                {"name": f"-{option}", "takes_value": option not in self.switches, "default": default(option),
                 "source": where}
                for option, where in sorted(self.options.items())
            ],
            "standard_options": sorted(f"-{option}" for option in self.standard),
            "arguments": list(self.arguments),
        }


def utility_sources(repository_root: Path) -> dict[str, UtilitySource]:
    """Each utility a ``Make/files`` under ``repository_root`` builds into an application folder, with the folder that
    holds its ``Make``, the C++ files it compiles (the ``Make/files`` lines) and the headers and sources beside it."""
    found: dict[str, UtilitySource] = {}
    for make_files in (path for path in _walk(Path(repository_root).resolve()) if path.name == "files" and path.parent.name == "Make"):
        text = make_files.read_text(errors="replace")
        names = [name for _, name in _EXE_RULE.findall(text)]
        if not names:
            continue
        folder = make_files.parent.parent
        listed = [(folder / line).resolve() for line in _SOURCE_LINE.findall(text)]
        beside = sorted(path for path in folder.iterdir() if path.suffix in _SOURCE_SUFFIXES)
        sources = tuple(dict.fromkeys(path for path in (*listed, *beside) if path.is_file()))
        for name in names:
            found.setdefault(name, UtilitySource(folder, sources))
    return found


def _first_literal(text: str, open_at: int) -> tuple[list[str], int]:
    close = _close(text, open_at)
    return _split_args(text[open_at + 1:close]), close


def read_command_line(name: str, sources: Iterable[Path], *, root: Path) -> UtilityCommandLine:
    """``name``'s command line as its ``sources`` declare it; a ``source`` is named relative to ``root``."""
    options: dict[str, str] = {}
    switches: set[str] = set()
    defaults: dict[str, tuple[str, str]] = {}
    arguments: list[str] = []
    standard: set[str] = set()
    for path in sources:
        raw = path.read_text(errors="replace")
        for header in _INCLUDE.findall(raw):
            standard.update(_STANDARD_OPTIONS.get(Path(header).name, ()))
        text = _strip_comments(raw)
        if re.search(r"\btimeSelector\s*::\s*addOptions\s*\(", text):
            standard.update(_STANDARD_OPTIONS["timeSelector::addOptions"])
        where = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)

        def at(position: int) -> str:
            return f"{where}:{text.count(chr(10), 0, position) + 1}"

        for match in _OPTION.finditer(text):
            args, _ = _first_literal(text, match.end() - 1)
            option = _literal(args[0]) if args else None
            if option is not None and option not in options:
                options[option] = at(match.start())
                if match.group("bool"):
                    switches.add(option)
        for match in _ARGUMENT.finditer(text):
            args, _ = _first_literal(text, match.end() - 1)
            argument = _literal(args[0]) if args else None
            if argument is not None:
                arguments.append(argument)
        for match in _DEFAULT.finditer(text):
            args, _ = _first_literal(text, match.end() - 1)
            option = _literal(args[0]) if args else None
            if option is not None and len(args) == 2:
                defaults.setdefault(option, (args[1], at(match.start())))
    return UtilityCommandLine(
        name=name, options=options, switches=frozenset(switches), defaults=defaults, arguments=tuple(arguments),
        standard=frozenset(standard),
    )


def _output(path: Path, value: object) -> str:
    """A manifest output as a case-relative path pattern: a ``{time}`` segment becomes the instance placeholder."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path}: each 'outputs' entry must be a non-empty string, got {value!r}")
    pure = PurePosixPath(value)
    if pure.is_absolute() or ".." in pure.parts:
        raise ValueError(f"{path}: output {value!r} must stay inside the case: it is absolute or climbs out of it")
    parts = ["{instance}" if part == "{time}" else part for part in value.split("/")]
    for part in parts:
        if part != "{instance}" and _PLACEHOLDER.search(part):
            raise ValueError(
                f"{path}: output {value!r} has a placeholder other than a whole {{time}} segment, which omniD cannot expand"
            )
    return "/".join(parts)


def read_manifest(path: Path, *, name: str) -> dict[str, Any]:
    """The fields of the solver's ``utility.manifest.toml`` at ``path`` that omniD reads, as :class:`Utility` keyword
    arguments; every other key is left alone. A field of the wrong type, an output outside the case, or a ``name`` other
    than the ``EXE`` rule's is refused by name (``ValueError``)."""
    try:
        raw = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"{path}: cannot read the utility manifest: {exc}") from exc
    if raw.get("name") != name:
        raise ValueError(f"{path}: 'name' is {raw.get('name')!r}; the Make/files EXE rule beside it builds {name!r}")
    if not isinstance(raw.get("description"), str):
        raise ValueError(f"{path}: 'description' is required and must be a string")
    if "\n" in raw["description"].strip():
        raise ValueError(f"{path}: 'description' must be one line")
    fields: dict[str, Any] = {}
    for key in _TEXT_FIELDS:
        if key in raw and not isinstance(raw[key], str):
            raise ValueError(f"{path}: {key!r} must be a string, got {type(raw[key]).__name__}")
        fields[key] = raw.get(key, "").strip()
    outputs = raw.get("outputs", [])
    if not isinstance(outputs, list):
        raise ValueError(f"{path}: 'outputs' must be a list of paths, got {type(outputs).__name__}")
    fields["outputs"] = tuple(dict.fromkeys(_output(path, value) for value in outputs))
    return fields


@lru_cache(maxsize=None)
def _repository_utilities(root: Path) -> Mapping[str, Utility]:
    found: dict[str, Utility] = {}
    for name, (folder, sources) in sorted(utility_sources(root).items()):
        manifest = folder / MANIFEST
        command_line = read_command_line(name, sources, root=root).to_json()
        try:
            found[name] = Utility(
                name=name, command_line=command_line,
                **(read_manifest(manifest, name=name) if manifest.is_file() else {}),
            )
        except ValueError as exc:
            found[name] = Utility(name=name, command_line=command_line, manifest_problem=str(exc))
    return MappingProxyType(found)


def repository_utilities(repository_root: Path) -> dict[str, Utility]:
    """Every utility the repository at ``repository_root`` builds, by name, described from its source; read once per
    root. A utility whose manifest is malformed is listed without the manifest's fields and says why
    (``manifest_problem``); no other utility is affected."""
    return dict(_repository_utilities(Path(repository_root).resolve()))
