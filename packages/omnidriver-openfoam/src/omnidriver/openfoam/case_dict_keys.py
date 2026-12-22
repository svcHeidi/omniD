"""Warn about case-dictionary keys the active plugin's catalogue does not
know: the reverse of `dict_keys_scanner` (what C++ accepts vs. what was
actually written). OpenFOAM ignores an unrecognised key silently."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path

from omnidriver.core.contracts.catalogue_paths import PLACEHOLDER
from omnidriver.core.planning_types import StrictDiagnostic, diagnostic

# OpenFOAM's runtime-selection convention: a model selected by <key> reads its
# settings from a sibling <modelName>Coeffs sub-dictionary, which belongs to
# OpenFOAM rather than any plugin's catalogue -- so it's exempted here rather
# than warned on every case (a misspelling, e.g. "...Coefs", still is).
_RTS_COEFFS_SUFFIX = "Coeffs"


def _is_directive(key: object) -> bool:
    """A preprocessing directive (`#includeIfPresent`, `#include`, `#calc` ...), or the expansion of a variable into
    the dictionary (`$var;`, `$:a.b;`), that the parser surfaces as a key."""
    return str(key).startswith(("#", "$"))


def _scope_relative(trail: tuple[str, ...]) -> tuple[str, ...]:
    """Drop a leading runtime-selection scope dict so a trail aligns with catalogue paths relative to `<model>Coeffs`."""
    if trail and trail[0].endswith(_RTS_COEFFS_SUFFIX):
        return trail[1:]
    return trail


def _prefixes(catalogued_paths: Iterable[str]) -> set[tuple[str, ...]]:
    """Every catalogue path and each of its prefixes, so a container is legitimate even when no path ends there."""
    out: set[tuple[str, ...]] = set()
    for path in catalogued_paths:
        segments = tuple(path.split("."))
        for i in range(1, len(segments) + 1):
            out.add(segments[:i])
    return out


def _matches(trail: tuple[str, ...], known: set[tuple[str, ...]]) -> bool:
    """Does ``trail`` match a catalogue prefix, ``<placeholder>`` matching any?"""
    for candidate in known:
        if len(candidate) != len(trail):
            continue
        if all(
            PLACEHOLDER.fullmatch(c) or c == t
            for c, t in zip(candidate, trail)
        ):
            return True
    return False


def case_dict_key_diagnostics(
    case_root: str | Path,
    *,
    catalogued_paths: Iterable[str],
    dict_relpaths: Sequence[str],
    scanned: Callable[[str, tuple[str, ...]], bool] | None = None,
    unread: Iterable[tuple[str, str]] = (),
    case_variable_prefix: str | None = None,
    paths_by_document: Mapping[str, Iterable[str]] | None = None,
    refused: Iterable[str] = (),
) -> tuple[StrictDiagnostic, ...]:
    """Warn about keys in `dict_relpaths` absent from the catalogue; the
    catalogue deliberately omits keys OpenFOAM itself owns, so an unmatched key
    needs human judgement rather than a failed plan. An unmatched key named in
    ``refused``, which the supplied C++ names only to stop the run, is an error.

    ``scanned(relpath, trail)`` says whether the solver's own source reads
    that key: the plan then reports it once, as an uncatalogued note, and this
    check stays silent. A key at one of the catalogue paths in ``unread``, each
    ``(document, path)`` (the supplied C++ no longer reads them), is warned
    about as having no effect in that document only. A key beginning with
    ``case_variable_prefix`` is a case variable the solver skips: never warned about.

    Matching is by position, not bare name: a trail matches a catalogue path
    (or a path prefix) with `<placeholder>` segments matching any name --
    otherwise an author's own instance label (e.g. `ecgDomains { ECG {...} }`)
    is indistinguishable from a misspelling. A path that begins with a
    placeholder names the entries of one document only, so it is known only
    in the document ``paths_by_document`` (by file name) lists it for;
    without that mapping it is known everywhere. A parse
    or IO failure reports `case_dict_inspection_unavailable` instead of
    emitting spurious key warnings for that file.
    """
    catalogued_paths = tuple(catalogued_paths)
    refused = frozenset(refused)
    if paths_by_document is None:
        shared, own = _prefixes(catalogued_paths), {}
    else:
        shared = _prefixes(path for path in catalogued_paths if not PLACEHOLDER.fullmatch(path.split(".", 1)[0]))
        own = {name: _prefixes(paths) for name, paths in paths_by_document.items()}
    unread_paths: dict[str, set[tuple[str, ...]]] = {}
    for document, path in unread:
        unread_paths.setdefault(document.rsplit("/", 1)[-1], set()).add(tuple(path.split(".")))
    root = Path(case_root)
    diagnostics: list[StrictDiagnostic] = []

    for relpath in dict_relpaths:
        path = root / relpath
        try:
            if not path.is_file():
                continue
            from foamlib import FoamFile

            parsed = FoamFile(path)
            known = shared | own.get(relpath.rsplit("/", 1)[-1], set())
            unmatched = [
                trail for trail in _unmatched(parsed, known)
                if (scanned is None or not scanned(relpath, trail))
                and not (case_variable_prefix and trail[-1].startswith(case_variable_prefix))
            ]
            retired = unread_paths.get(relpath.rsplit("/", 1)[-1], set())
            ignored = [trail for trail in _leaves(parsed) if _matches(_scope_relative(trail), retired)]
        except Exception as exc:
            diagnostics.append(
                diagnostic(
                    "warning",
                    "case_dict_inspection_unavailable",
                    f"{relpath}: dictionary key inspection unavailable: "
                    f"{type(exc).__name__}: {exc}",
                    source=relpath,
                )
            )
            continue
        for trail in ignored:
            diagnostics.append(
                diagnostic(
                    "warning",
                    "unread_case_dict_key",
                    (
                        f"{relpath}: key {'.'.join(trail)!r} is catalogued, but the supplied "
                        "C++ no longer reads it, so setting it has no effect."
                    ),
                    source=relpath,
                    field=trail[-1],
                )
            )
        for trail in unmatched:
            where = ".".join(trail)
            if trail[-1] in refused:
                diagnostics.append(
                    diagnostic(
                        "error",
                        "refused_case_dict_key",
                        f"{relpath}: key {where!r} is one the supplied C++ names only to stop the run on it.",
                        source=relpath,
                        field=trail[-1],
                    )
                )
                continue
            diagnostics.append(
                diagnostic(
                    "warning",
                    "uncatalogued_case_dict_key",
                    (
                        f"{relpath}: key {where!r} is not in the active "
                        "plugin's dictionary catalogue. OpenFOAM ignores "
                        "unrecognised keys, so if this is a misspelling the "
                        "solver will silently fall back to its default."
                    ),
                    source=relpath,
                    field=trail[-1],
                )
            )
    return tuple(diagnostics)


def _leaves(node: Mapping, trail: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
    found: list[tuple[str, ...]] = []
    for key in node:
        if _is_directive(key):
            continue
        full = trail + (str(key),)
        if hasattr(node[key], "keys"):
            found.extend(_leaves(node[key], full))
        else:
            found.append(full)
    return found


def _unmatched(
    node: Mapping,
    known: set[tuple[str, ...]],
    trail: tuple[str, ...] = (),
) -> list[tuple[str, ...]]:
    """Outermost unmatched keys, depth-first; an unmatched container is reported once, not descended into."""
    found: list[tuple[str, ...]] = []
    for key in node:
        if _is_directive(key):
            continue
        value = node[key]
        full = trail + (str(key),)
        if not _matches(_scope_relative(full), known) and not str(key).endswith(
            _RTS_COEFFS_SUFFIX
        ):
            found.append(full)
            continue
        if hasattr(value, "keys"):
            found.extend(_unmatched(value, known, full))
    return found
