"""cond2cardiacFOAM's workflow steps: ``step()`` mirrors native ``Allrun``'s ``<utility> -case .``."""

from __future__ import annotations

from omnidriver.core.tutorial_records import WorkflowStep

#: Every utility reads this convention dictionary, though native ``Allrun``
#: never declares it as a dependency.
CONV = "system/coordinatesConventionDict"


def step(step_id: str, utility: str, *, consumes: tuple[str, ...], produces: tuple[str, ...]) -> WorkflowStep:
    """The step running ``utility`` on its own dictionary; ``produces`` is what it always writes, never an output it
    writes only under some settings."""
    return WorkflowStep(
        step_id=step_id,
        command=(utility, "-case", "."),
        consumes=(f"system/{utility}Dict", *consumes),
        produces=produces,
    )
