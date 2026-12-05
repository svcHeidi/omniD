"""Parsers for the variable names cardiacFOAM's models report: ionic-model `*_Names.H` enums, and the
`io*Names()` accessors of active-tension models. Used by `scripts/regenerate-model-catalogs.py`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ParsedNames:
    states: tuple[str, ...]
    algebraic: tuple[str, ...]
    constants: tuple[str, ...]


_CATEGORY_KEYWORDS = {
    "states": "STATE",
    "algebraic": "ALGEBRAIC",
    "constants": "CONSTANT",
}

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT = re.compile(r"//[^\n]*")
_ENUM_HEADER = re.compile(r"enum\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{", re.MULTILINE)


def _strip_comments(text: str) -> str:
    text = _BLOCK_COMMENT.sub("", text)
    text = _LINE_COMMENT.sub("", text)
    return text


def _is_sentinel(identifier: str) -> bool:
    """Return True for `NUM_STATES`, `BATH_BIDOMAIN_NUM_STATES`, etc."""
    upper = identifier.upper()
    return upper.startswith("NUM_") or "_NUM_" in upper


def _parse_enum_body(body: str) -> tuple[str, ...]:
    body = _strip_comments(body)
    items: list[str] = []
    for raw in body.split(","):
        token = raw.strip()
        if not token:
            continue
        # Drop `= <value>` initialiser if present.
        if "=" in token:
            token = token.split("=", 1)[0].strip()
        if not token:
            continue
        if _is_sentinel(token):
            continue
        items.append(token)
    return tuple(items)


def _extract_enum_body(text: str, name_keyword: str) -> tuple[str, ...] | None:
    """The identifiers of the first enum whose name contains `name_keyword` (case-insensitive), or None."""
    text_nocomment = _strip_comments(text)
    keyword_upper = name_keyword.upper()
    for match in _ENUM_HEADER.finditer(text_nocomment):
        enum_name = match.group(1)
        if keyword_upper not in enum_name.upper():
            continue
        # Locate the matching closing brace from the position after `{`.
        start = match.end()
        depth = 1
        i = start
        while i < len(text_nocomment) and depth > 0:
            ch = text_nocomment[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            i += 1
        if depth != 0:
            return None
        body = text_nocomment[start : i - 1]
        return _parse_enum_body(body)
    return None


def parse_names_header(path: Path) -> ParsedNames:
    """Parse a `<Model>_<year>Names.H` file into (states, algebraic, constants).

    Missing categories are returned as empty tuples (some models have no
    algebraic or no constants list).
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    states = _extract_enum_body(text, _CATEGORY_KEYWORDS["states"]) or ()
    algebraic = _extract_enum_body(text, _CATEGORY_KEYWORDS["algebraic"]) or ()
    constants = _extract_enum_body(text, _CATEGORY_KEYWORDS["constants"]) or ()
    return ParsedNames(states=states, algebraic=algebraic, constants=constants)


def find_names_header(model_dir: Path) -> Path | None:
    """Locate the `<Model>_<year>Names.H` file under a model directory.

    Returns the first match; returns None if the model has no Names header.
    Skips `lnInclude/` (symlink mirror) which would yield duplicates.
    """
    if not model_dir.is_dir():
        return None
    candidates = [
        p
        for p in model_dir.glob("*Names.H")
        if "lnInclude" not in p.parts
    ]
    return candidates[0] if candidates else None


# Models whose catalogue entries are intentionally user-facing semantic labels
# (e.g. monodomain manufactured maps a 4-state enum down to a single "phi"
# field, plus "Iion_cm"). These are NOT regenerated from headers and are NOT
# compared against headers by the contract test. The C++ enum members exist
# for internal indexing only.
EXCLUDED_FROM_HEADER_SYNC: frozenset[str] = frozenset({
    "monodomainFDAManufactured",
    "bidomainFDAManufactured",
    "bathBidomainFDAManufactured",
    # compactBatched GPU models live under <Model>Batched/ directories and
    # have no own *Names.H — they reuse the parent CPU model's header.
    "AlievPanfilovcompactBatched",
    "BuenoOroviocompactBatched",
    "CourtemanchecompactBatched",
    "FabbricompactBatched",
    "GaurcompactBatched",
    "GrandicompactBatched",
    "PerisYaguecompactBatched",
    "StewartcompactBatched",
    "TNNPcompactBatched",
    "ToRORd_dynClcompactBatched",
    "TrovatocompactBatched",
    "TWorldcompactBatched",
})


_NAME_ARRAY = re.compile(r"(\w+)\s*\[[^\]]*\]\s*=\s*\{([^}]*)\}\s*;")
_IO_ACCESSOR = re.compile(r"(?:Foam::)?(\w+)::io(State|Algebraic|Constant)Names\(\)\s*const\s*\{")
_RETURNED = re.compile(r"return\s+(\w+)\s*;")


def _strings(body: str) -> tuple[str, ...]:
    return tuple(re.findall(r'"([^"]*)"', body))


def _braced_body(text: str, start: int) -> str:
    depth, i = 1, start
    while depth and i < len(text):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[start : i - 1]


def parse_active_tension_names(models_dir: Path) -> dict[str, ParsedNames]:
    """The names each active-tension model's ``ioStateNames``/``ioAlgebraicNames``/``ioConstantNames`` return,
    keyed by class: an array the accessor defines inline, or the ``*_NAMES`` array it returns from a header. These
    accessors are what ``activeTensionIO`` matches output names against."""
    sources = [path for path in models_dir.rglob("*") if path.suffix in {".C", ".H"} and "lnInclude" not in path.parts]
    texts = {path: _strip_comments(path.read_text(encoding="utf-8", errors="replace")) for path in sources}
    arrays = {name: _strings(body) for text in texts.values() for name, body in _NAME_ARRAY.findall(text)}
    found: dict[str, dict[str, tuple[str, ...]]] = {}
    for text in texts.values():
        for match in _IO_ACCESSOR.finditer(text):
            body = _braced_body(text, match.end())
            inline = _NAME_ARRAY.search(body)
            names = _strings(inline.group(2)) if inline else arrays[_RETURNED.search(body).group(1)]
            found.setdefault(match.group(1), {})[match.group(2)] = names
    return {
        model: ParsedNames(kinds.get("State", ()), kinds.get("Algebraic", ()), kinds.get("Constant", ()))
        for model, kinds in found.items()
    }
