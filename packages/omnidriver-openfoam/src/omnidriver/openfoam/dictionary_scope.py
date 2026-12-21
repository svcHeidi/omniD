"""What an OpenFOAM dictionary sets at a key path once its includes are followed, as the solver reads it.

OpenFOAM reads a dictionary top to bottom: ``#include`` and ``#includeIfPresent`` splice a file's entries in at the
scope where they stand, ``#remove`` drops entries from the enclosing dictionary, and a repeated key takes its last
value, a repeated sub-dictionary merging into the earlier one (``entry::globalInputMode`` is ``MERGE``), and
``$name;`` splices in the sub-dictionary it names. Only the case is read: a directive whose effect needs anything else
(an install's etc files, an environment variable, a missing mandatory include, a macro it cannot follow, code)
leaves every key it could reach :class:`ConfigValueUndetermined`, unless a later entry settles it. Deliberately not
``foamDictionary``, which needs an install and evaluates ``#calc`` and ``#codeStream``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from omnidriver.core.plugin_interface import ConfigValueUndetermined

from .dictionary_reader import _mask_comments

_INCLUDES = {"#include": True, "#includeIfPresent": False}
#: Values these directives compute are known only when OpenFOAM evaluates them.
_COMPUTED = re.compile(r"#(calc|codeStream|eval|include\w*)\b")
#: OpenFOAM's leading path tags (``stringOps::expandLeadingTag``) that name a folder of the case.
_CASE_TAGS = {"<case>": "", "<constant>": "constant", "<system>": "system", "$FOAM_CASE": ""}


def case_tagged_path(name: str, case_root: Path) -> Path | None:
    """The file an include names through a case tag (``<case>``, ``<constant>``, ``<system>``, ``$FOAM_CASE``), which
    OpenFOAM resolves from the case root; ``None`` for a name with no tag."""
    for tag, folder in _CASE_TAGS.items():
        if name == tag or name.startswith(tag + "/"):
            return case_root / folder / name[len(tag):].lstrip("/")
    return None
_MAX_INCLUDE_DEPTH = 32


@dataclass
class _Entry:
    name: str
    pattern: bool
    value: str | None = None
    items: list | None = None
    text: str = ""


@dataclass
class _Opaque:
    reason: str


@dataclass
class _Macro:
    """``$name;``: the entries of the sub-dictionary ``name`` names, spliced into this scope."""

    name: str


@dataclass
class _Remove:
    names: tuple[str, ...]


@dataclass
class _Parser:
    case_root: Path
    stack: tuple[Path, ...] = field(default_factory=tuple)

    def file(self, path: Path) -> list:
        resolved = path.resolve()
        if resolved in self.stack:
            raise ValueError(f"{path} includes itself")
        if len(self.stack) >= _MAX_INCLUDE_DEPTH:
            raise ValueError(f"{path}: includes nest deeper than {_MAX_INCLUDE_DEPTH}")
        inner = _Parser(self.case_root, (*self.stack, resolved))
        return _Text(_mask_comments(path.read_text()), path, inner).scope(top=True)

    def include(self, directive: str, argument: str, including: Path) -> list:
        target = self.target(directive, argument, including)
        if isinstance(target, _Opaque):
            return [target]
        if target.is_file():
            return self.file(target)
        if _INCLUDES[directive]:
            return [_Opaque(f"{directive} {argument}: the file is not in the case")]
        return []

    def target(self, directive: str, argument: str, including: Path) -> Path | _Opaque:
        name = argument.strip().strip('"')
        if (tagged := case_tagged_path(name, self.case_root)) is not None:
            return tagged
        if not name or any(mark in name for mark in "$~<"):
            return _Opaque(f"{directive} {argument}: the path needs more than the case to resolve")
        path = Path(name)
        return path if path.is_absolute() else including.parent / path


class _Text:
    def __init__(self, text: str, path: Path, parser: _Parser) -> None:
        self.text = text
        self.path = path
        self.parser = parser
        self.at = 0

    def fail(self, message: str) -> ValueError:
        line = self.text.count("\n", 0, self.at) + 1
        return ValueError(f"{self.path}:{line}: {message}")

    def blank(self) -> None:
        while self.at < len(self.text) and (self.text[self.at].isspace() or self.text[self.at] == ";"):
            self.at += 1

    def scope(self, *, top: bool = False) -> list:
        items: list = []
        while True:
            self.blank()
            if self.at >= len(self.text):
                if top:
                    return items
                raise self.fail("a sub-dictionary is not closed")
            char = self.text[self.at]
            if char == "}":
                if top:
                    raise self.fail("'}' closes no sub-dictionary")
                self.at += 1
                return items
            if char == "#":
                items.extend(self.directive())
            elif char == "(":
                # A list with no keyword (a mesh file's patch list) sets no key.
                self.value()
            else:
                items.append(self.entry())

    def directive(self) -> list:
        match = re.compile(r"#\w+").match(self.text, self.at)
        if match is None:
            raise self.fail("'#' starts no directive")
        word = match.group()
        self.at = match.end()
        if word in _INCLUDES:
            return self.parser.include(word, self.word(), self.path)
        if word == "#remove":
            return [self.remove()]
        if word == "#inputMode":
            mode = self.word()
            return [] if mode in ("merge", "default") else [_Opaque(f"#inputMode {mode}")]
        rest = self.line()
        return [_Opaque(f"{word} {rest}".strip())]

    def remove(self) -> _Remove | _Opaque:
        self.blank()
        if self.text.startswith("(", self.at):
            raw = self.value()
            words = raw.strip()[1:-1].split()
        else:
            raw = self.word()
            words = [raw]
        if any(not re.fullmatch(r"[A-Za-z_][\w.:-]*", word) for word in words):
            # A quoted name is a regular expression, a slash a scoped path: not evaluated here.
            return _Opaque(f"#remove {raw}")
        return _Remove(tuple(words))

    def line(self) -> str:
        """A directive's arguments: the rest of its line, and any brackets it opens there."""
        start, depth = self.at, 0
        while self.at < len(self.text):
            char = self.text[self.at]
            if char == '"':
                self.quoted()
                continue
            if char in "({[":
                depth += 1
            elif char in ")}]":
                if depth == 0:
                    break
                depth -= 1
            elif char == "\n" and depth == 0:
                break
            self.at += 1
        return " ".join(self.text[start:self.at].split())

    def word(self) -> str:
        self.blank_spaces()
        if self.text.startswith('"', self.at):
            return self.quoted()
        start, depth = self.at, 0
        while self.at < len(self.text):
            char = self.text[self.at]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif (char.isspace() and depth <= 0) or char in "{};\"":
                break
            self.at += 1
        if self.at == start:
            raise self.fail("expected a word")
        return self.text[start:self.at]

    def blank_spaces(self) -> None:
        while self.at < len(self.text) and self.text[self.at].isspace():
            self.at += 1

    def quoted(self) -> str:
        match = re.compile(r'"(?:\\.|[^"\\])*"', re.S).match(self.text, self.at)
        if match is None:
            raise self.fail("a quoted word is not closed")
        self.at = match.end()
        return match.group()

    def entry(self) -> _Entry | _Opaque:
        keyword = self.word()
        self.blank_spaces()
        if self.text.startswith("{", self.at):
            self.at += 1
            start = self.at
            items = self.scope()
            item = _Entry(keyword.strip('"'), keyword.startswith('"'), items=items, text=self.text[start:self.at - 1])
        else:
            item = _Entry(keyword.strip('"'), keyword.startswith('"'), value=self.value())
            if self.text.startswith(";", self.at):
                self.at += 1
        if keyword.startswith("$"):
            if item.items is None and not item.value:
                return _Macro(keyword[1:])
            return _Opaque(f"{keyword}: a macro names this entry")
        if "/" in keyword and not item.pattern:
            return _Opaque(f"{keyword}: a scoped keyword sets another scope")
        return item

    def value(self) -> str:
        """The text up to the entry's ``;`` at its own depth, or the end of its scope."""
        start, depth = self.at, 0
        while self.at < len(self.text):
            char = self.text[self.at]
            if char == '"':
                self.quoted()
                continue
            if self.text.startswith("#{", self.at):
                end = self.text.find("#}", self.at + 2)
                if end < 0:
                    raise self.fail("a #{ code block is not closed")
                self.at = end + 2
                continue
            if char in "({[":
                depth += 1
            elif char in ")}]":
                if depth == 0:
                    break
                depth -= 1
            elif char == ";" and depth == 0:
                break
            self.at += 1
        if depth:
            raise self.fail("a value's brackets are not closed")
        return " ".join(line.strip() for line in self.text[start:self.at].splitlines() if line.strip())


_ABSENT = object()


def _settle(items: list, name: str) -> tuple[object, list]:
    """What ``items`` leave at ``name``: ``_ABSENT``, a value's text, a :class:`_Opaque`, or ``dict`` with the
    sub-dictionary parts that merge, in order."""
    state: object = _ABSENT
    parts: list = []
    for item in items:
        if isinstance(item, _Opaque):
            state, parts = item, []
        elif isinstance(item, _Remove):
            if name in item.names:
                state, parts = _ABSENT, []
        elif item.name == name and not item.pattern:
            if item.items is None:
                state, parts = item.value, []
            elif state is dict:
                parts.append(item.items)
            else:
                # A sub-dictionary merges into whatever the directive before it may have set there.
                parts = ([[state]] if isinstance(state, _Opaque) else []) + [item.items]
                state = dict
    if state is _ABSENT:
        for item in reversed(items):
            if isinstance(item, _Entry) and item.pattern and _fullmatch(item.name, name):
                return (dict, [item.items]) if item.items is not None else (item.value, [])
    return state, parts


def _fullmatch(pattern: str, name: str) -> bool:
    try:
        return re.fullmatch(pattern, name) is not None
    except re.error:
        return pattern == name


def _expand(items: list, enclosing: tuple[list, ...], depth: int = 0) -> list:
    """``items`` with each ``$name;`` replaced by the entries it names: ``$:a.b`` from the top scope, ``$name``
    from this scope's earlier entries and then the enclosing scopes', as ``dictionary::csearchScoped`` looks."""
    expanded: list = []
    for item in items:
        if not isinstance(item, _Macro):
            expanded.append(item)
            continue
        found = _macro(item.name, expanded, enclosing) if depth < _MAX_INCLUDE_DEPTH else None
        if found is None:
            expanded.append(_Opaque(f"${item.name}: the macro names no sub-dictionary the reader can follow"))
        else:
            expanded.extend(_expand(found, enclosing, depth + 1))
    return expanded


def _macro(name: str, earlier: list, enclosing: tuple[list, ...]) -> list | None:
    if name.startswith(":"):
        path = name[1:].split(".")
        scopes = [enclosing[0] if enclosing else earlier]
    elif re.fullmatch(r"[A-Za-z_][\w]*", name):
        path = [name]
        scopes = [earlier, *reversed(enclosing)]
    else:
        return None
    for scope in scopes:
        items = scope
        for segment in path:
            state, parts = _settle(items, segment)
            if state is not dict:
                items = None
                break
            items = [item for part in parts for item in part]
        if items is not None:
            return items
        if _settle(scope, path[0])[0] is not _ABSENT:
            return None
    return None


def _render(parts: list) -> str:
    lines = []
    for items in parts:
        for item in items:
            if isinstance(item, _Entry):
                lines.append(f"{item.name} {{ {item.text.strip()} }}" if item.items is not None else f"{item.name} {item.value};")
    return "{\n" + "".join(" ".join(line.split()) + "\n" for line in lines) + "}"


def read_dictionary_value(case_root: Path, document: str | Path, key_path: tuple[str, ...]) -> str | None:
    """The text ``case_root/document`` sets at ``key_path``, includes followed: a value as written, a
    sub-dictionary as its entries between braces, or ``None`` when the key is not set.

    Raises :class:`~omnidriver.core.plugin_interface.ConfigValueUndetermined` when a directive the case alone
    cannot resolve may set the key, or the value is computed (``#calc``, ``#codeStream``); ``ValueError`` when the
    file is no dictionary."""
    path = Path(case_root) / document
    if not path.is_file():
        return None
    enclosing: tuple[list, ...] = ()
    items = _expand(_Parser(Path(case_root)).file(path), enclosing)
    for depth, name in enumerate(key_path):
        state, parts = _settle(items, name)
        if isinstance(state, _Opaque):
            raise ConfigValueUndetermined(state.reason)
        if state is _ABSENT:
            return None
        last = depth == len(key_path) - 1
        if state is not dict:
            if not last:
                return None
            if _COMPUTED.search(state):
                raise ConfigValueUndetermined(f"{'.'.join(key_path)} is computed when OpenFOAM reads it: {state}")
            return state
        enclosing = (*enclosing, items)
        items = _expand([item for part in parts for item in part], enclosing)
        if last:
            return _render([items])
    return None
