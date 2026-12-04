#!/usr/bin/env python3
"""Export the utilities a solver repository builds, as its stack describes them, to JSON.

``--repo`` is the solver repository; its ``omnidriver.toml`` names the plugin.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
from pathlib import Path


def build_catalog(repo: Path) -> dict:
    from omnidriver.core.plugin_interface import load_plugin_context
    from omnidriver.core.repository import read_repository
    from omnidriver.core.utility_catalog import repository_utilities

    repository = read_repository(repo)
    context = dataclasses.replace(load_plugin_context(repository.plugin), repository=repository)
    utilities = repository_utilities(context)
    return {
        "version": "2",
        "utilities": [{"name": name, **utilities[name].to_json()} for name in sorted(utilities)],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, help="output JSON path")
    parser.add_argument("--repo", required=True, type=Path, help="the solver repository (holds omnidriver.toml)")
    args = parser.parse_args()
    catalog = build_catalog(args.repo)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(catalog, indent=2, sort_keys=True))
    print(f"Wrote {len(catalog['utilities'])} utility entries to {out_path}")


if __name__ == "__main__":
    main()
