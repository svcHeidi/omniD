"""OpenFOAM's parallel form of consecutive steps that run in parallel: ``decomposePar`` -> each step under
``<launcher> -np N ... -parallel`` -> ``reconstructPar``, with N the case's own
``system/decomposeParDict:numberOfSubdomains``."""
from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

from omnidriver.core.runtime import mpi

from .case_runtime_conventions import openfoam_case_runtime_conventions

DECOMPOSE_PAR_DICT = "system/decomposeParDict"
_SUBDOMAINS_KEY_PATH = ("numberOfSubdomains",)
_SUBDOMAINS = f"{DECOMPOSE_PAR_DICT}:{_SUBDOMAINS_KEY_PATH[0]}"


def parallel_steps_for_record(
    steps: Sequence[Mapping[str, Any]], *, request: Any,
    read_value: Callable[[str, tuple[str, ...]], Any], allocation: Any, launcher: str | None,
) -> list[dict]:
    """The OpenFOAM layer's ``get_parallel_steps``: consecutive serial steps as
    ``<first>.decompose`` -> each step under ``<launcher> -np N ... -parallel``
    -> ``<last>.reconstruct``. One decomposition serves them all: a second
    ``decomposePar -force`` would delete what the first parallel step wrote in
    the processor directories. Later steps follow the reconstruct step. A case
    folder's ``Allrun`` step is kept as it is, once N is checked.

    N is the case's own ``numberOfSubdomains``, read through ``read_value``.
    A count in the request must equal it, and a scheduler allocation must
    agree with it; neither overrides the other."""
    supplied = mpi.requested(request)
    raw = read_value(DECOMPOSE_PAR_DICT, _SUBDOMAINS_KEY_PATH)
    if raw is None:
        raise ValueError(
            f"the case states no {_SUBDOMAINS}, so there is no decomposition to run in parallel; "
            f"the native case's {DECOMPOSE_PAR_DICT}, or a study value for {_SUBDOMAINS}, supplies it"
        )
    try:
        n = int(str(raw).strip())
    except ValueError:
        n = 0
    if n < 1:
        raise ValueError(f"{_SUBDOMAINS} is {raw!r}, not a positive integer")
    if supplied is not None and supplied != n:
        raise ValueError(
            f"the request asks for {supplied} processes, but {_SUBDOMAINS} is {n}; the "
            f"decomposition and the launched ranks are one number, so set {_SUBDOMAINS} to "
            f"{supplied} in the study, or ask with parallel true"
        )
    mpi.agree(n, allocation, stated_by=_SUBDOMAINS)
    entrypoints = openfoam_case_runtime_conventions().case_entrypoints
    if any(step["command"] in entrypoints for step in steps):
        # An Allrun decomposes and launches its own solve from the same numberOfSubdomains;
        # whether it runs in parallel at all is its own option, passed in its arguments.
        return [dict(step) for step in steps]
    first, last = steps[0]["id"], steps[-1]["id"]
    decompose = {
        "id": f"{first}.decompose",
        "command": "decomposePar",
        # -force: a shared case_root across sweep entries can leave a prior
        # case's processor*/ dirs on disk; bare decomposePar refuses to run
        # against those, but -force rmDirs each one first (decomposePar.C).
        # No -time restriction: OpenFOAM's -time <value> matches the
        # *nearest* existing time, not an exact one (timeSelector.C), so a
        # case with no real 0/ could otherwise pick up a leftover
        # reconstructed time from a prior sweep case.
        "args": ["-force"],
        "depends_on": list(steps[0]["depends_on"]),
        "consumes": [DECOMPOSE_PAR_DICT],
    }
    launched = [
        mpi.wrap({
            **step, "args": [*step.get("args", ()), "-parallel"],
            "depends_on": [decompose["id"]] if index == 0 else list(step["depends_on"]),
        }, n, launcher)
        for index, step in enumerate(steps)
    ]
    return [decompose, *launched, {"id": f"{last}.reconstruct", "command": "reconstructPar", "depends_on": [last]}]
