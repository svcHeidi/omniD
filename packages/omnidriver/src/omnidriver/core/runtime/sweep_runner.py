from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Iterator, Mapping, Sequence

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.environment_connection import load_environment
from omnidriver.core.plugin_profile import is_replica_directory_name, replica_directory_globs
from omnidriver.core.specs.paths import refuse_inside_cases_root
from omnidriver.core.strict_planning import _strict_plan_for_spec, write_run_document
from omnidriver.core.sweep.sweep_derivation_catalog import get_derivation
from omnidriver.core.sweep.sweep_expansion import SweepValidationError, check_case_count_cap, expand_sweep
from omnidriver.core.tutorial_records import TutorialRecordError, case_folder_record, lookup_record, sort_study_name
from ..refusal import caught_code, failure
from .failure_context import why_a_child_stopped
from .fresh import ensure_fresh_output_dir
from .attempt_lease import acquire_case_staging_lease
from .case_records import CASE_RECORD_FILENAME, sweep_case_record, workflow_status, write_case_record
from .repository_staging import copy_repository_scripts, staged_case_path
from .record_execution import (
    commit_and_build_record_spec,
    record_case_members,
    _reserved_study_names,
    _serialize_sourced_patch,
)
from .run_command import omnidriver_run_command
from .run_document_exec import RUN_DOCUMENT_FILENAME, _allowed_runs_root
from .workflow_orchestrator import STATE_FILENAME
from .process_control import run_child
from .workflow_runner import utc_now
from .sweep_manifest import (
    SWEEP_MANIFEST_FILENAME,
    CaseManifestEntry,
    SweepManifest,
    compute_spec_hash,
    compute_override_hash,
    write_manifest,
    read_manifest,
)

if TYPE_CHECKING:
    from ..plugin_interface import DriverContext


#: What a child ``run --run-document`` says about why it did not complete.
_CHILD_FAILURE_KEYS = ("code", "error", "refusals", "blocking_reason", "diagnostics", "environment_diagnostics", "failure_context")
#: What of a failed step the manifest keeps: where it failed and why, and the logs' paths, never their text.
_MANIFEST_FAILURE_CONTEXT_KEYS = ("step_id", "attempt", "exit_code", "diagnostics", "stdout_log", "stderr_log")


def _child_payload(stdout: str) -> dict[str, Any]:
    """The JSON a child ``run --run-document`` printed, or ``{}`` when it printed none."""
    try:
        payload = json.loads(stdout)
    except (TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _child_failure(
    result: subprocess.CompletedProcess[str], payload: Mapping[str, Any], *, redaction_patterns: Iterable[str],
) -> dict[str, Any]:
    """The reasons a child reported, whole; a child that failed without a report gets its output's tail, redacted."""
    failure = {key: payload[key] for key in _CHILD_FAILURE_KEYS if key in payload}
    if not failure and result.returncode != 0:
        tail = why_a_child_stopped(result.stdout, result.stderr, redaction_patterns)
        failure["code"] = "run_without_report"
        failure["error"] = f"the run exited {result.returncode} without a report" + (f"; {tail}" if tail else "")
    return failure


def _manifest_failure(failure: Mapping[str, Any]) -> dict[str, Any]:
    """``failure`` for the manifest: its failure context cut to the diagnostics and the log paths."""
    context = failure.get("failure_context")
    if not isinstance(context, dict):
        return dict(failure)
    return {**failure, "failure_context": {k: context[k] for k in _MANIFEST_FAILURE_CONTEXT_KEYS if k in context}}


def _case_failure(exc: BaseException | None, **fields: Any) -> dict[str, Any]:
    """Why a case failed, in the refusal shape less its ``status``: the case summary states that."""
    return {key: value for key, value in failure(exc, **fields).items() if key != "status"}


class SweepStopped(SystemExit):
    """A signal ended a sweep-run; ``report`` is the sweep's JSON report up to that point."""

    def __init__(self, code: int, report: dict[str, Any]) -> None:
        super().__init__(code)
        self.report = report


def _load_spec(spec_path: str | Path) -> dict[str, Any]:
    return json.loads(Path(spec_path).read_text())


#: `entry`/`cases_root`/`case` name what is swept in `base`, not case
#: content, so they are stripped before a record's study values are resolved.
_RECORD_NON_STUDY_BASE_KEYS: frozenset[str] = frozenset({"entry", "cases_root", "case"})


def _sweep_record(
    sweep_spec: dict[str, Any], *, driver_context: "DriverContext",
) -> tuple[Any, Path, bool, dict[str, Any] | None]:
    """The ``(record, cases_root, is_case_folder, case_resolution)`` named by ``base``: a record (``entry`` and
    ``cases_root``, both required: a record has no ambient cases root; its case resolved under the root) or a case
    folder (``case``, run as ``--case`` runs it).
    A relative ``cases_root`` or ``case`` is read against the root of the repository the stack was selected
    with (``--repo``), and refused by name when there is none."""
    base = sweep_spec.get("base", {})
    entry = base.get("entry")
    if "case" in base:
        if entry is not None or "cases_root" in base:
            raise TutorialRecordError(
                "sweep.json's 'base' names a case folder ('case') and a record ('entry', 'cases_root'); "
                "a sweep is over one of them"
            )
        case = Path(base["case"])
        if not case.is_absolute():
            if driver_context.repository is None:
                raise TutorialRecordError(
                    f"sweep.json's 'case' {base['case']!r} is relative, and a relative path is read against "
                    "the root of the repository given with --repo; pass --repo, or write an absolute path"
                )
            case = driver_context.repository.root / case
        record, cases_root = case_folder_record(case, driver_context=driver_context)
        return record, cases_root, True, None
    if entry is None:
        raise TutorialRecordError(
            "sweep.json's 'base' must name the tutorial record to sweep as 'entry', or a case folder as 'case'"
        )
    record = lookup_record(entry, driver_context=driver_context)
    cases_root_value = base.get("cases_root")
    if cases_root_value is None:
        raise TutorialRecordError(
            f"tutorial record {entry!r} cannot be swept: sweep.json's "
            "'base' must supply 'cases_root' naming where its native "
            "case lives (there is no ambient cases root to discover)"
        )
    cases_root = Path(cases_root_value)
    if not cases_root.is_absolute():
        repository = driver_context.repository
        if repository is None:
            raise TutorialRecordError(
                f"tutorial record {entry!r} cannot be swept: sweep.json's 'cases_root' {cases_root_value!r} "
                "is relative, and a relative path is read against the root of the repository given with "
                "--repo; pass --repo, or write an absolute path"
            )
        cases_root = repository.root / cases_root
    record, case_resolution = resolve_record_case(record, cases_root, driver_context=driver_context)
    return record, cases_root, False, case_resolution


def _staged_case_root(
    record: Any, cases_root: Path, case_dir: Path, *, case_folder: bool, driver_context: "DriverContext",
) -> Path:
    """Where one sweep case is staged: ``case_dir`` for a record; for a case folder, as ``--case`` stages one
    (its repository-relative depth under ``case_dir``, beside a copy of the repository's scripts)."""
    if not case_folder:
        return case_dir
    native_case = cases_root / record.native_case_relpath
    copy_repository_scripts(driver_context.repository, native_case, staging_root=case_dir)
    return staged_case_path(native_case, driver_context.repository, staging_root=case_dir, flat=case_dir)


def _record_case_study_by_source(
    *, base: dict[str, Any], resolved_axis_values: dict[str, Any],
    cli_study: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Study values by source; ``cli_study`` stays apart from ``base`` so a disagreement is refused, not merged."""
    stripped_base = {
        key: value for key, value in base.items()
        if key not in _RECORD_NON_STUDY_BASE_KEYS
    }
    return {"base": stripped_base, "sweep": dict(resolved_axis_values), "cli": dict(cli_study or {})}


def _validate_record_sweep_upfront(
    record: Any, sweep_spec: dict[str, Any], *, driver_context: "DriverContext",
) -> None:
    """Refuse a missing member or a bad study name once for the whole sweep, before any case is staged."""
    record_case_members(record, driver_context)

    reserved = _reserved_study_names(record)
    base = sweep_spec.get("base", {})
    sweep_section = sweep_spec.get("sweep", {})
    independent = sweep_section.get("independent", {}) if isinstance(sweep_section, dict) else {}
    dependent = sweep_section.get("dependent", []) if isinstance(sweep_section, dict) else []
    names = set(base) | set(independent)
    names.update(
        item["name"] for item in dependent
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    )
    names -= reserved
    names -= _RECORD_NON_STUDY_BASE_KEYS
    for name in names:
        sort_study_name(name, axes=record.axes)


def _record_sweep_plan(
    record: Any, cases_root: Path, sweep_spec: dict[str, Any], *,
    output_dir: Path, case_folder: bool = False, cli_study: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str | Path] | None = None,
    environment_source: str | None = None,
    case_resolution: Mapping[str, Any] | None = None,
    driver_context: "DriverContext",
) -> dict[str, Any]:
    _validate_record_sweep_upfront(record, sweep_spec, driver_context=driver_context)
    resolved_cases = expand_sweep(sweep_spec, get_derivation=get_derivation)
    base = sweep_spec.get("base", {})
    case_reports: list[dict[str, Any]] = []
    for case in resolved_cases:
        study_by_source = _record_case_study_by_source(
            base=base, resolved_axis_values=case.resolved_axis_values, cli_study=cli_study,
        )
        try:
            staged_case_root = _staged_case_root(
                record, cases_root, output_dir / "cases" / case.case_id,
                case_folder=case_folder, driver_context=driver_context,
            )
            commit_result, spec = commit_and_build_record_spec(
                record, case_id=case.case_id, cases_root=cases_root,
                staged_case_root=staged_case_root, study_by_source=study_by_source,
                driver_context=driver_context, inputs=inputs, case_resolution=case_resolution,
            )
            report = _strict_plan_for_spec(
                record.name, spec, environment_source=environment_source, driver_context=driver_context,
            )
            run_document_path = write_run_document(report)
        except Exception as exc:
            # One bad case costs one case, not the whole command.
            case_reports.append(failure(
                exc, code=caught_code(exc), error=f"{type(exc).__name__}: {exc}",
                case_id=case.case_id, resolved_axis_values=case.resolved_axis_values,
            ))
            continue
        case_reports.append({
            "case_id": case.case_id,
            "resolved_axis_values": case.resolved_axis_values,
            "status": report.status,
            **({} if report.code is None else {"code": report.code}),
            "plan": report.to_json(),
            "run_document_path": str(run_document_path),
            "record_commit_status": commit_result.status,
            # A patch that already matched the case is real information
            # about this case -- persisted here, not discarded.
            "unchanged_patches": [
                _serialize_sourced_patch(sourced, status="unchanged")
                for sourced in commit_result.unchanged
            ],
        })
    return {"case_count": len(resolved_cases), "cases": case_reports}


def _record_sweep_run(
    record: Any, cases_root: Path, sweep_spec: dict[str, Any], resolved_cases: Sequence[Any], *,
    output_dir: Path, case_timeout_s: float | None, case_folder: bool = False,
    cli_study: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str | Path] | None = None,
    environment_source: str | None = None,
    case_resolution: Mapping[str, Any] | None = None,
    driver_context: "DriverContext",
) -> dict[str, Any]:
    """Plan and run every case of a record sweep fresh and in sequence, writing a manifest; no resume or skip."""
    execution_environment = load_environment(driver_context, environment_source)
    output_dir.mkdir(parents=True, exist_ok=True)
    base = sweep_spec.get("base", {})

    manifest_path = output_dir / SWEEP_MANIFEST_FILENAME
    manifest = SweepManifest(
        schema_version="1.0", sweep_spec_hash=compute_spec_hash(sweep_spec),
        created_at=utc_now(), updated_at=utc_now(), cases=[],
        base_study={key: value for key, value in base.items() if key not in _RECORD_NON_STUDY_BASE_KEYS},
        cli_study=dict(cli_study or {}),
    )

    completed_count = 0
    failed_count = 0
    case_summaries: list[dict[str, Any]] = []

    def sweep_report() -> dict[str, Any]:
        return {
            "case_count": len(resolved_cases),
            "completed_count": completed_count,
            "failed_count": failed_count,
            "skipped_count": len(resolved_cases) - len(case_summaries),
            "cases": case_summaries,
        }

    for case in resolved_cases:
        case_root = output_dir / "cases" / case.case_id
        run_document_path = case_root / RUN_DOCUMENT_FILENAME
        workflow_state_path = case_root / STATE_FILENAME
        case_record_path = case_root / CASE_RECORD_FILENAME
        study_by_source = _record_case_study_by_source(
            base=base, resolved_axis_values=case.resolved_axis_values, cli_study=cli_study,
        )
        entry = CaseManifestEntry(
            case_id=case.case_id,
            resolved_axis_values=case.resolved_axis_values,
            override_hash=compute_override_hash(study_by_source.get("sweep", {})),
            run_document_path=_relative_or_absolute(run_document_path, output_dir),
            workflow_state_path=_relative_or_absolute(workflow_state_path, output_dir),
            sweep_outcome="running",
            outcome="fresh",
            started_at=utc_now(),
            updated_at=utc_now(),
            case_record_path=_relative_or_absolute(case_record_path, output_dir),
        )
        manifest.cases.append(entry)
        write_manifest(manifest_path, manifest)

        status = "failed"
        reason: dict[str, Any] = {}
        commit_status = None
        unchanged_patches: list[dict[str, Any]] = []
        artifact_reconciliation = None
        stopped: SystemExit | None = None
        try:
            commit_result, spec = commit_and_build_record_spec(
                record, case_id=case.case_id, cases_root=cases_root,
                staged_case_root=_staged_case_root(
                    record, cases_root, case_root, case_folder=case_folder, driver_context=driver_context,
                ),
                study_by_source=study_by_source,
                driver_context=driver_context, inputs=inputs, case_resolution=case_resolution,
            )
            commit_status = commit_result.status
            unchanged_patches = [
                _serialize_sourced_patch(sourced, status="unchanged")
                for sourced in commit_result.unchanged
            ]
            report = _strict_plan_for_spec(
                record.name, spec, environment_source=environment_source, driver_context=driver_context,
            )
            payload = report.to_json()
            if report.status != "ok":
                reason = _case_failure(
                    None, code=report.code,
                    error="; ".join(report.error_messages()) or f"strict_plan reported {report.status} status",
                    broken=report.errors(),
                )
            else:
                run_document = payload["run_document"]
                workflow_state_path = _workflow_state_path_from_run_document(run_document)
                run_document_path.parent.mkdir(parents=True, exist_ok=True)
                run_document_path.write_text(json.dumps(run_document, indent=2))
                if workflow_state_path.exists():
                    workflow_state_path.unlink()
                write_case_record(case_record_path, sweep_case_record(entry, output_dir))
                result = run_child(
                    omnidriver_run_command(
                        driver_context, "--run-document", str(run_document_path),
                        *(("--environment-source", environment_source) if environment_source is not None else ()),
                    ),
                    env=execution_environment,
                    timeout=case_timeout_s,
                    state_path=workflow_state_path,
                )
                child = _child_payload(result.stdout)
                artifact_reconciliation = child.get("artifact_reconciliation")
                reason.update(_child_failure(
                    result, child, redaction_patterns=driver_context.stack.call("get_log_redaction_patterns"),
                ))
                if workflow_state_path.exists():
                    status = json.loads(workflow_state_path.read_text()).get("status", "pending")
                elif result.returncode != 0:
                    status = "failed"
                else:
                    status = "pending"
        except SystemExit as stop:
            stopped = stop
            # A stopped child leaves its state as it was mid-run; only a case that finished first counts as completed.
            status = "completed" if workflow_status(workflow_state_path) == "completed" else "failed"
            reason["stopped_by_signal"] = int(stop.code) - 128 if isinstance(stop.code, int) else None
        except subprocess.TimeoutExpired as exc:
            reason = _case_failure(
                exc, code="case_timeout", error=f"case exceeded timeout of {case_timeout_s}s and was terminated: {exc}",
            )
        except Exception as exc:
            reason = _case_failure(exc, code=caught_code(exc))

        if status == "completed":
            completed_count += 1
        else:
            failed_count += 1

        case_summary: dict[str, Any] = {
            "case_id": case.case_id,
            "status": status,
            "outcome": "fresh",
            "run_document_path": entry.run_document_path,
            "workflow_state_path": _relative_or_absolute(workflow_state_path, output_dir),
        }
        if commit_status is not None:
            case_summary["record_commit_status"] = commit_status
        if unchanged_patches:
            # A patch that already matched the case is real information
            # about this case -- persisted here, not discarded.
            case_summary["unchanged_patches"] = unchanged_patches
        if artifact_reconciliation is not None:
            case_summary["artifact_reconciliation"] = artifact_reconciliation
        case_summary.update(reason)
        case_summaries.append(case_summary)

        entry.sweep_outcome = "stopped" if stopped is not None else status
        entry.workflow_state_path = case_summary["workflow_state_path"]
        entry.updated_at = utc_now()
        entry.unchanged_patches = tuple(unchanged_patches)
        entry.failure = _manifest_failure(reason)
        manifest.updated_at = entry.updated_at
        write_manifest(manifest_path, manifest)
        write_case_record(case_record_path, sweep_case_record(entry, output_dir))

        if stopped is not None:
            raise SweepStopped(stopped.code, sweep_report())

    return sweep_report()


def _relative_or_absolute(path: Path, base: Path) -> str:
    """``path`` relative to ``base``, else absolute: a state path may lie outside the sweep's output dir."""
    try:
        return str(path.relative_to(base))
    except ValueError:
        return str(path)


def _is_declared_generated_instance(name: str, conventions) -> bool:
    """Apply the environment's declared instance-directory rule without naming it."""
    pattern = conventions.instance_directory_pattern
    return (
        pattern is not None
        and name not in conventions.preserved_instance_names
        and re.match(pattern, name) is not None
    )


def _stage_entry_case(
    source_case_root: Path, staged_case_root: Path, *, driver_context=None,
    excluded_relpaths: frozenset[str] = frozenset(),
    overlays: "Sequence[tuple[Path, str]]" = (),
    links: Mapping[str, str] | None = None,
) -> None:
    """Copy a case into scratch without run output; only a ``driver_context`` supplies what counts as generated.
    ``links`` maps a case-relative document to the file beside it that the staged document links to."""
    from ..plugin_interface import CaseRuntimeConventions
    from ..runtime_records import case_runtime_conventions

    conventions = (
        case_runtime_conventions(driver_context)
        if driver_context is not None else CaseRuntimeConventions()
    )
    replica_globs = replica_directory_globs(driver_context)
    if Path(staged_case_root).is_symlink():
        raise TutorialRecordError(
            f"the staged case root {staged_case_root} is a symlink; staging replaces it, so it "
            "must be a real directory (remove the link, or use another --scratch-dir)"
        )
    source_case_root = Path(source_case_root).resolve()
    staged_case_root = Path(staged_case_root).resolve()

    def ignore_generated(_directory: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        relative_directory = Path(_directory).relative_to(source_case_root)
        for name in names:
            candidate = Path(_directory) / name
            if (relative_directory / name).as_posix() in excluded_relpaths:
                ignored.add(name)
                continue
            # A previous omnidriver case can have a descriptive directory
            # name (e.g. ``gauss_linear_40_*``) rather than a generated
            # time-directory name. Its workflow markers are the reliable
            # boundary between authored tutorial content and generated case
            # content, so omit the whole directory when they are present.
            if candidate.is_dir() and any(
                (candidate / marker).exists()
                for marker in conventions.generated_case_markers
            ):
                ignored.add(name)
                continue
            if name in conventions.generated_directory_names or name in conventions.generated_file_names:
                ignored.add(name)
                continue
            if candidate.is_dir() and is_replica_directory_name(name, replica_globs):
                ignored.add(name)
                continue
            if (
                any(name.startswith(prefix) for prefix in conventions.generated_file_prefixes)
                or any(name.endswith(suffix) for suffix in conventions.generated_file_suffixes)
            ):
                ignored.add(name)
                continue
            path = Path(name)
            if _is_declared_generated_instance(path.name, conventions):
                ignored.add(name)
        return ignored

    if not source_case_root.is_dir():
        raise FileNotFoundError(f"Registered case root does not exist: {source_case_root}")
    with acquire_case_staging_lease(staged_case_root):
        _copy_and_promote_staged_case(
            source_case_root,
            staged_case_root,
            ignore=ignore_generated,
            overlays=overlays,
            links=links or {},
        )


def _staging_sibling(case_root: Path, role: str) -> Path:
    return case_root.parent / f".{case_root.name}.omnidriver-{role}"


def _apply_overlay(source: Path, destination: Path) -> None:
    """Copy one overlay into a staging candidate as real bytes, never a link, so a step cannot write into the source."""
    if not source.exists():
        raise FileNotFoundError(f"record input overlay source does not exist: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, dirs_exist_ok=True)
    else:
        shutil.copy2(source, destination)


def _link_beside(link: Path, name: str, document: str) -> None:
    """Make the staged ``document`` a relative link to the file ``name`` in its own directory."""
    if "/" in name or not (link.parent / name).is_file():
        kept = sorted(path.name for path in link.parent.glob(f"{link.name}.*") if path.is_file())
        raise TutorialRecordError(
            f"{document} has no {name!r} beside it to link to; the case keeps {kept}", code="axis_rule",
        )
    link.unlink(missing_ok=True)
    link.symlink_to(name)


def _copy_and_promote_staged_case(
    source_case_root: Path,
    staged_case_root: Path,
    *,
    ignore: Any,
    overlays: "Sequence[tuple[Path, str]]" = (),
    links: Mapping[str, str],
) -> None:
    """Copy to a private sibling, apply the overlays and links, then swap it in, so a reader never sees a half-copied case.

    The caller holds the case's lease, so a sibling a killed stage left behind is not in use; staging replaces the
    whole case, so nothing of the old one is worth restoring."""
    candidate = _staging_sibling(staged_case_root, "candidate")
    replaced = _staging_sibling(staged_case_root, "replaced")
    shutil.rmtree(candidate, ignore_errors=True)
    shutil.rmtree(replaced, ignore_errors=True)
    try:
        shutil.copytree(source_case_root, candidate, ignore=ignore, symlinks=True)
        for source, destination in overlays:
            _apply_overlay(Path(source), candidate / destination)
        for document, name in links.items():
            _link_beside(candidate / document, name, document)
        if staged_case_root.exists():
            os.replace(staged_case_root, replaced)
        os.replace(candidate, staged_case_root)
    finally:
        shutil.rmtree(candidate, ignore_errors=True)
    shutil.rmtree(replaced, ignore_errors=True)


def sweep_plan(
    spec_path: str | Path,
    *,
    output_dir: str | Path,
    max_cases: int = 200,
    cli_study: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str | Path] | None = None,
    environment_source: str | None = None,
    driver_context: "DriverContext",
) -> dict[str, Any]:
    """Plan every case in a sweep spec without executing it.

    ``cli_study``: the CLI's own study values (``--parallel``), the sweep's
    ``"cli"`` source. ``inputs`` (``--input NAME=PATH``): the record's inputs,
    applied once to every case. ``environment_source``: the
    ``--environment-source`` every case is planned, and later run, in.
    """
    try:
        sweep_spec = _load_spec(spec_path)
    except (OSError, ValueError) as exc:
        # A malformed or unreadable spec yields no cases at all, so there is
        # no per-case slot to report it in -- but the caller still parses this
        # document, and a traceback on stderr with nothing on stdout is not an
        # answer. Same shape, zero cases, one explicit reason.
        return {"case_count": 0, "cases": [], "spec_error": str(exc), "code": "spec_unreadable"}
    check_case_count_cap(sweep_spec, max_cases=max_cases)
    record, cases_root, case_folder, case_resolution = _sweep_record(sweep_spec, driver_context=driver_context)
    refuse_inside_cases_root(output_dir, cases_root, name="sweep output directory", flag="--output-dir")
    # Resolved to absolute before staging: a relative --output-dir otherwise
    # reaches commit_record_case unresolved.
    return _record_sweep_plan(
        record, cases_root, sweep_spec, output_dir=Path(output_dir).resolve(), case_folder=case_folder,
        cli_study=cli_study, inputs=inputs, environment_source=environment_source,
        case_resolution=case_resolution, driver_context=driver_context,
    )


def _workflow_state_path_from_run_document(run_document: dict[str, Any]) -> Path:
    try:
        output_dir = run_document["launch"]["outputDir"]
    except KeyError as exc:
        raise ValueError("strict_plan run_document is missing launch.outputDir") from exc
    return Path(output_dir) / STATE_FILENAME


def sweep_run(
    spec_path: str | Path,
    *,
    output_dir: str | Path,
    max_cases: int = 200,
    case_timeout_s: float | None = None,
    fresh: bool = False,
    cli_study: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str | Path] | None = None,
    environment_source: str | None = None,
    driver_context: "DriverContext",
) -> dict[str, Any]:
    """Run every case in a sweep spec and record the sweep.

    ``cli_study``/``inputs``/``environment_source``: as :func:`sweep_plan`.
    """
    sweep_spec = _load_spec(spec_path)
    check_case_count_cap(sweep_spec, max_cases=max_cases)
    record, cases_root, case_folder, case_resolution = _sweep_record(sweep_spec, driver_context=driver_context)
    refuse_inside_cases_root(output_dir, cases_root, name="sweep output directory", flag="--output-dir")
    # Resolved to absolute before staging: commit_record_case requires
    # CaseMutationRequest.case_root to be absolute.
    requested_dir = Path(output_dir)
    output_dir = requested_dir.resolve()
    # The spec is validated before --fresh deletes anything.
    _validate_record_sweep_upfront(record, sweep_spec, driver_context=driver_context)
    resolved_cases = expand_sweep(sweep_spec, get_derivation=get_derivation)
    # The path as given: resolving it first would hide a symlink.
    fresh_error = ensure_fresh_output_dir(
        requested_dir, fresh=fresh, allowed_root=_allowed_runs_root(),
    )
    if fresh_error is not None:
        raise SweepValidationError(fresh_error)
    # A sweep does not resume across invocations, so an existing manifest here
    # (not cleared by --fresh) is refused by name instead of silently
    # restaged, which would waste prior work and could leave stale case
    # directories if the spec changed.
    manifest_path = output_dir / SWEEP_MANIFEST_FILENAME
    if manifest_path.exists():
        existing = read_manifest(manifest_path)
        spec_hash = compute_spec_hash(sweep_spec)
        if existing.sweep_spec_hash != spec_hash:
            raise SweepValidationError(
                "sweep.json has changed since this output directory was "
                f"created (hash mismatch: expected {existing.sweep_spec_hash}, "
                f"got {spec_hash}); spec changed — use a fresh --output-dir "
                "or resolve the mismatch."
            )
        raise TutorialRecordError(
            f"tutorial record {record.name!r} sweep cannot resume: "
            f"{output_dir} already holds a sweep manifest from a prior run "
            "and a sweep does not resume across invocations -- pass --fresh "
            "to start over, or use a new --output-dir"
        )
    return _record_sweep_run(
        record, cases_root, sweep_spec, resolved_cases, output_dir=output_dir,
        case_timeout_s=case_timeout_s, case_folder=case_folder, cli_study=cli_study,
        inputs=inputs, environment_source=environment_source, case_resolution=case_resolution,
        driver_context=driver_context,
    )


def sweep_plan_status(result: Mapping[str, Any]) -> tuple[str, str | None]:
    """A ``sweep_plan`` result's ``(status, code)``: ``ok``; ``blocked`` when every case that is not ok is
    blocked (a valid plan whose environment is not ready); else ``failed``, a spec that could not be read
    included, since it yields zero cases and "no case failed" would read as success."""
    not_ok = {case["status"] for case in result["cases"] if case["status"] != "ok"}
    if result.get("spec_error"):
        return "failed", "cases_failed"
    if not not_ok:
        return "ok", None
    return ("blocked", "cases_blocked") if not_ok == {"blocked"} else ("failed", "cases_failed")


def _planned_case_summary(case: Mapping[str, Any]) -> dict[str, Any]:
    """One planned case as ``check --studies`` reports it: its status and, when not ok, its code and error."""
    summary = {"case_id": case["case_id"], "status": case["status"]}
    if case["status"] == "ok":
        return summary
    plan = case.get("plan")
    if plan is None:
        return {**summary, "code": case.get("code"), "error": case.get("error")}
    errors = [
        f"{item['code']}: {item['message']}"
        for name, group in plan.items() if name.endswith("_diagnostics") and isinstance(group, list)
        for item in group if item.get("level") == "error"
    ]
    return {**summary, "code": plan.get("code"), "error": "; ".join(errors)}


def sweep_specs(root: Path) -> Iterator[tuple[Path, dict[str, Any] | Exception]]:
    """Each sweep spec under ``root``, in path order: a JSON object holding ``base`` and ``sweep``, or the error
    reading a JSON file raised. Any other JSON file is not a study and is left out."""
    for path in sorted(Path(root).rglob("*.json")):
        try:
            spec = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            yield path, exc
            continue
        if isinstance(spec, dict) and "base" in spec and "sweep" in spec:
            yield path, spec


def record_studies(record_name: str, root: Path) -> list[str]:
    """The sweep specs under ``root`` whose ``base`` names ``record_name`` as its ``entry``."""
    return [
        str(path) for path, spec in sweep_specs(root)
        if isinstance(spec, dict) and isinstance(spec["base"], dict) and spec["base"].get("entry") == record_name
    ]


def plan_studies(
    studies_root: Path,
    *,
    scratch_root: Path,
    max_cases: int = 200,
    inputs: Mapping[str, str | Path] | None = None,
    environment_source: str | None = None,
    driver_context: "DriverContext",
) -> dict[str, Any]:
    """``check --studies``: plan every sweep spec under ``studies_root`` as :func:`sweep_plan` does, each into
    ``<scratch_root>/studies/<its path under studies_root>``, and report each study and case.

    A sweep spec is a JSON object holding ``base`` and ``sweep``; any other JSON file is not a study and is
    left out, and one that cannot be read is reported. A study that is refused costs that study alone.
    """
    studies_root = Path(studies_root)
    if not studies_root.is_dir():
        raise TutorialRecordError(f"--studies {studies_root} is not a directory")
    if Path(scratch_root).resolve().is_relative_to(studies_root.resolve()):
        raise TutorialRecordError(
            f"the scratch root {scratch_root} is inside the studies folder {studies_root}: the staged cases "
            "would be read as studies; supply a --scratch-dir outside it"
        )
    studies: list[dict[str, Any]] = []
    for path, spec in sweep_specs(studies_root):
        relative = path.relative_to(studies_root)
        if isinstance(spec, Exception):
            studies.append({"study": relative.as_posix(), "status": "failed", **_case_failure(spec, code="spec_unreadable"), "cases": []})
            continue
        try:
            result = sweep_plan(
                path, output_dir=Path(scratch_root) / "studies" / relative.with_suffix(""), max_cases=max_cases,
                inputs=inputs, environment_source=environment_source, driver_context=driver_context,
            )
        except Exception as exc:
            studies.append({"study": relative.as_posix(), "status": "failed", **_case_failure(exc, code=caught_code(exc)), "cases": []})
            continue
        status, code = sweep_plan_status(result)
        studies.append({
            "study": relative.as_posix(), "status": status, **({"code": code} if code else {}),
            "case_count": result["case_count"],
            "cases": [_planned_case_summary(case) for case in result["cases"]],
        })
    statuses = [study["status"] for study in studies]
    cases = [case for study in studies for case in study["cases"]]
    return {
        "action": "check",
        "studies_root": str(studies_root),
        "summary": {
            "studies": len(studies),
            **{status: statuses.count(status) for status in ("ok", "blocked", "failed")},
            "cases": len(cases),
            "cases_ok": sum(case["status"] == "ok" for case in cases),
        },
        "studies": studies,
    }
