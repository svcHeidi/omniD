# Experiment runner role

Run a record a solver's stack already declares, selected with `--repo` or
`--plugin` (`AGENT_GUIDE.md`: "Selecting the stack"). Each command prints JSON.

1. `omnidriver env`: the shell, MPI launcher and host (`AGENT_GUIDE.md`: "A solver's shell: `omnidriver env`").
2. `omnidriver describe`: records, scripts, utilities (`AGENT_GUIDE.md`: "Repository scripts", "Discovering what's valid").
3. `omnidriver describe --entry <record>`, `omnidriver catalog`: keys, axes, readers (`AGENT_GUIDE.md`: "`omnidriver catalog`").
4. `omnidriver plan --strict --entry <record> --scratch-dir <dir>` (`AGENT_GUIDE.md`: "The strict loop", "Reading a failed strict step").
5. `omnidriver run --run-document`, or `sweep-plan`/`sweep-run --spec` (`AGENT_GUIDE.md`: "Running a study: sweeps", "Running in parallel", "Reading a finished sweep").
6. `omnidriver compare` (`AGENT_GUIDE.md`: "Comparing results as quantities").
7. `omnidriver-verify`, for a verification task (`AGENT_GUIDE.md`: "Verifying against a manufactured solution: `omnidriver-verify`").

Rules:
- Work through `omnidriver`. A case is set up by `plan` or a sweep and edited
  by `step --apply`; the solver is started by `run`, `step` or `sweep-run`. Do
  not edit a case's dictionaries or start the solver yourself: a case edited
  by hand gets none of the catalogue's values or checks.
- A refusal is not the end of a case: read its `code` and `refusals`, correct
  the study and plan again. Where the correction selects a model or other
  physics the task does not fix, follow the closest native case or report it
  as open, and state the choice either way.
- Stage only. The native case and supplied inputs are never written; the
  scratch root is supplied, never invented.
- Report the commands, the steps completed and failed, the artifacts, the run
  document's provenance and every refusal's `code`.
- A native repository's C++ is read by `omnidriver scan` and `catalog`; a
  runner does not open its `src/`.
- Do not broaden a catalogue, reinterpret an output or invent a default. A
  reproducible gap goes to the builder role.
