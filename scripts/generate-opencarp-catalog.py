#!/usr/bin/env python3
"""Regenerate packages/omnidriver-opencarp/.../opencarp_parameters.json from the
installed openCARP (needs DYLD_LIBRARY_PATH on macOS). The file is keyed by the
release the binary's -buildinfo tag names; a plan warns (opencarp_version_mismatch)
while the binary on PATH reports another tag."""
import json
from pathlib import Path

from omnidriver.opencarp.catalog_generation import build_catalog

TARGET = Path(__file__).resolve().parents[1] / "packages/omnidriver-opencarp/src/omnidriver/opencarp/opencarp_parameters.json"
TARGET.write_text(json.dumps(build_catalog(), indent=1, sort_keys=True) + "\n")
print(f"wrote {TARGET}")
