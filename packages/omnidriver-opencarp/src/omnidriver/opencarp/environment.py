"""Preflight and log redaction.

openCARP's whole environment is its binaries plus one library path, supplied ambiently: nothing here sources a shell profile or searches for one."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.planning_types import StrictDiagnostic
from omnidriver.core.plugin_interface import SolverBuild, SolverEntry, SourceIdentity
from omnidriver.core.runtime.build_identity import file_digest
from omnidriver.core.runtime.planned_programs import planned_programs, program_diagnostics

from .catalog import load_catalog

SOLVER_COMMANDS = frozenset({"openCARP"})
AUXILIARY_COMMANDS = frozenset({"mesher", "igbextract", "igbhead"})
# Every openCARP run prints its build header, whose repository line embeds
# a CI token. Core's workflow_runner.redact_step_logs replaces every match
# whole, so the pattern matches only the credential part of that URL.
REDACTION_PATTERNS = (r"(?<=://)[^/\s@]+(?=@)",)
# ``-buildinfo``'s tag and hash lines, e.g. ``*** GIT tag:            v18.1``; a value is on its own line.
_GIT_TAG = re.compile(r"GIT tag:[ \t]*(\S+)")
_GIT_HASH = re.compile(r"GIT hash:[ \t]*(\S+)")


def buildinfo_identity(buildinfo: str) -> dict[str, str | None] | None:
    """``-buildinfo``'s tag and hash, or ``None`` when it prints neither; no other line is read."""
    tag, commit = _GIT_TAG.search(buildinfo), _GIT_HASH.search(buildinfo)
    if tag is None and commit is None:
        return None
    return {"tag": tag.group(1) if tag else None, "commit": commit.group(1) if commit else None}


def opencarp_solver_builds(
    env: Mapping[str, str], *, used_paths: frozenset | None, solver: str,
) -> tuple[SolverEntry, ...]:
    """openCARP as its own ``-buildinfo`` reports it, when a plan runs it, under the label ``solver``."""
    binary = shutil.which("openCARP", path=env.get("PATH", ""))
    if binary is None or (used_paths is not None and Path(binary).resolve() not in used_paths):
        return ()
    try:
        identity = buildinfo_identity(subprocess.run(
            [binary, "-buildinfo"], capture_output=True, text=True, env=dict(env), timeout=60,
        ).stdout)
    except (OSError, subprocess.TimeoutExpired):
        identity = None
    build = SolverBuild(
        name="openCARP", path=Path(binary), digest=file_digest(Path(binary)),
        known="self_reported" if identity else "unknown",
        source=SourceIdentity(git=identity) if identity else None,
    )
    return (SolverEntry(solver=solver, repository=None, builds=(build,)),)


def opencarp_environment_diagnostics(
    workflow_dag: Mapping[str, Any], env: Mapping[str, str], driver_context: Any | None = None,
) -> tuple[StrictDiagnostic, ...]:
    from .parallel import SOLVER, launcher_diagnostics

    diagnostics = list(program_diagnostics(workflow_dag, env, driver_context))
    solver = shutil.which(SOLVER, path=env.get("PATH", ""))
    if solver is not None and SOLVER in planned_programs(workflow_dag, driver_context):
        proc = subprocess.run([solver, "-buildinfo"], capture_output=True, text=True, env=dict(env), timeout=60)
        if "GIT tag" not in proc.stdout:
            diagnostics.append(StrictDiagnostic(
                level="error", code="opencarp_binary_unloadable",
                message="'openCARP' is on PATH but cannot start; on macOS set DYLD_LIBRARY_PATH to the "
                        "directory holding libsundials_cvode: " + proc.stderr.strip()[-300:],
            ))
        else:
            diagnostics.extend(_version_diagnostics(proc.stdout))
            diagnostics.extend(launcher_diagnostics(workflow_dag, env))
    return tuple(diagnostics)


def _version_diagnostics(buildinfo: str) -> tuple[StrictDiagnostic, ...]:
    """A warning when the binary does not report the release the committed catalogue is keyed by."""
    found = (buildinfo_identity(buildinfo) or {}).get("tag")
    expected = load_catalog().identity["version"]
    if found == expected:
        return ()
    # Only the tag is quoted: -buildinfo's repository line embeds a CI token.
    reported = f"GIT tag {found!r}" if found else "no GIT tag"
    return (StrictDiagnostic(
        level="warning", code="opencarp_version_mismatch",
        message=f"openCARP on PATH reports {reported}, but the committed parameter catalogue is openCARP "
                f"{expected!r}'s; keys, menus and bounds are validated against that release, so regenerate "
                "the catalogue (scripts/generate-opencarp-catalog.py) from this binary",
        detail={"binary": found, "catalogue": expected},
    ),)


def catalogue_version_note() -> StrictDiagnostic:
    """The release whose parameter catalogue a plan judged keys, menus, bounds and units against."""
    version = load_catalog().identity["version"]
    return StrictDiagnostic(
        level="info", code="opencarp_catalogue_version",
        message=f"keys, menus, bounds and units are judged against openCARP {version}'s parameter catalogue; "
                "a binary reporting another release is warned about as opencarp_version_mismatch",
        detail={"catalogue": version},
    )
