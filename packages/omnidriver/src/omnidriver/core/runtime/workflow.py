from __future__ import annotations

import shlex
from dataclasses import asdict, dataclass, field, replace
from pathlib import PurePath
from typing import Any, Iterable, Mapping

from .artifacts import DRIVER_PRODUCED_BY
from . import mpi
from .models import DataArtifact
from omnidriver.core.plugin_profile import entrypoint_relpaths
from omnidriver.core.scripts import find_script
from omnidriver.core.utility_catalog import repository_utilities


STEP_STATUS_VALUES = ("pending", "running", "completed", "failed", "skipped")


# Core-only process commands, always allowed and resolved via PATH. Solver
# and environment commands arrive through the stack's command members;
# core must not name either kind here.
CORE_NEUTRAL_COMMANDS = frozenset(
    {
        "mpirun",
        "mpiexec",
        "orterun",
    }
)


def case_script_commands(driver_context: Any | None) -> frozenset[str]:
    """Bare command names that may resolve to a case-LOCAL executable, for
    the active plugin.

    Comes from the plugin's own static profile, never from an agent-authored
    ``RunDocument`` or case-folder content -- the two things this module's
    trust boundary distrusts. With no context the set is empty.
    """
    if driver_context is None:
        return frozenset()
    from ..runtime_records import case_runtime_conventions

    conventions = case_runtime_conventions(driver_context)
    return frozenset(conventions.case_script_commands) | frozenset(
        entrypoint_relpaths(driver_context)
    )


@dataclass(frozen=True)
class WorkflowDiagnostic:
    level: str
    code: str
    message: str
    field: str = ""


@dataclass(frozen=True)
class WorkflowStep:
    id: str
    command: str
    args: tuple[str, ...] = ()
    cwd: str = "."
    depends_on: tuple[str, ...] = ()
    produces: tuple[str, ...] = ()
    consumes: tuple[str, ...] = ()
    timeout_s: int | None = None
    retry_policy: dict[str, Any] = field(default_factory=dict)
    command_display: str = ""

    def to_json(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["args"] = list(self.args)
        payload["depends_on"] = list(self.depends_on)
        payload["produces"] = list(self.produces)
        payload["consumes"] = list(self.consumes)
        if payload["timeout_s"] is None:
            payload.pop("timeout_s")
        return payload


def _string_list(value: Any, *, field_name: str) -> tuple[tuple[str, ...], WorkflowDiagnostic | None]:
    if value is None:
        return (), None
    if not isinstance(value, list):
        return (), WorkflowDiagnostic(
            level="error",
            code="invalid_workflow_field",
            message=f"Workflow field {field_name!r} must be a list of strings.",
            field=field_name,
        )
    strings: list[str] = []
    for item in value:
        if not isinstance(item, str):
            return (), WorkflowDiagnostic(
                level="error",
                code="invalid_workflow_field",
                message=f"Workflow field {field_name!r} must be a list of strings.",
                field=field_name,
            )
        strings.append(item)
    return tuple(strings), None


def _command_parts(raw_command: Any) -> tuple[str, tuple[str, ...], str, WorkflowDiagnostic | None]:
    if isinstance(raw_command, str):
        try:
            parts = shlex.split(raw_command)
        except ValueError as exc:
            return "", (), raw_command, WorkflowDiagnostic(
                level="error",
                code="invalid_workflow_command",
                message=str(exc),
                field="command",
            )
        if not parts:
            return "", (), raw_command, WorkflowDiagnostic(
                level="error",
                code="workflow_step_without_command",
                message="Workflow step has an empty command.",
                field="command",
            )
        return parts[0], tuple(parts[1:]), raw_command, None
    if isinstance(raw_command, list) and raw_command and all(isinstance(item, str) for item in raw_command):
        return raw_command[0], tuple(raw_command[1:]), shlex.join(raw_command), None
    return "", (), "", WorkflowDiagnostic(
        level="error",
        code="invalid_workflow_command",
        message="Workflow command must be a string or non-empty argv list.",
        field="command",
    )


def _cwd_is_case_relative(cwd: str) -> bool:
    path = PurePath(cwd)
    return not path.is_absolute() and ".." not in path.parts


def normalize_workflow_dag(
    raw_dag: dict[str, Any] | None,
    *,
    expected_artifacts: Iterable[DataArtifact] = (),
    driver_context: Any,
) -> tuple[dict[str, Any] | None, tuple[WorkflowDiagnostic, ...]]:
    """Return an executable-shaped workflow DAG without executing it.

    Existing specs still author the compact form, for example
    ``{"command": "postProcess -func points"}``. Strict planning uses this
    normalizer to expose a stable argv-like contract for a future step runner.

    ``driver_context`` is required, not defaulted: it selects which steps may
    be credited with unclaimed expected artifacts. A forgotten kwarg would
    silently change the returned document (artifacts attached to a different
    step, or to none) with no diagnostic, so the caller must pass it — ``None``
    is still accepted, and means "no plugin solver is authorized".
    """
    if raw_dag is None:
        return None, (
            WorkflowDiagnostic(
                level="error",
                code="missing_workflow_dag",
                message=(
                    "Strict planning requires a workflow_dag with steps. A case "
                    "folder needs an executable entrypoint declared by its adapter."
                ),
                field="workflow_dag",
            ),
        )
    raw_steps = raw_dag.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        return None, (
            WorkflowDiagnostic(
                level="error",
                code="missing_workflow_steps",
                message="Strict planning requires workflow_dag.steps to be a non-empty list.",
                field="workflow_dag.steps",
            ),
        )

    diagnostics: list[WorkflowDiagnostic] = []
    steps: list[WorkflowStep] = []
    seen_ids: set[str] = set()
    claimed_artifacts: set[str] = set()
    expected_artifacts = tuple(expected_artifacts)
    artifact_ids = tuple(artifact.artifact_id for artifact in expected_artifacts)

    for index, raw_step in enumerate(raw_steps):
        if not isinstance(raw_step, dict):
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="invalid_workflow_step",
                message="Workflow step must be an object.",
                field=f"workflow_dag.steps[{index}]",
            ))
            continue

        step_id = str(raw_step.get("id", "")).strip()
        if not step_id:
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="workflow_step_without_id",
                message="Workflow step id must be a non-empty string.",
                field=f"workflow_dag.steps[{index}].id",
            ))
            step_id = f"step-{index + 1}"
        if step_id in seen_ids:
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="duplicate_workflow_step_id",
                message=f"Workflow step id {step_id!r} is duplicated.",
                field=f"workflow_dag.steps[{index}].id",
            ))
        seen_ids.add(step_id)

        command, parsed_args, command_display, command_error = _command_parts(raw_step.get("command"))
        if command_error is not None:
            diagnostics.append(command_error)

        explicit_args, args_error = _string_list(raw_step.get("args"), field_name="args")
        if args_error is not None:
            diagnostics.append(args_error)
        depends_on, depends_error = _string_list(raw_step.get("depends_on"), field_name="depends_on")
        if depends_error is not None:
            diagnostics.append(depends_error)
        produces, produces_error = _string_list(raw_step.get("produces"), field_name="produces")
        if produces_error is not None:
            diagnostics.append(produces_error)
        consumes, consumes_error = _string_list(raw_step.get("consumes"), field_name="consumes")
        if consumes_error is not None:
            diagnostics.append(consumes_error)

        if produces:
            claimed_artifacts.update(produces)

        retry_policy = raw_step.get("retry_policy", {})
        if not isinstance(retry_policy, dict):
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="invalid_workflow_field",
                message="Workflow field 'retry_policy' must be an object.",
                field="retry_policy",
            ))
            retry_policy = {}
        else:
            retry_policy = dict(retry_policy)
            max_attempts = retry_policy.get("max_attempts")
            if max_attempts is not None and (
                isinstance(max_attempts, bool)
                or not isinstance(max_attempts, int)
                or max_attempts < 1
            ):
                diagnostics.append(WorkflowDiagnostic(
                    level="error",
                    code="invalid_workflow_field",
                    message="Workflow field 'retry_policy.max_attempts' must be an integer >= 1.",
                    field="retry_policy.max_attempts",
                ))
                del retry_policy["max_attempts"]
            backoff_seconds = retry_policy.get("backoff_seconds")
            if backoff_seconds is not None and (
                isinstance(backoff_seconds, bool)
                or not isinstance(backoff_seconds, (int, float))
                or backoff_seconds < 0
            ):
                diagnostics.append(WorkflowDiagnostic(
                    level="error",
                    code="invalid_workflow_field",
                    message="Workflow field 'retry_policy.backoff_seconds' must be a number >= 0.",
                    field="retry_policy.backoff_seconds",
                ))
                del retry_policy["backoff_seconds"]
            safe_to_retry = retry_policy.get("safe_to_retry")
            if safe_to_retry is not None and not isinstance(safe_to_retry, bool):
                diagnostics.append(WorkflowDiagnostic(
                    level="error",
                    code="invalid_workflow_field",
                    message="Workflow field 'retry_policy.safe_to_retry' must be a boolean.",
                    field="retry_policy.safe_to_retry",
                ))
                del retry_policy["safe_to_retry"]
            if retry_policy.get("max_attempts", 1) > 1 and safe_to_retry is not True:
                diagnostics.append(WorkflowDiagnostic(
                    level="error",
                    code="unsafe_retry_policy",
                    message=(
                        "Workflow retries require retry_policy.safe_to_retry: true "
                        "on the affected step."
                    ),
                    field="retry_policy.safe_to_retry",
                ))

        timeout_s = raw_step.get("timeout_s")
        if timeout_s is not None and (
            isinstance(timeout_s, bool)
            or not isinstance(timeout_s, int)
            or timeout_s <= 0
        ):
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="invalid_workflow_field",
                message="Workflow field 'timeout_s' must be a positive integer.",
                field="timeout_s",
            ))
            timeout_s = None

        cwd = raw_step.get("cwd", ".")
        if not isinstance(cwd, str) or not cwd:
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="invalid_workflow_field",
                message="Workflow field 'cwd' must be a non-empty string.",
                field="cwd",
            ))
            cwd = "."
        elif not _cwd_is_case_relative(cwd):
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="workflow_cwd_not_case_relative",
                message="Workflow field 'cwd' must stay inside the case directory.",
                field="cwd",
            ))

        steps.append(WorkflowStep(
            id=step_id,
            command=command,
            args=parsed_args + explicit_args,
            cwd=cwd,
            depends_on=depends_on,
            produces=produces,
            consumes=consumes,
            timeout_s=timeout_s,
            retry_policy=retry_policy,
            command_display=command_display or command,
        ))

    known_ids = {step.id for step in steps}
    dependencies_by_id = {step.id: step.depends_on for step in steps}
    for step in steps:
        for dependency in step.depends_on:
            if dependency == step.id:
                diagnostics.append(WorkflowDiagnostic(
                    level="error",
                    code="workflow_step_self_dependency",
                    message=f"Workflow step {step.id!r} depends on itself.",
                    field=step.id,
                ))
            elif dependency not in known_ids:
                diagnostics.append(WorkflowDiagnostic(
                    level="error",
                    code="unknown_workflow_dependency",
                    message=f"Workflow step {step.id!r} depends on unknown step {dependency!r}.",
                    field=step.id,
                ))

    visited: set[str] = set()
    visiting: set[str] = set()
    cycle_reported = False

    def visit(step_id: str) -> None:
        nonlocal cycle_reported
        if step_id in visited:
            return
        if step_id in visiting:
            if not cycle_reported:
                diagnostics.append(WorkflowDiagnostic(
                    level="error",
                    code="workflow_dependency_cycle",
                    message="Workflow dependencies must form an acyclic graph.",
                    field=step_id,
                ))
                cycle_reported = True
            return
        visiting.add(step_id)
        for dependency in dependencies_by_id.get(step_id, ()):
            if dependency in dependencies_by_id:
                visit(dependency)
        visiting.remove(step_id)
        visited.add(step_id)

    for step in steps:
        visit(step.id)

    steps = _credit_utility_outputs(steps, expected_artifacts, claimed_artifacts, driver_context)
    unclaimed_artifacts = tuple(artifact_id for artifact_id in artifact_ids if artifact_id not in claimed_artifacts)
    if unclaimed_artifacts:
        # Only run-style steps may be credited with producing artifacts: the
        # case run script plus whatever solver binaries the context
        # authorizes -- solver_commands() only, not the full authorized set:
        # auxiliary_commands() are post-processing, and crediting one would
        # make a silent solver fail the wrong step. The entrypoint is
        # resolved from the plugin's declared role (as registry.py also
        # does), not a literal, so a differently-named entrypoint still lands
        # in the producer set.
        producer_commands = set(entrypoint_relpaths(driver_context))
        if driver_context is not None:
            producer_commands |= (
                driver_context.stack.call("get_solver_commands")
            )
        artifact_producer_steps = [
            step for step in steps if step.command in producer_commands
        ]
        if artifact_producer_steps:
            target_id = artifact_producer_steps[-1].id
            steps = [
                (
                    WorkflowStep(
                        id=step.id,
                        command=step.command,
                        args=step.args,
                        cwd=step.cwd,
                        depends_on=step.depends_on,
                        produces=tuple(dict.fromkeys((*step.produces, *unclaimed_artifacts))),
                        consumes=step.consumes,
                        timeout_s=step.timeout_s,
                        retry_policy=step.retry_policy,
                        command_display=step.command_display,
                    )
                    if step.id == target_id else step
                )
                for step in steps
            ]

    return {
        "schema_version": "1",
        "step_status_values": list(STEP_STATUS_VALUES),
        "steps": [step.to_json() for step in steps],
    }, tuple(diagnostics)


def _credit_utility_outputs(
    steps: list[WorkflowStep], artifacts: tuple[DataArtifact, ...], claimed: set[str], driver_context: Any,
) -> list[WorkflowStep]:
    """Each step running a repository utility takes the unclaimed outputs predicted for it (``produced_by`` names the
    utility), so they are not credited to the last solver step, which never writes them. A solver the repository
    builds keeps the solver steps' rule."""
    utilities = set(repository_utilities(driver_context))
    if utilities:
        utilities -= driver_context.stack.call("get_solver_commands")
    outputs: dict[str, list[str]] = {}
    for artifact in artifacts:
        if artifact.produced_by in utilities and artifact.artifact_id not in claimed:
            outputs.setdefault(artifact.produced_by, []).append(artifact.artifact_id)
    for command in {step.command for step in steps} & set(outputs):
        claimed.update(outputs[command])
    return [
        replace(step, produces=tuple(dict.fromkeys((*step.produces, *outputs[step.command]))))
        if step.command in outputs else step
        for step in steps
    ]


def workflow_output_artifacts(
    artifacts: Iterable[DataArtifact],
) -> tuple[DataArtifact, ...]:
    """Return artifacts whose existence is a responsibility of a workflow step.

    ``expectedArtifacts`` also records omnidriver's own state and log files.
    Those files are created by the executor around a step transition, rather
    than by the solver command itself, so assigning them to a normalized step
    would make the solver incorrectly responsible for driver bookkeeping.
    """
    return tuple(
        artifact for artifact in artifacts
        if artifact.produced_by != DRIVER_PRODUCED_BY
    )


def _is_authorized(command: str, driver_context: Any, env: Mapping[str, str] | None) -> bool:
    """The one rule for a bare command, applied to a step's command and to the program an MPI launcher wraps."""
    return _is_declared(command, driver_context, env) or find_script(command, driver_context) is not None


def _is_declared(command: str, driver_context: Any, env: Mapping[str, str] | None) -> bool:
    """Whether the command is a core, case-script, plugin, utility or environment command (not a repository script)."""
    if command in CORE_NEUTRAL_COMMANDS or command in case_script_commands(driver_context):
        return True
    if driver_context is None:
        return False
    stack = driver_context.stack
    # Both kinds of plugin command may run; the solver/auxiliary split
    # matters only to the artifact-producer heuristic in normalize_workflow_dag.
    if command in (
        stack.call("get_environment_commands")
        | stack.call("get_solver_commands")
        | stack.call("get_auxiliary_commands")
    ):
        return True
    if command in repository_utilities(driver_context):
        return True
    return env is not None and bool(stack.call("is_installed_environment_command", command, env=env))


def _malformed_utility_refusal(command: str, driver_context: Any, *, step_id: str, where: str) -> WorkflowDiagnostic | None:
    """Refuses ``command`` when it is a utility of the supplied repository whose manifest could not be read: the
    program is listed but described from its source alone, and no step may run it."""
    utility = repository_utilities(driver_context).get(command)
    if utility is None or not utility.manifest_problem:
        return None
    return WorkflowDiagnostic(
        level="error",
        code="utility_manifest_malformed",
        message=(
            f"step {step_id or '<unknown>'!r} runs the repository utility {command!r}, whose manifest is malformed: "
            f"{utility.manifest_problem}"
        ),
        field=where,
    )


def validate_workflow_commands(
    workflow_dag: dict[str, Any] | None,
    *,
    driver_context: Any = None,
    env: Mapping[str, str] | None = None,
) -> tuple[WorkflowDiagnostic, ...]:
    """Reject DAG steps whose command is not on the allowlist.

    See :func:`_is_authorized` for what "authorized" means; without a
    ``driver_context`` only core-neutral commands and case scripts qualify.
    ``env`` is the execution environment an installed application is looked
    up in; without one, no installed application is authorized.
    An explicit path form (``command`` containing ``/``) is allowed only as
    ``./<name>`` for an adapter-declared case script, keeping parity with
    ``_resolve_command`` while refusing an arbitrary ``./script`` or
    absolute path. This is the one owner of the command allowlist; both
    ``strict_plan`` and the run-document adapter call it so neither can
    drift. Runs on the *normalized* DAG (bare executable, args split out).
    """
    case_scripts = case_script_commands(driver_context)

    diagnostics: list[WorkflowDiagnostic] = []
    for step in (workflow_dag or {}).get("steps", ()):
        command = step.get("command", "")
        step_id = str(step.get("id", ""))
        if not command:
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="workflow_step_without_command",
                message=f"Workflow step {step_id or '<unknown>'!r} has no command.",
                field=step_id,
            ))
            continue
        if "/" in command:
            # Explicit path form. Only ``./<case-script>`` or a script below
            # the repository's scripts folder is permitted (gate parity with
            # _resolve_command); an arbitrary ``./script`` or any absolute
            # path is refused so it cannot bypass the allowlist.
            if (command.startswith("./") and command[2:] in case_scripts) or find_script(command, driver_context):
                continue
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="unknown_workflow_command",
                message=(
                    f"Workflow command {command!r} is an explicit path; only "
                    "adapter-declared case scripts may be given as a path."
                ),
                field=step_id,
            ))
            continue
        if find_script(command, driver_context) is not None and _is_declared(command, driver_context, env):
            diagnostics.append(WorkflowDiagnostic(
                level="error",
                code="ambiguous_workflow_command",
                message=(
                    f"Workflow command {command!r} names a script of the repository's scripts folder and also "
                    "a core, case-script, plugin, utility or installed command; rename the script"
                ),
                field=step_id,
            ))
            continue
        if _is_authorized(command, driver_context, env):
            refusal = _malformed_utility_refusal(command, driver_context, step_id=step_id, where=step_id)
            payload = mpi.program(step.get("args", ()) or ()) if command in mpi.LAUNCHERS else None
            if refusal is None and payload is not None:
                payload_at = f"{step_id}.args" if step_id else "args"
                if _is_authorized(payload, driver_context, env):
                    refusal = _malformed_utility_refusal(payload, driver_context, step_id=step_id, where=payload_at)
                else:
                    refusal = WorkflowDiagnostic(
                        level="error",
                        code="unauthorized_mpi_payload",
                        message=(
                            f"step {step_id or '<unknown>'!r} runs {payload!r} under "
                            "an MPI launcher, and that program is not in this "
                            "plugin's authorized command set"
                        ),
                        field=payload_at,
                    )
            if refusal is not None:
                diagnostics.append(refusal)
            continue
        diagnostics.append(WorkflowDiagnostic(
            level="error",
            code="unknown_workflow_command",
            message=(
                f"Workflow command {command!r} is not a declared core, environment, "
                "plugin, case-script, repository-script, or repository-utility command, "
                "nor an installed application."
                + (
                    "" if getattr(driver_context, "repository", None) is not None else
                    " No repository was supplied, so no repository script or utility is declared; "
                    "if it is one, pass --repo <repository>."
                )
            ),
            field=step_id,
        ))
    return tuple(diagnostics)
