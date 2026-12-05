"""The solver command cardiacFOAM authorizes; its utilities are the supplied repository's."""

from __future__ import annotations

# Only solver_commands() feeds the artifact-producer heuristic in
# normalize_workflow_dag; every other command this plugin runs is a utility the
# supplied repository builds, an installed OpenFOAM application, or core's own.
CARDIAC_SOLVER_COMMANDS = frozenset({"cardiacFoam"})


def solver_commands() -> frozenset[str]:
    """This plugin's artifact-producing solver commands."""
    return CARDIAC_SOLVER_COMMANDS
