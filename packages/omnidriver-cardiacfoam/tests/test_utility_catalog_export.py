"""The utility-catalog exporter: every utility the supplied repository builds, as the stack describes it."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from utility_tree import write_repository

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "export-utility-catalog.py"


def test_the_exporter_writes_each_utility_the_repository_builds_sorted_by_name(tmp_path):
    repository = write_repository(
        tmp_path / "repository", "sweepCurrents", "listCellModelsVariables",
        manifests={"sweepCurrents": 'name = "sweepCurrents"\ndescription = "d"\n'},
    )
    out = tmp_path / "u.json"
    subprocess.run([sys.executable, str(SCRIPT), "--out", str(out), "--repo", str(repository.root)], cwd=REPO, check=True)
    data = json.loads(out.read_text())
    assert data["version"] == "2"
    assert [utility["name"] for utility in data["utilities"]] == ["listCellModelsVariables", "sweepCurrents"]
    assert set(data["utilities"][1]) == {"name", "description", "purpose", "example", "command_line", "outputs"}
    assert data["utilities"][1]["description"] == "d"
