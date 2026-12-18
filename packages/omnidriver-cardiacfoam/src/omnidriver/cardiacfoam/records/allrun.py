"""A record whose case is run by its own ``Allrun``. The script holds the steps, the defaults and what each option
does; a record names only the options a study may pass."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import AxisContract, AxisResult, DefaultArgument, TutorialRecord, WorkflowStep

STEP_ID = "allrun"


def _option(name: str, flag: str, value_kind: str) -> AxisContract:
    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # the Allrun reads the case
        if value_kind == "boolean":
            return AxisResult(replacements={STEP_ID: {(flag,): ()}} if value else {})
        words = " ".join(map(str, value)) if isinstance(value, (list, tuple)) else str(value)
        return AxisResult(replacements={STEP_ID: {(flag,): (words,)}})

    return AxisContract(
        name=name, value_kind=value_kind, unit=None, resolve=resolve,
        description=f"The Allrun's {flag}: its usage text states the values and the default.",
    )


def allrun_record(
    name: str, native_case_relpath: str, *, options: tuple[tuple[str, str, str], ...], produces: tuple[str, ...],
    parallel: bool = True, **record: Any,
) -> TutorialRecord:
    """A record of one step, the case's ``Allrun``. Each of ``options`` is ``(study name, flag, value kind)``: the
    study's value is passed as ``flag <value>``, a list as one argument of words, a boolean as the bare flag when
    true. ``parallel`` says whether the script takes the ``parallel`` word a parallel run passes it."""
    return TutorialRecord(
        name=name, native_case_relpath=native_case_relpath,
        axes=tuple(_option(*option) for option in options),
        workflow_steps=(WorkflowStep(
            step_id=STEP_ID, command=("Allrun",), produces=produces,
            default_arguments=tuple(DefaultArgument(key=(flag,), passed=False) for _, flag, _ in options),
        ),),
        serial_only=not parallel, **record,
    )
