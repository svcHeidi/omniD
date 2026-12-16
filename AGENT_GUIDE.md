# Agent guide

What the `omnidriver` CLI does that its JSON, `--help` and refusals do not
say. [`AGENTS.md`](AGENTS.md) routes a task here; `omnidriver --help` is the
authority on a flag.

## Selecting the stack

A solver repository names itself in an `omnidriver.toml` at its root: `plugin`,
`tutorials`, `source`, `scripts`, and optionally `configuration_checks` (cases
that exercise configurations, which a record's case search skips). It is read
only from `--repo <dir>`, or from the repository of a supplied cases root,
never searched for. `--plugin <id>` (an installed id, or `module.path:Class`)
serves a solver with no repository; given both, they must select the same
stack. There is no default plugin.

## Repository scripts

`describe` lists the scripts folder `omnidriver.toml` names, each with a usage
line read from the file, and runs none. A step may name a script; it runs from
the case directory under the `python3` on the stack's own `PATH`.

## The strict loop

```bash
omnidriver plan --strict --repo <repo> --scratch-dir <scratch> --entry <record>
omnidriver run  --run-document <scratch>/records/<record>/run_document.json
omnidriver step --run-document <scratch>/records/<record>/run_document.json --step <id>
```

**`--entry` always starts over.** Every `plan`, `run --strict --entry` and
`step --strict --entry` restages `<scratch>/records/<record>` whole, so a
second `--entry` run repeats every step. Plan once, then `--run-document` is
the stateful path. A `completed` state replays without invoking the solver
(`"replayed": true`); a `failed` one exits non-zero until
`step --run-document ... --step <id>` reruns that step. A resume is refused,
naming what changed, when the case inputs, the workflow, the stack's declared
variables or the MPI launcher differ from the saved evidence. `--fresh` is the
explicit start-over for a run document or a sweep output directory, and asks
nothing: treat what it points at as disposable.

### A case folder that is not a record

`--case <dir>` runs the stack's declared entrypoint (`Allrun`) as one step,
staged into `<scratch>/records/<dir name>`; `<dir>` is never written. A folder
inside the `--repo` repository is staged at its repository-relative depth,
beside a copy of the repository's scripts folder, so a native `Allrun` that
reaches `../../applications/scripts` finds it. Words after a bare `--` are the
entrypoint's options. The plan validates the staged files, not what the
entrypoint writes from its options when it runs: pass a value through the
option that sets it, and patch only what no option sets.

Ranks: an `Allrun` decomposes and launches its own solve. The count is the
case's `system/decomposeParDict:numberOfSubdomains`; `--parallel N` is checked
against it and recorded, but does not pass the entrypoint's own parallel
option, which goes after `--`.

### An agent-authored run document

`plan --strict` writes a RunDocument v3; an agent may edit it (steps,
`retry_policy`) and run it with `--run-document`. Every step's command must be
on the stack's allowlist (`capability_manifest.allowed_commands`); otherwise
the document is refused as `run_document_invalid` before anything runs. Steps
run argv-style with no shell, but the code inside an invoked `Allrun` is not
sandboxed. The trust model is [`SECURITY.md`](SECURITY.md).

## Running a study: sweeps

A study goes in a sweep spec; `sweep-plan` previews every case, `sweep-run`
runs them serially. A one-case study is a one-value axis.

A solver repository's own studies are sweep specs beside its tutorials, and
its READMEs do not name omnidriver: the specs are the pointer. Plain
`describe` gives each record's tutorial folder (`native_case_relpath`), and
`describe --entry <record>` lists under `record_surface.studies` every sweep
spec under the cases root whose `base.entry` names that record. Run one as it
stands:

```bash
omnidriver describe   --repo <repo> --entry <record>
omnidriver sweep-plan --repo <repo> --spec <a listed spec> --output-dir <out>
omnidriver sweep-run  --repo <repo> --spec <a listed spec> --output-dir <out>
```

```json
{
  "base":  {"entry": "<record>", "cases_root": "tutorials", "<document>:<dotted.key>": "<value>"},
  "sweep": {"mode": "zip", "independent": {"<axis or document:key>": ["<v1>", "<v2>"]},
            "dependent": [{"name": "caseId", "derive": "case_id_template", "of": ["<axis>"]}]}
}
```

- `base` takes `entry` and `cases_root` (relative to the `--repo` root), or
  in their place `case`, a case folder run as `--case` runs it. Every other key
  is a study value fixed for every case.
- `sweep.mode` is `cross_product` or `zip`. `independent` maps a name to its
  values. `dependent` derives labels only: `case_id_template` joins the `of`
  values into a `caseId`, `output_dir_name_template` names the output folder.
- A name is a `document:dotted.path` key, one of the record's axes
  (`describe --entry`), its route selector (`mesh`), `parallel`, or `caseId` /
  `output_dir_name`. A case folder's one axis is `args`, its entrypoint's
  options as a list of words. Anything else refuses the whole sweep.

Each case is staged under `<output_dir>/cases/<case_id>/` with its own
`run_document.json`, so one case can be one job. A sweep does not resume: an
output directory holding a manifest is refused; resume a case with `step`.

## Running in parallel

Ask with `parallel` (a study value or axis) or `--parallel [N]`; serial is the
default. OpenFOAM takes N from `system/decomposeParDict:numberOfSubdomains`,
and a stated N that differs is refused. openCARP takes N, or the scheduler's
`SLURM_NTASKS` for `true`. A `serial_only` record refuses it.
`run --run-document` rechecks each launcher's process count against the
allocation it runs in (`allocation_mismatch`). A step the record declares
`runs_parallel` next to the solve (`buildLeadFields`) runs under the solve's
decomposition.

## Reading a finished sweep

A case's status is what its own `workflow_state.json` says now, so a case a
later `step` completed counts as completed; the manifest keeps `sweep_outcome`.

## Reading a failed strict step

`failure_context` is status-driven: `exit_code` may be `0` on a failure such as
`missing_artifacts`. An OpenFOAM step that exits 0 is also read in its
`log.<application>`. `candidate_remediations` are suggestions; the fix is the
agent's. Apply it as `document:key` patches to the staged case:

```bash
omnidriver step --run-document <doc> --step <id> --apply patches.json
```

The step must be `pending` or `failed` with its dependencies completed. The
patches commit together and roll back if the stack's rules then refuse the case
or the replan changes the workflow. When every patch is `unchanged`, a step
that has run is not rerun and the command exits non-zero. An axis or reserved name changes the plan, so it is refused.

## Comparing results as quantities

`omnidriver compare --comparison-request <request.json> --report <path>` reads
quantities through the plugin's reader; core converts no frame and infers no
pairing.

- `points` are in the reader's frame and unit, never the reference's;
  orienting a reference is the agent's step. `max_sampling_offset` has no
  default.
- `both_not_reached` (`agree` or `fail`) has no default.
- The report is written once to a path that must not exist.
- `compare` exits 0 whenever a report is written: read its `status`. Exit 1 is
  a refused request, with no file.
- Each pair is `within_tolerance`, `outside_tolerance`, `both_not_reached`,
  `reached_on_one_side`, `sampled_off_point` or `not_evaluated` (with a
  `reason`). The report is `failed` if any pair fails, `unavailable` if any pair
  could not be evaluated or none is within tolerance, `passed` otherwise.

### Comparing two solvers on Niederer

A `failed` status between two discretisations is a finding to report, not a
request to retune. `benchmarks/niederer2011/` holds the pre-registered requests.

## Verifying against a manufactured solution: `omnidriver-verify`

`norms` takes `weights` as a list, or as the weight the problem names for the
discretisation: `{"weight": "cell_volume", "cells_per_axis", "edge"}` at cell
centres, `{"weight": "nodal_control_volume", "elements", "element"}` at nodes.
A `compare` result level is `{dimension, cells_per_axis, dt, steps, errors}`.
Every command but `problems` needs a supplied cardiac-mms checkout.

## `omnidriver catalog`

`catalog --entry <record> --group <group>` prints one `record_surface.reachable`
group in full; `--named <catalog> --item <name>` one model.

## The C++ scan

The C++ wins: a study value is judged against the type the supplied C++ reads,
and an enum value no selection table registers refuses the case. An
`uncatalogued` note, an `unread` note and a `disagreement` warning never fail a
plan. A study may set an uncatalogued key at exactly the path where the C++
reads it; a key at any other path is refused, naming where the C++ reads it.
`omnidriver scan` rescans; `catalog --uncatalogued` and `--unread` list the
drift. A plan's `solverProvenance` compares each build with the repository by
digest: keep one build folder per source state, and record it with
`omnidriver build-record` (recipe: `docs/solver-learning/cardiacfoam.md`).

## A solver's shell: `omnidriver env`

Run every command behind its `shell_prefix`: `bash -c '<shell_prefix> omnidriver ...'`.
Each solver's shell puts only its own MPI first. A failed 2-rank probe makes the
status `degraded`, never `failed`.

## `omnidriver check`

`check` reports and never gates: the exit code is 0 whenever the checks ran.
`not_applicable` is counted apart from `passed` and `failed`. C14 checks the
mechanism, not that two resolutions agree. `check --studies <dir>` plans every
sweep spec under `<dir>` instead.

## Discovering what's valid

Each command prints JSON. A refusal is `{"status": "failed", "code", "error"}`
on stdout with exit 1; a refusal by rules adds `refusals`, each
`{level, code, message, source, field, detail}`, where `detail.rule` is the
declaration broken (`{"exclusive_minimum": 0}`, `{"menu": [...]}`) or `null`
when `code` names the rule. A bound the solver states as an expression is a
string under its own key (`maximum_expression`). The codes and their meanings
are `omnidriver.core.refusal.CODES`. `capability_manifest` (allowed commands,
samplable fields, utilities) appears only in plain `describe`, not with
`--entry` or in a plan.

## A case no tutorial has

Start from the closest native case, through its record (`--entry`) or as a
folder (`--case`), and set what differs as study keys (`document:dotted.path`).
The plan checks them against the catalogue before anything runs. omniD does
not author a case from its catalogue.

## Known gaps

Automatic retry covers only `workflow_step_timeout`. Preflight does not check
free disk space or output-directory writability.

The RunDocument schema is the packaged `omnidriver/schemas/run-document.json`.
