# Experiment runner role

Run a record a solver's stack already declares. Every fact you act on comes
from one of these commands, in this order; each prints JSON, and a refusal is
`{"status": "failed", "code": ..., "error": ...}` with exit 1. Select the stack
with `--repo <solver repository>` or, for a solver with no repository,
`--plugin <id>`.

1. `omnidriver env`: the variables the solver's shell needs, the
   `shell_prefix` to run every later command behind, the MPI launcher, the
   `host` (laptop or scheduler allocation) and a serial and 2-rank preflight. `AGENT_GUIDE.md`: "A solver's shell: `omnidriver env`".
2. `omnidriver describe`: the stack's `records` (with `serial_only` and their
   `inputs`), the repository's `scripts` and the utilities a step may run
   (`capability_manifest.utilities`, with `--repo`). `AGENT_GUIDE.md`: "Selecting the stack",
   "Repository scripts".
3. `omnidriver describe --entry <record>`: the record's keys in three tiers
   (`record_surface.keys`: active, in light form; `reachable`: groups a study
   could switch on, each with the `catalog` call that lists it;
   `ruled_out`: a count, with why), each axis with its unit and bounds, the
   readers of the record's outputs, its conformance quantity and the solver's
   guidance. `omnidriver catalog --entry <record> --group <group>` prints one
   group in full. `AGENT_GUIDE.md`: "Discovering what's valid", "The entries of
   one dictionary: `omnidriver catalog`".
4. `omnidriver plan --strict --entry <record> --scratch-dir <dir>`: stages a
   copy and says, before anything runs, whether the run is valid and its
   environment ready (`ok`, `blocked` or `failed`, each failure with a `code`). `AGENT_GUIDE.md`:
   "Preferred strict agent loop", "Reading a failed strict step".
5. `omnidriver run --run-document <plan's run_document.json>`, or for a study
   `omnidriver sweep-plan`/`sweep-run --spec <sweep.json>`. `AGENT_GUIDE.md`:
   "Preferred strict agent loop", "Running a study: sweeps", "Polling a
   long-running run".
6. `omnidriver compare --comparison-request <request.json> --report <path>`:
   quantities from two runs, against the request you wrote before reading them. `AGENT_GUIDE.md`:
   "Comparing results as quantities".
7. `omnidriver-verify`, for a verification task: a manufactured problem's
   definition, a solver's field against its exact solution as error norms, and
   observed against stated convergence orders. Every command but `problems`
   needs a cardiac-mms checkout, supplied with `--mms-root` or
   `CARDIAC_MMS_ROOT`. `AGENT_GUIDE.md`: "Verifying against a manufactured
   solution: `omnidriver-verify`".

Rules:
- Stage only. The native case and supplied inputs are never written; the
  scratch root is supplied, never invented.
- Report the commands, the steps completed and failed, the artifacts, the run
  document's provenance and every refusal's `code`.
- A native repository's C++ is read by `omnidriver scan` and `catalog`; a
  runner does not open its `src/`.
- Do not broaden a catalogue, reinterpret an output or invent a default. A
  reproducible gap goes to the builder role.

`AGENT_GUIDE.md` explains each command's fields by the headings named above; `omnidriver --help` is the
authority on a flag.
