"""Generic command authorization is plugin-owned, not baked into Core."""

from __future__ import annotations

from omnidriver.core.runtime.workflow import (
    CORE_NEUTRAL_COMMANDS,
    validate_workflow_commands,
)
from omnidriver.core.plugin_interface import driver_context
from plugins.toy import ToyProvider


def _dag(command: str) -> dict:
    return {"steps": [{"id": "s", "command": command, "depends_on": []}]}


def test_core_neutral_commands_contain_no_solver_names() -> None:
    assert "cardiacFoam" not in CORE_NEUTRAL_COMMANDS
    assert "bathBidomainInterfaceMetrics" not in CORE_NEUTRAL_COMMANDS
    # OpenFOAM tooling is declared by its adapter, not Core.
    assert "blockMesh" not in CORE_NEUTRAL_COMMANDS
    assert "decomposePar" not in CORE_NEUTRAL_COMMANDS
    assert "mpirun" in CORE_NEUTRAL_COMMANDS


def test_minimal_plugin_does_not_authorize_a_solver_command() -> None:
    context = driver_context(ToyProvider(), source="test:commands")
    codes = {
        d.code for d in validate_workflow_commands(
            _dag("solver-command"), driver_context=context
        )
    }
    assert "unknown_workflow_command" in codes


def test_no_context_accepts_only_core_commands() -> None:
    codes = {d.code for d in validate_workflow_commands(_dag("solver-command"))}
    assert "unknown_workflow_command" in codes


def test_minimal_plugin_does_not_authorize_undeclared_commands() -> None:
    context = driver_context(ToyProvider(), source="test:commands")

    codes = {
        diagnostic.code
        for diagnostic in validate_workflow_commands(
            _dag("another-command"), driver_context=context,
        )
    }

    assert "unknown_workflow_command" in codes


def test_case_scripts_remain_core_owned() -> None:
    context = driver_context(ToyProvider(entrypoint="run-test-case"), source="test:commands")
    assert validate_workflow_commands(_dag("run-test-case"), driver_context=context) == ()
    assert validate_workflow_commands(_dag("./run-test-case"), driver_context=context) == ()


def test_generic_plugin_authorizes_neither_kind_of_command() -> None:
    stack = driver_context(ToyProvider(), source="test:commands").stack
    assert stack.call("get_solver_commands") == frozenset()
    assert stack.call("get_auxiliary_commands") == frozenset()


def test_mpi_wrapped_payload_is_authorized() -> None:
    """An mpirun wrapper must not launder an unauthorized binary."""
    from omnidriver.core.runtime import workflow

    context = driver_context(ToyProvider(), source="test:commands")
    dag = {"steps": [{
        "id": "solve",
        "command": "mpirun",
        "args": ["-np", "4", "definitelyNotAuthorized", "-parallel"],
    }]}
    problems = workflow.validate_workflow_commands(dag, driver_context=context)
    assert any(
        getattr(p, "code", None) == "unauthorized_mpi_payload"
        for p in problems
    ), f"expected an unauthorized_mpi_payload diagnostic, got {problems}"


def test_mpi_wrapped_authorized_solver_is_accepted() -> None:
    from omnidriver.core.runtime import workflow

    context = driver_context(
        ToyProvider(solver_commands={"authorized-solver"}),
        source="test:commands",
    )
    solver = next(iter(context.stack.call("get_solver_commands")))
    dag = {"steps": [{
        "id": "solve",
        "command": "mpirun",
        "args": ["-np", "4", solver, "-parallel"],
    }]}
    problems = workflow.validate_workflow_commands(dag, driver_context=context)
    assert not any(
        getattr(p, "code", None) == "unauthorized_mpi_payload"
        for p in problems
    )


def _with_repository(context, root):
    import dataclasses

    from omnidriver.core.repository import Repository

    return dataclasses.replace(context, repository=Repository(
        root=root, plugin="toy", tutorials=root / "tutorials", source=root / "src", scripts=root / "scripts",
    ))


class _WithUtilities(ToyProvider):
    def get_utilities(self, *, repository) -> dict:
        from omnidriver.core.utility_catalog import Utility

        return {"silent": Utility(name="silent")}


def test_a_utility_the_supplied_repository_builds_is_authorized_whatever_it_writes(tmp_path) -> None:
    context = _with_repository(driver_context(_WithUtilities(), source="test:commands"), tmp_path)
    assert validate_workflow_commands(_dag("silent"), driver_context=context) == ()
    assert context.stack.call("get_auxiliary_commands") == frozenset()


def test_without_a_repository_no_utility_is_authorized() -> None:
    context = driver_context(_WithUtilities(), source="test:commands")
    (refusal,) = validate_workflow_commands(_dag("silent"), driver_context=context)
    assert refusal.code == "unknown_workflow_command"
    assert "no repository script or utility is declared" in refusal.message


_PROBLEM = "broken/utility.manifest: 'description' is required and must be a string"


class _WithAMalformedUtility(ToyProvider):
    def get_utilities(self, *, repository) -> dict:
        from omnidriver.core.utility_catalog import Utility

        return {"silent": Utility(name="silent"), "broken": Utility(name="broken", manifest_problem=_PROBLEM)}


def _malformed_context(tmp_path):
    return _with_repository(driver_context(_WithAMalformedUtility(), source="test:commands"), tmp_path)


def test_a_step_that_runs_a_utility_with_a_malformed_manifest_is_refused_by_name(tmp_path) -> None:
    (refusal,) = validate_workflow_commands(_dag("broken"), driver_context=_malformed_context(tmp_path))
    assert (refusal.code, refusal.field) == ("utility_manifest_malformed", "s")
    assert "'broken'" in refusal.message and _PROBLEM in refusal.message


def test_the_refusal_follows_the_utility_under_an_mpi_launcher(tmp_path) -> None:
    dag = {"steps": [{"id": "s", "command": "mpirun", "args": ["-np", "2", "broken", "-parallel"]}]}
    (refusal,) = validate_workflow_commands(dag, driver_context=_malformed_context(tmp_path))
    assert (refusal.code, refusal.field) == ("utility_manifest_malformed", "s.args")


def test_a_malformed_manifest_refuses_no_other_step(tmp_path) -> None:
    context = _malformed_context(tmp_path)
    assert validate_workflow_commands(_dag("silent"), driver_context=context) == ()
    assert validate_workflow_commands(
        {"steps": [{"id": "s", "command": "mpirun", "args": ["-np", "2", "silent"]}]}, driver_context=context,
    ) == ()


def test_describe_lists_a_utility_with_a_malformed_manifest_and_authorizes_only_the_others(tmp_path) -> None:
    from omnidriver.core.capability_manifest import capability_manifest

    manifest = capability_manifest(_malformed_context(tmp_path))
    assert manifest["utilities"]["broken"]["manifest_problem"] == _PROBLEM
    assert "manifest_problem" not in manifest["utilities"]["silent"]
    assert manifest["allowed_commands"]["utilities"] == ["silent"]
