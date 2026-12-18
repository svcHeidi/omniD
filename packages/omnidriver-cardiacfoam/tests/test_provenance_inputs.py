"""Which on-disk files a workflow run consumes, as declared by cardiacFoam's provenance members."""

from __future__ import annotations

import shutil
from pathlib import Path

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.core.plugin_interface import driver_context as _driver_context
from omnidriver.core.runtime.provenance_inputs import enumerate_case_inputs
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin

# Two adapters are installed side by side, so there is no ambient default
# left to discover. A test that means cardiacFoam says so.
_CTX = _driver_context(OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:provenance_inputs")
SINGLE_CELL = Path(__file__).resolve().parent / "fixtures" / "tutorials" / "electrophysiologyProtocols" / "singleCell"


def test_system_and_constant_are_required_and_diagnostic_outputs_are_excluded(tmp_path: Path) -> None:
    """constant/C and constant/skewness are mesh-diagnostic byproducts nothing reads."""
    case = Path(shutil.copytree(SINGLE_CELL, tmp_path / "singleCell"))
    for byproduct in ("C", "skewness"):
        (case / "constant" / byproduct).write_bytes(b"mesh-diagnostic-byproduct")

    components = enumerate_case_inputs(case, workflow_dag={"steps": []}, driver_context=_CTX)
    included = {c.path for c in components if c.kind == "case_file"}

    assert {"system/controlDict", "constant/electroProperties"} <= included
    assert not included & {"constant/C", "constant/skewness"}
