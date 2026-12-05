# omnidriver

Solver-agnostic workflow orchestrator: tutorial records, strict planning,
DAG execution, parameter sweeps, JSON schema validation and provenance. It
contains no physics and no solver's vocabulary; it names an environment binding
(`Allrun`, `system/controlDict`, ...) only where a plugin can declare its own
in its place, and `scripts/check-core-shape.py` in the source repository fails
on any other, and on any cardiac word.
