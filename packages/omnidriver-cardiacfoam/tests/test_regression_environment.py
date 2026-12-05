"""A native regression script finds the shared regression library by walking up from its case; a staged copy has
no such ancestors, so the stack names the native library through the override the script reads."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.core.plugin_interface import driver_context as _driver_context
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin

_CTX = _driver_context(OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:regression_environment")
_LOOKUP = Path(__file__).parent / "fixtures" / "regression_lib_lookup.sh"


def _native_tree(root: Path) -> tuple[Path, Path]:
    library = root / "tutorials" / "regression" / "lib.sh"
    library.parent.mkdir(parents=True)
    library.write_text('echo "sourced ${BASH_SOURCE[0]}"\n')
    case = root / "tutorials" / "benchmarks" / "case"
    (case / "regression").mkdir(parents=True)
    shutil.copy(_LOOKUP, case / "regression" / "regressionTest.sh")
    return library, case


def _run(case: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(case / "regression" / "regressionTest.sh")], cwd=case, env={**os.environ, **env},
        capture_output=True, text=True,
    )


def test_the_library_the_native_case_would_find_is_named_and_a_staged_copy_sources_it(tmp_path):
    library, case = _native_tree(tmp_path / "repo")
    environment = _CTX.stack.call("get_regression_environment", native_case=case)
    assert environment == {"CARDIAC_REGRESSION_LIB": str(library)}

    staged = tmp_path / "work" / "case"
    shutil.copytree(case, staged)
    assert _run(staged, {}).returncode != 0
    sourced = _run(staged, environment)
    assert (sourced.returncode, sourced.stdout.strip()) == (0, f"sourced {library}")


def test_a_case_with_no_library_above_it_gets_no_variable(tmp_path):
    case = tmp_path / "case"
    case.mkdir()
    assert _CTX.stack.call("get_regression_environment", native_case=case) == {}
