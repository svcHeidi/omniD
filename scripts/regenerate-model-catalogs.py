#!/usr/bin/env python3
"""Compare cardiacFOAM's model catalogues with a supplied C++ source.

The `states`, `algebraic` and `constants` tuples of ionic_model_catalog.py are regenerated from each model's
`*_Names.H` header; other fields are left untouched. The active-tension catalogue is compared with each model's
`io*Names()` accessors (its states and algebraic names exactly, its constants as a subset, since it omits the derived
ones) and its drift is reported for a hand edit, never rewritten. `--check` writes nothing and exits non-zero on any
drift.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from omnidriver.cardiacfoam.active_tension_catalog import ACTIVE_TENSION_MODEL_CATALOG
from omnidriver.cardiacfoam.names_parser import (
    EXCLUDED_FROM_HEADER_SYNC,
    ParsedNames,
    find_names_header,
    parse_active_tension_names,
    parse_names_header,
)
from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin

REPO_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = (
    REPO_ROOT
    / "packages" / "omnidriver-cardiacfoam" / "src" / "omnidriver" / "cardiacfoam"
    / "ionic_model_catalog.py"
)
# The *_Names.H headers this script syncs against live in the C++ solver
# source, which this Python-only repo doesn't ship: the supplied source root
# the plugin profile declares (cxx_mapping.source_root), never a walk-up.
_MAPPING = CardiacFoamPlugin.get_profile().cxx_mapping
_SOURCE_ROOT = _MAPPING.source_root(os.environ)
IONIC_MODELS_DIR = (_SOURCE_ROOT or Path(f"${_MAPPING.source_root_variable}")) / "ionicModels"
ACTIVE_TENSION_MODELS_DIR = IONIC_MODELS_DIR.parent / "activeTensionModels"


def _format_tuple(items: tuple[str, ...]) -> str:
    if not items:
        return "()"
    return "(" + ", ".join(f'"{x}"' for x in items) + ")"


def rewrite_entry(text: str, model_name: str, parsed: ParsedNames) -> tuple[str, int]:
    """Replace the three data tuples of one model entry.

    Returns (new_text, n_substitutions); 0 means the entry did not match.
    """
    pattern = re.compile(
        r'("'
        + re.escape(model_name)
        + r'":\s*IonicModelEntry\(\s*\n)'
        + r"(?P<i1>[ \t]+)states=\([^)]*\),[ \t]*\n"
        + r"(?P<i2>[ \t]+)algebraic=\([^)]*\),[ \t]*\n"
        + r"(?P<i3>[ \t]+)constants=\([^)]*\),"
    )

    def repl(m: re.Match[str]) -> str:
        head = m.group(1)
        i1, i2, i3 = m.group("i1"), m.group("i2"), m.group("i3")
        return (
            f"{head}"
            f"{i1}states={_format_tuple(parsed.states)},\n"
            f"{i2}algebraic={_format_tuple(parsed.algebraic)},\n"
            f"{i3}constants={_format_tuple(parsed.constants)},"
        )

    return pattern.subn(repl, text)


def collect_models() -> list[tuple[str, Path]]:
    """[(model_name, header_path)] for every model directory with a Names header, minus the excluded models."""
    out: list[tuple[str, Path]] = []
    for child in sorted(IONIC_MODELS_DIR.iterdir()):
        if not child.is_dir() or child.name == "lnInclude":
            continue
        if child.name in EXCLUDED_FROM_HEADER_SYNC:
            continue
        header = find_names_header(child)
        if header is None:
            continue
        out.append((child.name, header))
    return out


def active_tension_drift() -> list[str]:
    """Each way the active-tension catalogue differs from the models' ``io*Names()`` accessors."""
    parsed = parse_active_tension_names(ACTIVE_TENSION_MODELS_DIR)
    drift = [
        f"{name}: only in the {'C++' if name in parsed else 'catalogue'}"
        for name in sorted(set(parsed) ^ set(ACTIVE_TENSION_MODEL_CATALOG))
    ]
    for name in sorted(set(parsed) & set(ACTIVE_TENSION_MODEL_CATALOG)):
        entry, names = ACTIVE_TENSION_MODEL_CATALOG[name], parsed[name]
        for kind in ("states", "algebraic"):
            if getattr(entry, kind) != getattr(names, kind):
                drift.append(f"{name}: {kind} {getattr(entry, kind)}, the C++ {getattr(names, kind)}")
        if unread := sorted(set(entry.constants) - set(names.constants)):
            drift.append(f"{name}: constants the C++ does not have: {unread}")
    return drift


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Write nothing; exit non-zero if either catalogue differs from the C++.",
    )
    args = parser.parse_args()

    if not (IONIC_MODELS_DIR.is_dir() and ACTIVE_TENSION_MODELS_DIR.is_dir()):
        print(
            f"No C++ source at {IONIC_MODELS_DIR.parent}: set "
            f"{_MAPPING.source_root_variable} to the native tutorials tree "
            f"(the source is ${_MAPPING.source_root_variable}/{_MAPPING.source_root_relative}).",
            file=sys.stderr,
        )
        return 1

    original = CATALOG_PATH.read_text(encoding="utf-8")
    text = original

    unmatched: list[str] = []
    for model_name, header in collect_models():
        parsed = parse_names_header(header)
        text, n = rewrite_entry(text, model_name, parsed)
        if n == 0:
            unmatched.append(model_name)
        elif n > 1:
            print(
                f"warning: {model_name} matched {n} times in catalogue "
                f"(expected 1)",
                file=sys.stderr,
            )

    if unmatched:
        print(
            "error: could not locate catalogue entries for:\n  "
            + "\n  ".join(unmatched)
            + "\n(catalogue file may have been reformatted - the regex expects "
            "states/algebraic/constants as the first three fields on single lines)",
            file=sys.stderr,
        )
        return 2

    drift = active_tension_drift()
    if drift:
        print(
            "active_tension_catalog.py differs from the io*Names() accessors; edit it by hand:\n  "
            + "\n  ".join(drift),
            file=sys.stderr,
        )

    if text == original:
        if not args.check:
            print("ionic_model_catalog.py: already in sync, no changes.")
    elif args.check:
        print(
            "ionic_model_catalog.py is OUT OF SYNC with *_Names.H headers.\n"
            "Run: python scripts/regenerate-model-catalogs.py",
            file=sys.stderr,
        )
        return 1
    else:
        CATALOG_PATH.write_text(text, encoding="utf-8")
        print(f"updated {CATALOG_PATH.relative_to(REPO_ROOT)}")
    return 1 if drift else 0

if __name__ == "__main__":
    sys.exit(main())
