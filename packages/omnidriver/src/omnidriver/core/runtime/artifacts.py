"""Predict the data artifacts a tutorial run will (or did) produce; never raises.

Composes the adapter's artifact declarations with any static ``spec.metadata['expected_artifacts']``."""
from __future__ import annotations

#: produced_by for files the executor itself writes, not the solver command.
DRIVER_PRODUCED_BY = "omnidriver"

from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable

from .models import DataArtifact, TutorialSpec

if TYPE_CHECKING:
    from ..plugin_interface import DriverContext


def _predict_from_workflow_utilities(
    spec: TutorialSpec,
    driver_context: "DriverContext",
    declared: tuple[DataArtifact, ...],
) -> tuple[DataArtifact, ...]:
    """Each output a repository utility's description names that no ``declared`` artifact does, for each workflow step
    running that utility. It has no format, so no value reader, and is optional: what a step must write is what the
    step declares."""
    from ..tutorial_records import PLAIN_FILE_FORMAT
    from ..utility_catalog import repository_utilities

    steps = ((spec.metadata or {}).get("workflow_dag") or {}).get("steps", ())
    utilities = repository_utilities(driver_context) if steps else {}
    paths = {artifact.path_pattern for artifact in declared}
    derived: dict[str, DataArtifact] = {}
    for step in steps:
        utility = utilities.get(step.get("command"))
        for index, pattern in enumerate(utility.outputs if utility is not None else ()):
            if pattern not in paths:
                derived.setdefault(f"utility.{utility.name}.{index}", DataArtifact(
                    artifact_id=f"utility.{utility.name}.{index}",
                    path_pattern=pattern,
                    format=PLAIN_FILE_FORMAT,
                    description=f"{utility.name} writes it, by its description",
                    produced_by=utility.name,
                    optional=True,
                    instance_indexed="{instance}" in pattern,
                ))
    return tuple(derived.values())


def _merge_static_override(
    derived: tuple[DataArtifact, ...],
    static: Iterable[DataArtifact],
) -> tuple[DataArtifact, ...]:
    by_id: dict[str, DataArtifact] = {a.artifact_id: a for a in derived}
    for override in static:
        by_id[override.artifact_id] = override
    return tuple(by_id.values())


def _output_dir_prefix(spec: TutorialSpec) -> str:
    """The output directory as a case-relative POSIX prefix; empty when it escapes the case root."""
    try:
        return Path(spec.metadata["output_dir"]).relative_to(Path(spec.case_root)).as_posix()
    except (ValueError, KeyError):
        return ""


def _core_artifacts(spec: TutorialSpec) -> tuple[DataArtifact, ...]:
    """Artifacts the driver itself writes for every run."""
    prefix = _output_dir_prefix(spec)
    if not prefix:
        return ()
    return (
        DataArtifact(
            artifact_id="core.workflow_state",
            path_pattern=f"{prefix}/workflow_state.json",
            format="json_summary",
            description="Persistent state of the normalized omnidriver workflow.",
            produced_by=DRIVER_PRODUCED_BY,
        ),
        DataArtifact(
            artifact_id="core.workflow_logs",
            path_pattern=f"{prefix}/workflow_logs",
            format="log",
            description="Per-step stdout and stderr logs written by omnidriver.",
            produced_by=DRIVER_PRODUCED_BY,
            optional=True,
        ),
    )


def predict_data_artifacts(
    case_root: Path,
    spec: TutorialSpec,
    *,
    driver_context: "DriverContext",
) -> tuple[DataArtifact, ...]:
    """Return the artifacts ``case_root`` will (or does) produce.

    Composes adapter-derived artifacts with any static
    ``spec.metadata['expected_artifacts']`` override. Never raises;
    returns ``()`` when nothing can be derived.
    """
    static_override = spec.metadata.get("expected_artifacts", ()) if spec.metadata else ()
    static_tuple = tuple(static_override)

    plugin_derived = driver_context.stack.call("predict_data_artifacts", case_root, spec)
    utility_derived = _predict_from_workflow_utilities(spec, driver_context, plugin_derived + static_tuple)
    derived = _core_artifacts(spec) + plugin_derived + utility_derived
    return _merge_static_override(derived, static_tuple)
