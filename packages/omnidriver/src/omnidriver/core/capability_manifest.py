from __future__ import annotations

from typing import Any, Iterable

from .runtime.workflow import CORE_NEUTRAL_COMMANDS
from .utility_catalog import NO_REPOSITORY, Utility, repository_utilities


def build_capability_manifest(
    *,
    environment_commands: Iterable[str] = (),
    plugin_commands: Iterable[str] = (),
    utilities: dict[str, Utility] | None = None,
    samplable_fields: dict[str, tuple[str, ...]] | None = None,
    case_script_commands: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Return the driver's accept-surface as a plain JSON-able dict.

    ``environment_commands``, ``plugin_commands``, ``utilities``,
    ``samplable_fields``, and ``case_script_commands`` are supplied by the
    active adapter so Core names neither an environment nor a solver here.
    Together with :data:`CORE_NEUTRAL_COMMANDS` the commands reproduce exactly
    what ``validate_workflow_commands`` accepts for that plugin.
    ``case_script_commands`` defaults to an empty set. Core calls this through
    :func:`capability_manifest`, from the composed stack.

    ``allowed_commands`` names exactly what a workflow DAG step may invoke,
    besides an application the execution environment has installed, and
    ``utilities`` describes each utility of the supplied repository (``None``
    when no repository was supplied, which ``utilities_note`` says), one whose
    manifest is malformed with its ``manifest_problem`` and not among the
    allowed commands;
    ``samplable_fields`` names the fields a function object may sample for the
    resolved model, split by region (the stack's ``get_samplable_fields``). A
    caller with nothing resolved passes ``None`` and gets
    an empty field set rather than this function raising.
    """

    fields = samplable_fields or {}

    return {
        "allowed_commands": {
            "core": sorted(CORE_NEUTRAL_COMMANDS),
            "environment": sorted(environment_commands),
            "plugin": sorted(plugin_commands),
            "case_scripts": sorted(case_script_commands),
            "utilities": sorted(name for name, utility in (utilities or {}).items() if not utility.manifest_problem),
        },
        "utilities": {name: utility.to_json() for name, utility in sorted((utilities or {}).items())},
        **({} if utilities is not None else {"utilities_note": NO_REPOSITORY}),
        "samplable_fields": {
            **{region: sorted(names) for region, names in fields.items()},
            "note": (
                "These are field names the active adapter reports as sampleable "
                "for the resolved model."
            ),
        },
    }


def capability_manifest(driver_context) -> dict[str, Any]:
    """The stack's accept-surface. Rebuilt on every call, so no caller shares
    another's dict."""
    from .runtime_records import case_runtime_conventions

    stack = driver_context.stack
    conventions = case_runtime_conventions(driver_context)
    return build_capability_manifest(
        environment_commands=stack.call("get_environment_commands"),
        # Both kinds of authorized command; the solver/auxiliary split only
        # governs which may be credited with a run's artifacts.
        plugin_commands=stack.call("get_solver_commands") | stack.call("get_auxiliary_commands"),
        utilities=repository_utilities(driver_context) if getattr(driver_context, "repository", None) is not None else None,
        # No case is resolved here, so only the model-independent fields.
        samplable_fields={k: tuple(v) for k, v in stack.call("get_samplable_fields", {}).items()},
        case_script_commands=frozenset(conventions.case_script_commands) | frozenset(conventions.case_entrypoints),
    )
