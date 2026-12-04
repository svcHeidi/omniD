"""Cardiac-plugin-owned halves of command authorization: its own solver, and the utilities of the supplied
cardiacFOAM repository.
"""

from __future__ import annotations

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.core.plugin_interface import driver_context as _driver_context
from omnidriver.core.runtime.workflow import validate_workflow_commands
from omnidriver.core.utility_catalog import repository_utilities
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin
from utility_tree import with_utilities

# Supplied, not discovered: with a second adapter installed there is no default.
_CTX = _driver_context(
    OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:command_authorization",
)


def _dag(command: str) -> dict:
    return {"steps": [{"id": "s", "command": command, "depends_on": []}]}


def test_cardiac_plugin_authorizes_its_own_solver() -> None:
    errors = [d for d in validate_workflow_commands(_dag("cardiacFoam"), driver_context=_CTX) if d.level == "error"]
    assert errors == []


def test_a_utility_is_authorized_by_the_supplied_repository_that_builds_it(tmp_path) -> None:
    context = with_utilities(_CTX, tmp_path, "bathBidomainInterfaceMetrics")
    assert set(repository_utilities(context)) == {"bathBidomainInterfaceMetrics"}
    assert validate_workflow_commands(_dag("bathBidomainInterfaceMetrics"), driver_context=context) == ()


def test_without_a_repository_no_utility_is_authorized_and_the_refusal_says_so() -> None:
    (refusal,) = validate_workflow_commands(_dag("bathBidomainInterfaceMetrics"), driver_context=_CTX)
    assert refusal.code == "unknown_workflow_command"
    assert "pass --repo" in refusal.message


def test_the_solver_is_the_only_command_credited_with_a_runs_artifacts() -> None:
    """Only solver_commands() may be credited with a run's artifacts (normalize_workflow_dag)."""
    assert _CTX.stack.call("get_solver_commands") == frozenset({"cardiacFoam"})
    assert _CTX.stack.call("get_auxiliary_commands") == frozenset()


_BROKEN = {"sweepCurrents": 'name = "sweepCurrent"\ndescription = "d"\n'}
_MISNAMED = "'name' is 'sweepCurrent'; the Make/files EXE rule beside it builds 'sweepCurrents'"


def test_describe_lists_a_wrongly_described_utility_with_what_is_wrong_with_it(tmp_path, capsys, monkeypatch) -> None:
    import json

    from omnidriver.cli import main

    monkeypatch.delenv(CardiacFoamPlugin.get_profile().cxx_mapping.source_root_variable, raising=False)
    root = with_utilities(_CTX, tmp_path, "sweepCurrents", "listCellModelsVariables", manifests=_BROKEN).repository.root
    assert main(["describe", "--repo", str(root)]) == 0
    manifest = json.loads(capsys.readouterr().out)["capability_manifest"]
    assert _MISNAMED in manifest["utilities"]["sweepCurrents"]["manifest_problem"]
    assert "command_line" in manifest["utilities"]["sweepCurrents"]
    assert "manifest_problem" not in manifest["utilities"]["listCellModelsVariables"]
    assert manifest["allowed_commands"]["utilities"] == ["listCellModelsVariables"]


def test_a_step_runs_the_other_utilities_of_a_repository_with_a_wrongly_described_one(tmp_path) -> None:
    context = with_utilities(_CTX, tmp_path, "sweepCurrents", "listCellModelsVariables", manifests=_BROKEN)
    assert validate_workflow_commands(_dag("listCellModelsVariables"), driver_context=context) == ()
    assert validate_workflow_commands(_dag("cardiacFoam"), driver_context=context) == ()


def test_a_step_that_runs_a_wrongly_described_utility_is_refused_by_name(tmp_path) -> None:
    context = with_utilities(_CTX, tmp_path, "sweepCurrents", manifests=_BROKEN)
    (refusal,) = validate_workflow_commands(_dag("sweepCurrents"), driver_context=context)
    assert refusal.code == "utility_manifest_malformed"
    assert "'sweepCurrents'" in refusal.message and _MISNAMED in refusal.message
