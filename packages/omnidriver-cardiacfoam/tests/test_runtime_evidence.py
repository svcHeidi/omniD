"""The cardiac plugin's runtime evidence: the cardiacFoam binary as a provenance dependency, resolved in the
environment a run is given."""

from __future__ import annotations

from pathlib import Path

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.core.plugin_interface import driver_context as _driver_context
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin

# These declarations are cardiacFoam's own, so name the plugin: the ambient default
# has no single answer once a second adapter is installed.
_CTX = _driver_context(OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:runtime_evidence")


def test_the_solver_binary_resolves_on_path(tmp_path: Path) -> None:
    from omnidriver.cardiacfoam.runtime_evidence import solver_dependencies

    solver = tmp_path / "bin" / "cardiacFoam"
    solver.parent.mkdir()
    solver.write_text("#!/bin/sh\n")
    solver.chmod(0o755)
    (dependency,) = solver_dependencies({"PATH": str(solver.parent)})
    assert (dependency.name, dependency.path, dependency.required) == ("cardiacFoam", solver, True)
    (dependency,) = solver_dependencies({"PATH": ""})
    assert dependency.path is None and dependency.required is True


def test_the_extra_provenance_paths_resolve_the_solver_in_the_environment_given(tmp_path: Path) -> None:
    """The run's environment, not the process's: a plan that loads another build must fingerprint that build. The
    binary is never named by an Allrun-driven step's command, yet must still be fingerprinted, so it is required."""
    from omnidriver.core.plugin_interface import RuntimeDependency

    solver = tmp_path / "bin" / "cardiacFoam"
    solver.parent.mkdir()
    solver.write_text("#!/bin/sh\n")
    solver.chmod(0o755)
    dependencies = _CTX.stack.call("get_extra_provenance_paths", tmp_path, env={"PATH": str(solver.parent)})
    assert all(isinstance(dependency, RuntimeDependency) for dependency in dependencies)
    by_name = {dependency.name: dependency for dependency in dependencies}
    assert (by_name["cardiacFoam"].path, by_name["cardiacFoam"].required) == (solver, True)
