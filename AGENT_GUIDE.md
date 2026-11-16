# Agent guide

The `omnidriver` CLI as it runs today: selecting a stack, planning, running and
sweeping records, comparing results, `check`, and writing a plugin. Which
document to read for a task is [`AGENTS.md`](AGENTS.md)'s routing, and
`omnidriver --help` is the authority on a flag. Only the minimal plugin below
is tested against the code; verify any other module path before relying on it.

## What the agent can do

| Action | Function | Module |
|---|---|---|
| Discover records, dict keys, ionic models, utilities | `describe_entry(...)` | `omnidriver.core.introspection` |
| Plan one record case (stages a copy, never writes the native case) | `strict_plan(...)` | `omnidriver.core.strict_planning` |
| Execute an agent-authored RunDocument | `omnidriver run/step --run-document <file>`; `build_execution_inputs(...)` | `omnidriver.core.runtime.run_document_exec` |
| Execute one strict workflow step | `run_workflow_step(...)` | `omnidriver.core.runtime.workflow_runner` |
| Read/write strict workflow state | `workflow_state_from_json(...)`, `WorkflowRunState.to_json()` | `omnidriver.core.runtime.workflow_state` |
| Validate RunDocument v3 (any other version is refused) | `RunDocument.from_json(...)` | `omnidriver.core.runtime.run_model` |
| Check a flat `{slot_key: value}` context against the catalogue's rules, its menus and, given the plugin's `cxx_mapping`, the keys its C++ requires | `rule_diagnostics(entries, context, document=, mapping=)` | `omnidriver.openfoam.case_rules` |
| Synthesize a fresh `electroProperties` / `physicsProperties` | `build_electro_properties(...)`, `build_physics_properties(...)` | `omnidriver.cardiacfoam.case_builder` |
| Build a runnable case from the catalogue when there is no native case | `omnidriver build --plugin cardiacfoam --out <dir>` (see "Build a case from the catalogue") | `omnidriver.cardiacfoam.case_builder` |
| Locate predicted outputs | `strict_plan(...)`'s `expected_artifacts` attribute (`expectedArtifacts` in the `run_document` of `omnidriver plan --strict` JSON) | `omnidriver.core.strict_planning` |
| Verify outputs vs predictions | `artifact_reconciliation` in `run`/`step` JSON output | `omnidriver.core.runtime.reconciler` |
| Plan/run a study over a record or a case folder | `omnidriver sweep-plan/sweep-run --spec sweep.json --output-dir <dir>` | `omnidriver.core.runtime.sweep_runner` |
| Plan every native study of a repository, as a check | `omnidriver check --repo <repo> --studies <dir> --scratch-dir <scratch>` | `omnidriver.core.runtime.sweep_runner.plan_studies` |
| Check a solver's results against a manufactured solution | `omnidriver-verify problems/show/residual/cell-model/norms/compare` | `omnidriver.verifier` |

## Selecting the stack

A solver repository names itself in an `omnidriver.toml` at its root, with
exactly four keys, each a path relative to the repository and inside it:

```toml
plugin = "cardiacfoam"
tutorials = "tutorials"
source = "src"
scripts = "applications/scripts"
```

omnidriver reads it only from a place you supply, never by searching upward
from the working directory:

- `--repo <dir>`: the repository. Its `plugin` selects the stack and its
  `tutorials` is the cases root (`--cases-root` is refused with it). Its
  `source` must be where the plugin's `cxx_mapping` finds the C++ relative to
  the tutorials folder. omnidriver exports the profile's declared source
  variable (`OMNIDRIVER_NATIVE_TUTORIALS` for cardiacFOAM,
  `OMNIDRIVER_CARDIACSUBSTRATE_TREE` for cardiacSubstrateFOAM) from the repository, and
  refuses a variable already set to something else. `scripts` goes onto the
  stack itself (see "Repository scripts").
  TorchCor's repository names its runner's folder as `scripts` and the
  TorchCor library as `source`; with `--repo`, omniD judges a study's keys
  against the runner's `--describe` and the staged `case.json` by the runner's
  own `--check`, while `--plugin torchcor` alone writes keys unvalidated.
- `--cases-root <dir>` or `$OMNIDRIVER_CASES_ROOT`, when it is a repository's
  tutorials folder: the cases root itself or its parent holds an
  `omnidriver.toml` whose `tutorials` is that folder. There is no
  working-directory default: a command that needs a cases root and has neither
  `--repo`, `--cases-root` nor `$OMNIDRIVER_CASES_ROOT` is refused by name, and
  so is a cases root that is not a folder.
- `--plugin <id>`, for a solver with no repository (openCARP, the test toys):
  an installed id from the `omnidriver.plugins` entry-point group, or
  `module.path:PluginClass` (a colon always selects this trusted
  local-development import; neither form is sandboxed). Given with a
  repository, it must select the same stack or the run is refused by name.

With neither a repository nor `--plugin` the run is refused: there is no
default plugin and no choice among installed plugins. `capability_manifest`'s
accept-surface is the selected stack's own, so `allowed_commands.core` changes
with the stack.

## Repository scripts

A solver repository keeps its helper scripts in the folder its `omnidriver.toml`
names (`applications/scripts`). `describe` lists them under `scripts`, beside
`records`, each with its `name`, absolute `path` and `usage` line. The usage
line is the first line of the script's docstring, the line under a
`# Description` heading in its header comment, or a `usage:` line in its text;
a script that states none says `no usage line`. Listing reads the files and
runs none, and lists only what a step may run: a symlink that leaves the folder
is neither listed nor runnable. omnidriver keeps no catalogue of them: the
folder is the truth.

Use one in two ways. When a record fails and a script looks relevant (a
coordinate convention, a seed placement, a coverage report), run it by hand
after reading its `--help`. A record may also name a script as a step command
(`("place_purkinje_seeds.py", "--write", ".")`); it is then authorized like any
other command and runs from the case directory under the `python3` on the
stack's own `PATH` (a non-Python script runs through its shebang). A name not
in the supplied folder is refused as an unknown command, and so is a script
that shares its name with a case script, a plugin command or an installed
command (`ambiguous_workflow_command`): rename the script.

## Preferred strict agent loop

Plan strictly before launching: it tells an agent, before anything runs,
whether the run is validated, catalogue-covered, artifact-predictable and
workflow-addressable.

Run from the solver's shell: `omnidriver env` lists the variables to supply
and prints the `shell_prefix` that sources it (see "A solver's shell").
`--environment-source` hands the stack another environment to load (for the
OpenFOAM stacks, a bashrc); a plan loads it once, hands it to every member
that reads the environment, and records it in `launch.command`.

```bash
omnidriver plan --strict --repo <cardiacFOAM> --scratch-dir <scratch> --entry singleCell
omnidriver run  --strict --repo <cardiacFOAM> --scratch-dir <scratch> --entry singleCell
```

`--entry` names a tutorial record the stack registers (`describe` lists them
under `records`); a record is the only entry kind. `plan`, `step` and `run`
stage the record's case under `<scratch>/records/<name>` and never write the
native case. The scratch directory is supplied (`--scratch-dir` or
`OMNIDRIVER_SCRATCH_DIR`, outside the cases root) or the command is refused
(code `scratch_root_not_supplied`). A single plan, step or run takes the native case
as it is, plus `--parallel` and `--input`; a study (`document:key` patches,
axes, `parallel`) goes in a sweep spec. `describe --entry <record>` takes no
study values; `sweep-plan` previews one.

`plan --strict` stages the case, writes `run_document.json` under
`launch.output_dir` and prints JSON: `status` (`ok`; `blocked` when the plan is
valid but its `environment_diagnostics` hold an error, as when the solver's shell
is not sourced; or `failed`), `entry`,
`resolved_entry`, `readiness_score` over the `simulation_audit` stages,
`workflow_diagnostics`, `command_diagnostics`, `environment_diagnostics`,
`plugin_diagnostics` and `run_document`, which carries the plan itself:
`launch`, `workflowDag`, `workflowState` and `expectedArtifacts`. `plugin_diagnostics` is
the stack's own check (`get_plan_diagnostics`): errors fail the plan, warnings
and notes never do. `plan --strict` exits 0 only for `ok`. For cardiacFOAM and cardiacSubstrateFOAM it compares the catalogue
with the scanned C++ (see "The C++ scan") and reports `unknown_sampled_field`
(see "Function objects") and `uncatalogued_case_dict_key` warnings; a key the
scan reads is reported once, as the `uncatalogued` note.

`run --strict` executes the steps until completion or failure and writes
`workflow_state.json` under the output directory and
`workflow_logs/<step>.attempt<N>.{stdout,stderr}.log`. `--max-total-attempts <N>`
caps step executions across the run (unbounded by default).

**`--entry` always starts over; `plan`, then `run`/`step --run-document`, is
the stateful path.** Every `plan`, `run --strict --entry` and
`step --strict --entry` stages the record's case again, replacing
`<scratch>/records/<name>` whole: a second `run --strict --entry` runs every
step again, and `step --strict --entry --step solve` after `--step mesh` finds
`mesh` pending again. To keep state, plan once and work on the staged case:

```bash
omnidriver plan --strict --repo <repo> --scratch-dir <scratch> --entry <record>
omnidriver run  --run-document <scratch>/records/<record>/run_document.json    # resumes
omnidriver step --run-document <scratch>/records/<record>/run_document.json --step <id>
```

`--run-document` takes the stack the plan recorded (the installed plugin and
repository of its launch command) when you pass neither `--plugin` nor
`--repo`. `run --run-document` resumes an existing `workflow_state.json`: a
`completed` state is replayed without invoking the solver (the output says
`"replayed": true` and has `"steps": []`), and a `failed` one exits non-zero
until `step --run-document ... --step <id>` reruns the failed step
(`attempt` increments). A resume is refused, naming what changed, when the
case inputs (including each workflow command's resolved path and digest), the
workflow, the stack's declared environment variables (`omnidriver env` lists
them) or the declared MPI launcher differ from the saved evidence. `PATH`
itself, a variable that only locates a file (the sourced file, `*_TREE`,
`*_TUTORIALS`) and every other variable are ignored. A step left `running`
by a process that was killed is failed as `workflow_step_interrupted` when the
run resumes (refused while any process of its group is alive) and keeps its
logs. SIGTERM and SIGINT to `run`, `step`, `sweep-run` or `check`, and a sweep
or conformance timeout, end the running step's whole process group; a repeated
signal kills it at once.

**`--fresh` is the explicit start-over for a run document or a sweep.** It is
refused with `--entry`/`--case`, which always restage. With `--run-document` it
clears the output directory (refused where that directory is the case, as it is
for a record: plan again); with `sweep-run` it clears `--output-dir` once the
spec has validated. It refuses a directory that does not hold an omnidriver
artifact (`workflow_state.json`, `sweep_manifest.json` or `run_document.json`)
at its top level, a symlink, the filesystem root, your home directory and a path
outside `OMNIDRIVER_ALLOWED_RUNS_ROOT` when set, but asks nothing: treat what
you point it at as disposable. A before/after comparison on one record starts
from `plan --strict --entry` or `run --strict --entry`, which restage.

Programmatic planning is the same contract:

```python
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan

# driver_context is keyword-only with no default, and cases_root and
# scratch_root are supplied: which semantics a plan is built under is never
# guessed. Any other key in `overrides` is a study value for this one case.
report = strict_plan(
    "singleCell",
    overrides={"cases_root": "<tutorials>"},
    scratch_root="<scratch>",
    driver_context=load_plugin_context("cardiacfoam"),
)
payload = report.to_json()
if payload["status"] != "ok":
    raise RuntimeError(payload)
```

### Running a case folder that is not a record

`--case <dir>` stands in for `--entry` when you hold a case folder that is no
record: one you wrote, or one `omnidriver build` produced.

```bash
omnidriver run --strict --plugin cardiacfoam --case <dir> --scratch-dir <scratch>
```

It builds an ad hoc record of one step, `run`, that runs the stack's declared
case entrypoint (`Allrun` for the OpenFOAM stacks), staged from `<dir>` into
`<scratch>/records/<dir name>`; `<dir>` is never written. The folder must hold
that entrypoint. `--case` is valid with `describe`, `catalog`, `plan`, `step`
and `run`, excludes `--entry` and `--cases-root`, and is refused by name where
the stack declares no entrypoint (openCARP).

Staging copies everything the folder holds except run output the stack names
(for OpenFOAM, its `case_runtime_conventions`). The ad hoc record declares
nothing generated, so a mesh the folder holds is kept, including one left by an
earlier in-place run: clean the folder, or let its `Allrun` regenerate the mesh.
A staged record case that lacks a path one of its steps consumes, and no
earlier step produces, is refused by name before anything runs.

A folder inside the repository supplied with `--repo` is staged at its
repository-relative depth (`<scratch>/records/<dir name>/cases/<dir name>`, say),
and a copy of the repository's declared `scripts` folder (without `__pycache__`,
so no step can write into the repository) sits beside it at its own relative
path, so a native `Allrun` that calls `$case_dir/../../applications/scripts/...`
finds the repository's layout; `check --regression` runs the native regression
script the same way. A folder outside the repository, or with no `--repo`, is
staged at `<scratch>/records/<dir name>`.

**The entrypoint's options.** Words after a bare `--` are passed to the
entrypoint, in order, as the case's `args`:

```bash
omnidriver plan --strict --repo <cardiacFOAM> --scratch-dir <scratch> \
  --case <cardiacFOAM>/tutorials/manufacturedSolutions/monodomainPseudoECG \
  -- -mesh hex -dim 1 -N 10 -field fda -dt 0.00892857
```

The run document records them as the one step's arguments
(`workflowDag.steps[0].args`), so `run --run-document` runs exactly that
command line. `args` is the ad hoc record's one axis, a list of words
(`describe --case <dir>` lists it); a word with whitespace is refused. A sweep
spec passes it as `args` too (see "Running a study: sweeps"). Words after `--`
are refused anywhere but `describe`, `plan`, `step` and `run` with `--case`.

**What the plan validates, and what it cannot.** The plan stages the folder,
applies the study's `document:key` patches, and validates that staged case: the
catalogue's keys, menus and rules, and the C++'s reads when the source is
supplied. It cannot see what the entrypoint writes from its options when it
runs. cardiacFOAM's manufactured `Allrun`s write `local/` (mesh size, time
step, field, verifier) after the plan, and the dictionaries include it, so the
values the solver reads for those come from the options, not the folder: a
patch to a key the `Allrun` rewrites from an option has no effect, and a bad
option value is refused by the `Allrun` itself (it exits 2 with its usage)
when it runs, not by the plan. A plan with options carries an info note
`entrypoint_options_unplanned` in `run_document.validation.diagnostics` saying
so. Pass a value through the option that sets it; patch only what no option
sets.

**Ranks.** A case folder's `Allrun` decomposes and launches its own solve, so
omniD does not rewrite its step. The rank count is the case's own
`system/decomposeParDict:numberOfSubdomains`, as for a record: set it with a
`document:key` patch in a sweep spec. Whether the `Allrun` runs in parallel at
all is its own option (cardiacFOAM's: `parallel`), passed after `--`.
`--parallel N` (or the study value `parallel`) states the count: the OpenFOAM
layer checks it equals `numberOfSubdomains` and the scheduler allocation, as
for a record, and the run document records it (`resolvedEntry.parallel`). It
does not add the entrypoint's option: `--parallel 6 -- parallel ...` runs on
six ranks, and `--parallel 6` without `parallel` records six ranks for an
`Allrun` that runs serial.

When an OpenFOAM `Allrun` fails, the step carries the solver's own error (read from
its `log.<application>`; see "Reading a failed strict step"). Fix the cause in
`<dir>` and run `--case` again: it restages from `<dir>`. Do not rerun in the staged
case: OpenFOAM's `runApplication` skips any application whose `log.<application>`
exists, so a rerun there repeats nothing until you delete that log (or restage).

### Executing an agent-authored RunDocument

`plan --strict` emits a complete `run_document` (RunDocument v3) in its JSON
output. An agent can persist that document, edit it (e.g. add or reorder
`workflowDag` steps, set per-step `retry_policy`), and execute the edited
document directly — the driver runs *your* document instead of regenerating
one from `--entry`:

```bash
# 1. Plan and capture the run document the planner produced.
omnidriver plan --strict --repo <cardiacFOAM> --scratch-dir <scratch> --entry singleCell > plan.json
python3 -c "import json; json.dump(json.load(open('plan.json'))['run_document'], open('run.json','w'))"

# 2. (optional) edit run.json — workflowDag, retry_policy, expectedArtifacts.

# 3. Execute the document. No --entry; --strict is implied by the document.
omnidriver run  --repo <cardiacFOAM> --run-document run.json
omnidriver step --repo <cardiacFOAM> --run-document run.json --step solve   # single step
```

`--run-document` is mutually exclusive with `--entry`, `--case` and
`--cases-root`. Before executing, the driver:

1. Loads and schema-validates the document. Any version but 3 is refused.
2. Checks the document's plugin identity against the selected stack.
3. Re-normalizes the supplied `workflowDag` and enforces the **command
   allowlist**: each step's command must be a known OpenFOAM/driver core
   command, a recognized case script (`Allrun`-family), an entry in the
   active plugin's utility manifests (`get_utility_manifests()`, declaring
   `produces`), or an executable installed under the loaded environment's
   `$FOAM_APPBIN`/`$FOAM_USER_APPBIN` (any core OpenFOAM app or your own
   compiled utility). Arbitrary non-OpenFOAM commands are rejected before
   anything runs. The installed applications are looked up in the
   environment the plan loads, not in omniD's own process, so outside the
   solver's shell only the core set, case scripts and declared utility
   manifests are accepted. A script in the supplied repository's scripts
   folder is accepted too, named relative to it.
4. Requires `launch.caseRoot` (an existing directory) and `launch.outputDir`;
   when `OMNIDRIVER_ALLOWED_RUNS_ROOT` is set, both must resolve under it.

If any of these produce an error-level diagnostic, the command prints
`{"status": "failed", "code": "run_document_invalid", "error": ..., "diagnostics": [...]}`
and exits non-zero **without
executing anything**. Otherwise execution, `workflow_state.json` resume,
retry/backoff, and `failure_context` behave exactly as for an `--entry` run.

**Command-boundary guarantees.** Steps run argv-style (no shell). A step's
working directory cannot escape `caseRoot`. Bare command names resolve via
`PATH` only — a case directory **cannot shadow** a trusted binary such as
`cardiacFoam`. Only recognized case scripts (`Allrun`-family), named bare
(`Allrun`) or as `./Allrun`, resolve to case-local files; arbitrary
`./script` and absolute-path commands are rejected by the allowlist. Note
this does **not** sandbox the code *inside* an invoked `Allrun` — running a
case means running its scripts, which is arbitrary case-authored code by
design. The trust model is local/single-tenant: it assumes `PATH` and the
`$FOAM_*BIN` variables are not attacker-controlled.

See [`SECURITY.md`](SECURITY.md) for the full trust model, output-location
contract, and the explicit list of what is and is not mitigated. What a stack
answers for a contract member no provider implements is
`omnidriver/core/provider_stack.py`'s `MEMBERS`.

## Running a study: sweeps

A study — values to change in a record's native case — goes in a sweep spec.
`sweep-plan` previews every case without running anything; `sweep-run`
additionally runs each. A one-case study is a one-value axis. A `sweep.json`
has two top-level objects:

- `"base"`: `entry` (the record) and `cases_root` (where its native case
  lives; a relative path is read against the root of the `--repo` repository, and refused by name without one), both required: a
  record has no ambient cases root, and the sweep commands refuse
  `--cases-root`. Or, in place of both, `case`: a case folder, run as
  `--case` runs it (relative paths read the same way). Every other key is a
  study value fixed across every case.
- `"sweep"`: `"mode"` (`"cross_product"` or `"zip"`), `"independent"` (axis
  name to list of values), and `"dependent"` (a list of
  `{"name", "derive", "of"}` entries for derived *labels only*; the registered
  derivations are `case_id_template`, which joins the named `of` values into a
  `caseId`, and `output_dir_name_template`).

Each `independent`/`dependent` name, and each `base` key other than
`entry`/`cases_root`/`case`, is a `document:dotted.path` key, one of the record's own
axes, its route selector (`mesh`), `parallel`, or a naming key (`caseId`,
`output_dir_name`). Anything else is refused up front, for the whole sweep.
A case folder's one axis is `args`, its entrypoint's options as a list of
words; give it in `base` or vary it, not both (two different option lists for
one step are refused per case).
`describe --entry <record> --cases-root <tutorials>` lists the record's axes
and keys.

`niederer2011` is a **tutorial record** (`records/niederer_2011.py`), a thin,
declarative pointer at the native case (`benchmarks/NiedererEtAl2011verification`). Its
study names real `document:dotted.path` keys and its own `dx`/`tetDx` axes
directly, in the case's own units (metres, seconds):

```json
{
  "base": {
    "entry": "niederer2011",
    "cases_root": "tutorials",
    "mesh": "hex"
  },
  "sweep": {
    "mode": "zip",
    "independent": {
      "dx": [0.0005, 0.0005, 0.0005, 0.0002, 0.0002, 0.0002, 0.0001, 0.0001, 0.0001],
      "system/controlDict:deltaT": [5e-05, 1e-05, 5e-06, 5e-05, 1e-05, 5e-06, 5e-05, 1e-05, 5e-06],
      "system/controlDict:endTime": [0.2, 0.2, 0.2, 0.08, 0.08, 0.08, 0.055, 0.055, 0.055]
    }
  }
}
```

This is the native study
`benchmarks/NiedererEtAl2011verification/setup/studies/cartesianConvergence/sweep_hex_convergence.json`:
Niederer et al. (2011)'s grid, Δx 0.5/0.2/0.1 mm × Δt 0.05/0.01/0.005 ms,
with `endTime` per Δx chosen so every probe has activated. Run it from
the native repository root:
`omnidriver sweep-plan --repo . --scratch-dir <scratch> --spec tutorials/benchmarks/NiedererEtAl2011verification/setup/studies/cartesianConvergence/sweep_hex_convergence.json`.

One case with study values is the same spec with one-value axes:

```json
{
  "base": {"entry": "niederer2011", "cases_root": "tutorials", "mesh": "hex"},
  "sweep": {"mode": "zip", "independent": {"dx": [0.0005], "system/controlDict:endTime": [0.2]}}
}
```

A case folder with options, ranks and edits, as a run kit states a row
(native `Allrun`, its options, checked edits, ranks). Here the one edit is the
rank count; the gradient is the `Allrun`'s own option, since it writes the
gradient scheme into `local/` and a patch of `gradSchemes` would have no effect:

```json
{
  "base": {
    "case": "tutorials/manufacturedSolutions/monodomainPseudoECG",
    "parallel": 12,
    "system/decomposeParDict:numberOfSubdomains": 12
  },
  "sweep": {
    "mode": "zip",
    "independent": {
      "args": [
        ["parallel", "-mesh", "tet", "-N", "10", "-seed", "1", "-field", "fda", "-gradient", "GaussLinear", "-dt", "0.00892857"],
        ["parallel", "-mesh", "tet", "-N", "20", "-seed", "1", "-field", "fda", "-gradient", "GaussLinear", "-dt", "0.00224215"]
      ],
      "caseId": ["GaussLinear_fda_N10", "GaussLinear_fda_N20"]
    }
  }
}
```

Each case is staged from the native case into `<output_dir>/cases/<case_id>/`
and committed there; the native tree is never written. A case folder inside
the `--repo` repository is staged at its repository-relative depth under that
folder, beside a copy of the repository's scripts, as `--case` stages it, so
its `run_document.json` is in the staged case, not at the top of
`<case_id>/`. That one folder is the
case. `sweep-plan` writes its `run_document.json` there, so each case can be
submitted on its own (`omnidriver run --run-document
<output_dir>/cases/<case_id>/run_document.json`, one job per case), and
`sweep-run` adds `workflow_state.json`, `workflow_logs/` and `case_record.json`
beside the case files. `--environment-source` given to `sweep-plan` or
`sweep-run` reaches every case's plan. A `caseId` dependent
entry becomes the case's directory name (validated for uniqueness and
path-safety); otherwise cases are named `case_0001`, `case_0002`, ... in
expansion order. A case that cannot be staged or planned fails alone, not the
whole sweep, in the refusal shape (below): its `code`, its `error` and, when
rules or the plan's error diagnostics refused it, `refusals`; the sweep's own
`code` is then `cases_failed`; a plan whose every non-ok case is blocked
(environment not ready) reports `status: "blocked"` and `cases_blocked`, exiting
non-zero like `plan --strict`. `sweep-plan` reports each
case's `status`, its `code` when not ok, `record_commit_status`, `unchanged_patches` (a patch that
already matched the case) and its full `plan`.

`sweep-run` plans and runs the cases serially, each as a child
`omnidriver run --run-document <output_dir>/cases/<case_id>/run_document.json`, and
records them in `sweep_manifest.json` (the shared `base_study`, and per case its
start time, its `sweep_outcome` and, when it failed, why). A case that did not complete
carries the child's own `error`, `environment_diagnostics` and `failure_context`
(with the failed step's diagnostics, such as `solver_entry_missing`) in its
summary and manifest entry (the manifest keeps the failed step's diagnostics and log
paths, not the log text). A sweep ended by SIGTERM or SIGINT marks its running case
`stopped` in the manifest, prints its report with `status: "failed"` and exits with the
signal's code; resume that case with `step`. A sweep does not resume across
invocations: an `--output-dir` that already holds a manifest is refused by
name, and `--fresh` clears the `--output-dir` (it must hold a
`sweep_manifest.json`; the spec is validated first) and starts over.
`--case-timeout-s <seconds>` marks a case that exceeds it failed (code
`case_timeout` in its summary), ends its running step too, and the sweep continues; `--max-cases`
(default 200) caps the expanded case count, checked before any case is
staged. Keep a failed output directory when diagnosing; cleanup is an
explicit, disposable-output action.

`--output-dir` defaults to `<scratch>/sweeps/<spec-name>`, which needs
`--scratch-dir` (or `OMNIDRIVER_SCRATCH_DIR`); with neither the command is
refused by name (code `scratch_root_not_supplied`) rather than writing into the
checkout (see `CLAUDE.md`'s scratch-root rule).

See `omnidriver/core/runtime/sweep_runner.py` for the full implementation.

## Running a record in parallel

A tutorial record declares its solve step
once, and serial is the default, as the native `Allrun` is. To run the solve
in parallel, ask for it; the solver's own layer knows how, and the code checks
the facts.

**The request.** One reserved study name, `parallel`, in a sweep's `base` or
as a sweep axis, or `--parallel` on the CLI (`describe`,
`plan`/`step`/`run --strict --entry <record>`, `sweep-plan`, `sweep-run`). The
flag is the same request from its own source: a job script adds it without
editing the study, and a flag that disagrees with the study's value is refused
by name, never merged. Absent or `false` is serial. A sweep
axis `"parallel": [false, true]` runs one case of each.

- `parallel: true` / `--parallel`: the solver layer finds N itself.
- `parallel: N` / `--parallel N`: states N. A layer whose case states a count
  refuses an N that differs from it; a layer whose case states none uses it.

What each layer does with it:

| stack | parallel form | where N comes from |
|---|---|---|
| OpenFOAM (cardiacFOAM) | `<solve>.decompose` (`decomposePar -force`) → `<solve>` as `mpirun -np N cardiacFoam -parallel` → `<solve>.reconstruct` (`reconstructPar`); the steps after the solve (`postProcess -latestTime`) run on the reconstructed case | the staged case's `system/decomposeParDict:numberOfSubdomains`, read as the run will see it. Set N with that study key; `parallel: N` must equal it, or the plan is refused naming both. The decompose step consumes the dictionary, so provenance fingerprints it |
| openCARP | `<solve>` as `mpirun -np N openCARP ...`; outputs keep their names, node order and location (`docs/solver-learning/opencarp.md` I7) | the scheduler's allocation for `parallel: true`, or the `N` you supply. `true` outside a scheduler is refused. The `mpirun` first on PATH must be the launcher of the MPI openCARP was built against; preflight refuses another MPI's (`opencarp_mpi_launcher_mismatch`, I2, I5) |
| TorchCor | none: it has no MPI, and its one record, `nversion`, is `serial_only` | — |

A record whose solve has nothing to split across processes declares itself
`serial_only` (cardiacFOAM `singleCell`, one cell; `describe` with no `--entry`
lists it), and a request for `parallel` on it is refused by name when it is planned.

`describe --entry <record> --parallel` previews the form before anything runs:
`record_preview.workflow_commands` shows each step's command line, with N as
the request alone would make it, and `record_preview.parallel` the request. A
run's document carries `resolvedEntry.parallel` (`{"requested": ...,
"allocation": ...}`), and its DAG differs, so a serial and a parallel run of one
case are told apart in provenance. A serial run's document has no
`resolvedEntry.parallel`.

**On a scheduler.** omniD reads the allocation from one declared place,
`SLURM_NTASKS`, only when a run asks for parallel (a scheduler's allocation is
an ambient fact: CLAUDE.md, "supplied versus discovered"). It never overrides
the case, and the case never overrides it: when they disagree the plan is
refused by name, and you change one of them. `run --run-document` compares
each launcher step's process count with the allocation it is run in before
anything starts, so a plan made on a login node or under another allocation
is refused (`allocation_mismatch`). The solve runs under the launcher the
stack declares (`omnidriver env`'s `launcher`); a stack that declares none
refuses a parallel run by name.

- OpenFOAM: make `numberOfSubdomains` equal the allocation. Put it in the study
  (`"system/decomposeParDict:numberOfSubdomains": 64`), or request
  `--parallel N` equal to what the case says.
- openCARP: `--parallel` with no count uses the allocation.

A Slurm job script for a sweep:

```bash
#!/bin/bash
#SBATCH --ntasks=64
#SBATCH --time=12:00:00
source /path/to/OpenFOAM/etc/bashrc            # the solver's environment, as for a serial run
export OMNIDRIVER_SCRATCH_DIR=$SCRATCH/omnid    # staging is supplied, never invented
# The study sets system/decomposeParDict:numberOfSubdomains to 64 (or the
# agent writes it into base); the job adds only the request:
python -m omnidriver sweep-run --plugin cardiacfoam --spec niederer_dx0.1.json \
    --output-dir $SCRATCH/niederer_dx0.1 --parallel
```

`mpirun` inherits the allocation from Slurm. For openCARP the same script
drops `source` and puts openCARP's own MPI launcher first on `PATH`. A case
whose count disagrees with `$SLURM_NTASKS` fails at plan time, before any
solver starts, naming both numbers.

A case folder (`--case`, or a sweep's `base.case`) is the exception to the
form: its `Allrun` decomposes and launches its own solve, so the OpenFOAM layer
checks N and keeps the step as it is (see "Running a case folder that is not a
record").

**Refused by name:** a stack with no parallel form (`get_parallel_steps`); a
record whose selected steps run no declared solve command
(`get_solve_step_commands`) or case entrypoint; `parallel: null`; OpenFOAM given a count that differs from
`numberOfSubdomains`, or a case with no `numberOfSubdomains`; openCARP given `true` with no allocation, or
a count that disagrees with one; a malformed `SLURM_NTASKS`; `--parallel` with
`--run-document`.

## Polling a long-running run

For a run that takes minutes, prefer the async-friendly polling pattern,
against the real run-state file:

```python
import json
import time
from pathlib import Path

state_path = Path("<output_dir>/workflow_state.json")
while True:
    state = json.loads(state_path.read_text())
    if state["status"] in {"completed", "failed", "skipped"}:
        break
    time.sleep(15)
```

`workflow_state.json` is written by the strict workflow orchestrator and
updated after every step, so the read above is safe at any instant.

## Reading a finished sweep

`build_sweep_context` (`core/runtime/case_records.py`) reads the sweep's own
record (`sweep_manifest.json`) and returns one `SweepContext`: each case's
status, resolved axis values and `workflow_state_path`. A case's status is what
its own `workflow_state.json` says now (`not_run` when no workflow was started), so a
case a later `step` completed is completed for `compare`; the manifest keeps only
what the sweep observed, as `sweep_outcome`. A case's `case_record.json` holds its
identity and locations (relative to its own folder), never a status. Core never inspects
solver output. If an agent needs deeper reasoning than the flat summary, it
reads one case's `workflow_state.json` from the path the `SweepContext` records
for it.

### Post-processing utilities

`omnidriver.postprocessing` is the generic plotting and table helpers the
native post-processing scripts import directly (`style`: `apply_plotly_layout`,
`write_plotly_html` and the matplotlib helpers; `plotting_common`;
`table_writer`: `TableWriter.write(rows, output_dir, filename_stem, label, entry, units=None)`). Nothing in it knows a solver:
a reader of a solver's output belongs in that solver's package. Core's own
plan/run/sweep-run path never imports it, and nothing discovers or invokes a
script automatically; a caller runs its own post-processing script by hand
and may use these utilities from it.

## Verifying outputs

Strict planning predicts artifacts before launch and assigns artifact ids to
workflow steps when catalog coverage is available. The strict step/run path
reconciles claimed artifact ids against on-disk files after each step. If an
expected artifact is missing, the step automatically fails with a `missing_artifacts` code.

### Reading a failed strict step

When `run --strict` fails or a `step --strict` ends `failed`, the printed JSON
carries a top-level `failure_context` object for the failed step:

- `step_id`, `attempt`, `exit_code` — identity of the failed attempt. Note
  `exit_code` may be `0` even on failure (e.g. `missing_artifacts`): the
  contract is **status-driven**, never exit-code-driven.
- `diagnostics` — the diagnostic codes the runner emitted. A step that exits
  `0` is also read in the solver's own logs: an OpenFOAM stack reads each
  `log.<application>` the step wrote and reports a `FOAM FATAL` message as
  `solver_entry_missing` (a missing key, with its dictionary) or
  `solver_fatal_error` (the message), where `runApplication` hid the exit code.
- `stdout_log` / `stderr_log` — paths, for a full read.
- `stdout_tail` / `stderr_tail` — the last `--tail-lines` lines (default 200) of
  each log, bounded to 64 KiB.
- `stdout_truncated` / `stderr_truncated` — whether content was dropped.

The driver surfaces raw tails and status only. It does **not** judge convergence
or pick a fix — interpretation and remediation are the agent's job. The loop is:
read `failure_context` → write the fix as `document:key` patches and apply them
with `step --run-document <doc> --step <id> --apply <patches.json>` (below),
which reruns the failed step (the `attempt` counter increments).

To shorten that loop, `failure_context` also carries a
`candidate_remediations` array — **suggestions only**, the agent applies them.
Each entry has `diagnostic_code`, `driver_path`, `change` (a human-readable
transform, descriptive), `rationale`, `source` (`"static"`), and `confidence`. A
hint with an empty `driver_path` is advisory. The ladder emits static,
diagnostic-code-keyed hints; when one matches, it points the agent straight at
the failure. When none matches, the array is empty and the agent reasons from
`failure_context` and the catalog. For numerical control such as `deltaT`, the
per-ODE stability limit is the anchor: around `1e-6` s for biophysical
(Hodgkin-Huxley-style) ionic models and around `2e-5` s for phenomenological
models.

To apply a chosen fix mechanically, write the same `document:key` patches a
study takes, as one JSON object, and run it against the staged case the plan
wrote (`--apply` needs `--run-document`, because `--entry` re-stages the case).
The step must be `pending` or `failed` with its dependencies completed, or the
command is refused before anything is written, so run the earlier steps first:

```
omnidriver plan --strict --repo <cardiacFOAM> --scratch-dir <scratch> --entry singleCell
omnidriver step --run-document <scratch>/records/singleCell/run_document.json --step mesh
echo '{"constant/electroProperties:singleCellSolverCoeffs.tissue": "epicardialCells"}' > patches.json
omnidriver step --run-document <scratch>/records/singleCell/run_document.json --step solve --apply patches.json
```

Each patch goes through the record's own key validator and typed comparison,
so a key the catalogue lacks is accepted exactly when the C++ reads it, a
patch that changes nothing is reported `unchanged` and writes nothing, and the
whole set commits in one `commit_case_write` that rolls back its own
failure, an edit after which the stack's rules refuse the case and one whose
replan changes the workflow. When every patch is `unchanged` a step that has
run is not rerun and no attempt is spent: the output's `status` is `unchanged`
and the exit code is non-zero, the step still being failed. A step that never
ran is run. A name that is not a `document:key` (an axis or reserved name)
changes the plan, so it is refused: plan again with it. The step then reruns
(`attempt++`), the JSON carries `applied_patches` and `artifact_reconciliation`, and one record per attempt is
appended to `remediation_history.jsonl` under the output directory. If the
process is killed mid-edit, the next `step`/`run` of that case is refused
("an edit of this case was interrupted (<paths>); plan again"): plan again,
which restages the case.

**Derived and removed keys.** A record may derive keys from what a study
states, as its native script does when it is not given them
(`TutorialRecord.derivations`, listed by `describe --entry` under
`record_surface.derivations`). A derived value is a patch that `yields`: a study
key on the same slot replaces it, and the plan's patches mark it `derived`. For
example, cardiacFOAM's manufactured records derive `deltaT` from `numberCells`
and `endTime`, and `writeInterval` from `endTime`, as `Allrun -N`/`-endTime` do;
a study that states `deltaT` keeps its own. An axis may also remove a key
(`AxisPatch.removes`), as a native script's removal does: a 1D or 2D pseudo-ECG
or eikonalECG study removes the 3D-only `ecgDomains`. A study key beneath a
removed key has no effect, and the plan says so with an info note
`study_key_removed_with_parent` naming both.

**Derived constants are not overridable.** Some models expose constants that are
*computed* from other (user-facing) constants at `initConsts` — e.g. the
Land-Niederer active-tension transition rates (`AC_k_uw`, `AC_k_ws`, `AC_k_wu`,
`AC_k_su`, `AC_cds`, `AC_cdw`, `AC_ktm_block`, `AC_A`, `AC_XSSS`, `AC_XWSS`,
`AC_fPKA_TnI`, `AC_PKAForceMultiplier`). The active-tension catalog deliberately
omits these from its `constants` list, and overriding one has no effect (the
solver recomputes it from its inputs). To *change* such a quantity, override the
user-facing constants it derives from. An agent may still **reason about** derived
values (e.g. predict how halving `AC_dr` shifts `AC_k_su`) — just don't try to set
them directly. (Note: the ionic catalog, which is auto-generated from the full C++
constant enum, *does* list derived constants; the same rule applies there — listed
≠ overridable.)

`run --strict` and `step --strict` already compare predicted artifacts to
on-disk reality after every step/run -- no separate file to read. The
printed JSON payload carries an `artifact_reconciliation` object, built by
`reconcile_artifacts()` (`core/runtime/reconciler.py`):

```python
payload = json.loads(run_strict_stdout)  # the JSON run --strict prints
reconciliation = payload["artifact_reconciliation"]
print(reconciliation["matched_count"], "/", reconciliation["predicted_count"])
for artifact in reconciliation["artifacts"]:
    if artifact["status"] == "missing" and not artifact["optional"]:
        print("  warning missing required:", artifact["artifact_id"])
```

Missing-but-optional artifacts are not errors. They only appear under specific
configurations, for example probes that were not enabled.

## Comparing results as quantities

Once two runs' declared artifacts hold quantities a plugin's reader understands
(`get_artifact_value_reader`), `omnidriver compare` compares them, so an agent
never parses solver output itself. Core reads nothing on its own, converts no
frame and infers no pairing: which runs, which artifact of each, where to
sample, which reference, which pairs and the tolerance all come from the
request (`omnidriver/schemas/quantity-comparison.schema.json`), which is
validated before anything is read.

```bash
omnidriver compare --comparison-request request.json --report report.json
```

What the request must state, before either run is read:

- **`points`** are written in the reader's frame and unit, never the
  reference's. Orienting a reference into a reader's frame is the agent's own
  step. A reader that takes points (`takes_points`, openCARP's) samples there;
  one that samples where it chooses (cardiacFOAM's) treats them as the
  expected location, checked against the `sampled_at` it reports. Either way
  `max_sampling_offset` is required, with no default, in the unit of `points`.
  It is one number for every point, or an object giving each point its own
  bound and naming exactly the points of `points.at` (a missing or extra name
  is refused before any read); a run whose reader lands off a mesh node at one
  point can then loosen that point alone. The report's run block records the
  bound given, converted to the reader's unit.
- **`both_not_reached`** is `"agree"` or `"fail"`, with no default: it decides
  whether a pair whose sentinel (such as `-1`) resolves on both sides fails
  the report.
- **`tolerance`**: `kind` (`absolute` or `relative`), `value`, `rationale`.
- **`pairs`**: which `(run, quantity)` compares against which, under which
  reference label.
- Relative paths resolve against the request file's own directory.

The report is written once, read-only, to a path that must not exist; a
changed request is a new report, and the request's digest is recorded in it.
`compare` exits 0 whenever a report is written, whatever its `status`: read
the report's `status`, not the exit code. Exit 1 means the request was refused
(malformed, an existing report path, ...), with an `error` in the JSON, every
problem found as the `errors` list, and no file. Core cannot verify that the request was written before the results were
seen; that is the agent's discipline.

Each pair in `metrics` has a `status`: `within_tolerance`,
`outside_tolerance`, `both_not_reached` (a sentinel is resolved before any unit
conversion and never converted), `reached_on_one_side`, `sampled_off_point`, or
`not_evaluated` (a `reason` says why: the case did not complete, no reader for
the format, a missing artifact, a reader error, or no reported location to
check). Each point of a run is read on its own when the run's batch read is
refused, so one point the reader cannot place is `not_evaluated` and the run's other
points are still compared. Each side shows its `value`, `unit`, `sampling_rule`, `sampled_at`,
`requested_at` and `sampling_offset`, each with its unit, so a wrong pairing or
frame is visible in the report. The overall `status` is `failed` when any pair
is outside tolerance, reached on one side, sampled off point or, with
`both_not_reached: "fail"`, not reached on both; `unavailable` when a pair
could not be evaluated or no pair is `within_tolerance`; `passed` otherwise.

`quantities.experiment_comparisons(report_path, sweep_output=...)` builds the
comparison requests for every case of one sweep the report names, for
`experiments.inspect_sweep_experiment(..., comparisons=...)`. Core verifies the
association itself (`association_status`) from the run's recorded digests.

### Comparing two solvers on the Niederer benchmark

`benchmarks/niederer2011.json` against each solver's `niederer2011` record is
the worked case (`omnidriver check`'s C13 and C14; evidence in
`docs/solver-learning/cardiacfoam.md` section X). Core does none of these steps.

1. **Orient each solver from its own native files.** cardiacFOAM's stimulus
   corner is in `constant/electroProperties`, the slab in `system/blockMeshDict`
   and the points in `system/Niedererpoints`: against the reference's frame,
   x = a, y = c, z = 7 mm - b, and probe k is P(k+1). openCARP's frame is the
   reference frame (`docs/solver-learning/opencarp.md` F3).
2. **Run both at the same resolution, long enough to reach every point.** The
   `dx` axis is in metres for cardiacFOAM and µm for openCARP (each axis's
   `unit` in `describe --entry`'s `record_surface.axes`); the native
   cardiacFOAM `endTime` reaches only P1. Each solver is its own `sweep-run`
   with its own `--output-dir` and `--scratch-dir`.
3. **Write each side's points in its solver's frame and unit**: openCARP's in
   mm, the reference's own; cardiacFOAM's in metres from `Niedererpoints`, as
   expected locations, with `max_sampling_offset` 0 (its reader requires
   `interpolationScheme cellPoint`).
4. **Pair explicitly**, taking each side's `artifact_id` from its run
   document's `expectedArtifacts` by format (`opencarp_lat_per_node`,
   `cardiacfoam_activation_probes`).
5. **Pre-register, then compare, then read the report.** A `failed` status
   between two discretisations is a finding to report, not a request to
   retune.

`benchmarks/niederer2011/` holds the reference, openCARP's study, the
pre-registered requests for the paper's full grid and a README naming each
solver's Δx, Δt and end-time keys.

## Verifying against a manufactured solution: `omnidriver-verify`

A benchmark is judged against references, and spread is a result. A
verification problem checks a solver against an exact solution: model parity
and convergence order. `omnidriver-verify` holds the problems as data
(`omnidriver.verifier.problems`, one TOML each) and answers in JSON; a refusal
has the shape and codes above, and a check that fails exits 1.

```bash
omnidriver-verify problems                                  # id, title, dimensions, mesh_progression
omnidriver-verify show fda_monodomain                       # the whole definition
omnidriver-verify residual fda_monodomain                   # the exact fields in the problem's own equations
omnidriver-verify cell-model fda_monodomain --model model.json
omnidriver-verify norms fda_monodomain --values field.json
omnidriver-verify compare fda_monodomain --results a.json b.json [--temporal]
```

- `residual` and `cell-model` need the `symbolic` extra (sympy); without it
  they refuse with `required_check_unavailable`. Each answers `{problem,
  equation, status, dimensions}`, with one entry per dimension holding its
  residuals, source, boundary, initial values, derived constants and
  parameters, each `passed` or `failed`.
- `cell-model` is gate 1 on a generated cell model: `model.json` holds
  `rates` (one per state), `Iion` and `parameters` in the problem's names, and
  optionally `pde_parameters` (what the solver's PDE was given) and
  `fixed_capacitance`.
- `norms` takes `{dimension, field, time, points, values, weights}`: the
  solver's field at its own points, in the problem's units. `weights` is a
  list, or the weight the problem names for the solver's discretisation
  (`norms.weight`): `{"weight": "cell_volume", "cells_per_axis", "edge"}` for
  a finite-volume solver at cell centres, `{"weight": "nodal_control_volume",
  "elements", "element"}` for a finite-element one at nodes (`element`
  `structured` or `tetrahedron`). It answers `norms`, each of the problem's
  kinds (`L1`, `L2`, `Linf`), normalised by the total weight.
- `compare` tables each solver's errors per level, with observed and stated
  orders (`rows`). A result is `{solver, problem, mesh, stated, levels}`, each
  level `{dimension, cells_per_axis, dt, steps, errors}` on the problem's
  refinement ladder. `--temporal` tables the problem's time-step ladder
  instead, from one JSON per solver configuration and reference (`solver,
  problem, configuration, reference, stated, levels`), with orders in dt.

Running the solver at each level, reading its field and choosing what to
compare are the agent's.

## The entries of one dictionary: `omnidriver catalog`

```bash
omnidriver catalog --plugin cardiacfoam --entry niederer2011 --cases-root <tutorials> \
    --document constant/electroProperties --key monodomainSolverCoeffs.ionicModel
```

It prints the record's key catalogue as JSON in full detail: every key
`describe` sorts into `record_surface`'s tiers, the ones the record-key
validator refuses by.
`--document` and `--key` filter it, and both are optional. A concrete key
such as `stim[0].start` finds its `stim[Int].start` template. Each entry
names its `document`, `key`, `value_kind` and `description`. cardiacFOAM and
cardiacSubstrateFOAM entries add `driver_path`, `unit`, `menu`, `typical_value`,
`default` (stated only for a few selectors, so an absent key reads as it),
`applicable_when` and `source_refs` (C++ files). An enum's `menu_attributes`
state facts about each value: on the fvSchemes tables and cardiacFOAM's
`solutionAlgorithm`, `batchedIntegrator` and `timeCouplingScheme`, its
`formal_order`, where that order is stated (`stated_by`) and how it was
settled (`settled_by`). openCARP entries add `default` (or
`default_expression` when `+Help` gives a C expression), `minimum`,
`maximum`, `menu`, `menu_labels` (what each integer code means) and
`source_refs` (the binary's `+Help`).

`cxx_source` says whether the C++ was read. The source root is supplied,
never discovered. For cardiacFOAM it is `$OMNIDRIVER_NATIVE_TUTORIALS/../src`,
and for cardiacSubstrateFOAM `$OMNIDRIVER_CARDIACSUBSTRATE_TREE/..`; the plugin profile's
`cxx_mapping.source_root` declares both. When the root is supplied, the
stack's scanner runs. Every entry whose values a C++ runtime-selection table
registers (every `ionicModel`, say) then carries them as `cxx_values`.
Without the root a plan notes `plugin_cxx_source_not_supplied` and scans
nothing. openCARP has no C++ mapping (`cxx_source: null`): its catalogue is
generated from the binary.

## The C++ scan: `omnidriver scan` and `catalog --uncatalogued`

The scan (`omnidriver.openfoam.dict_keys_scanner`) reads every dictionary
read in the C++: the key, the method (`get<T>`, `lookupOrDefault`, `found`,
`subDict`, ...), the type, the default, the sub-dictionary scope below the
dictionary it starts from (a parameter, a member, `this` or a literal
`IOdictionary` document), and the selection-table names of the class that
reads it. It also records which dictionary each call passes to which
parameter. A read whose receiver it cannot show to be a dictionary is listed
as unresolved, never guessed. The scan is cached under the scratch root,
keyed by a digest of the `*.C`/`*.H` files and of the scanner itself: every
plan recomputes the digest and rescans only when either changed, and an
unreadable or altered cache file is rescanned.

Every plan lists, in its run document's `solverProvenance`, each solver it uses
and each build of it the run runs: path, digest, and the source it was built
from. How that source is known is the solver's: a wmake build (cardiacFOAM,
cardiacSubstrateFOAM) through the build record `omnidriver build-record --repo <src>`
writes beside the products after `./Allwmake` (`recorded`); openCARP from its
own `-buildinfo` tag and hash (`self_reported`); TorchCor from the editable
package the stack's `python3` imports (`live`). `build-record` credits the
repository only with products whose file changed since their last record: a
product not rebuilt since another worktree recorded it keeps that record and is
listed under `kept`, with the repository it names. With no build of the
repository where the environment says it is built (outside the solver's shell,
say), it refuses as `nothing_built`. A build recorded from other
source than the supplied repository gets a `stale_build` warning naming both
repositories, commits and digests; a build nothing identifies gets a
`build_source_unknown` note. Neither blocks a plan.

The builds a plan lists are the ones its run executes: the binaries its steps run,
found in the environment the plan loads, and every library those binaries load,
followed as the dynamic loader resolves them in that environment (`otool` on macOS,
`ldd` on Linux). A library of the repository is listed and judged like its binaries;
a library from outside both the repository and the OpenFOAM install (another
project's model library, say) is listed under `<solver> (linked libraries)` by file
and digest, with no source, so a run names which build of it was loaded.

A plan loads its own environment (`--environment-source`, else the bashrc), so a
shell that put another build first on `PATH` does not change what runs. When the
shell and the loaded environment find a build at different files, the plan warns
`build_differs_from_shell`, naming both, and `build-record` refuses
(`build_environment_mismatch`) instead of crediting binaries a plan would not run.
`build-record` takes `--environment-source` as a plan does.

### Making a build omniD uses

One build folder per source state, each with the environment file that selects it:

```bash
# env.sh, beside the build: OpenFOAM, then this folder's products first
source <OpenFOAM>/etc/bashrc
export WM_PROJECT_USER_DIR=<build folder>
export FOAM_USER_APPBIN="$WM_PROJECT_USER_DIR/platforms/$WM_OPTIONS/bin"
export FOAM_USER_LIBBIN="$WM_PROJECT_USER_DIR/platforms/$WM_OPTIONS/lib"
export PATH="$FOAM_USER_APPBIN:$PATH"
export DYLD_LIBRARY_PATH="$FOAM_USER_LIBBIN:$DYLD_LIBRARY_PATH"   # macOS

source env.sh
(cd <solver repository> && ./Allwmake)
omnidriver build-record --repo <solver repository> --environment-source env.sh
omnidriver plan --strict --repo <solver repository> --entry <record> \
  --scratch-dir <scratch> --environment-source env.sh
```

The plan's `solverProvenance` then lists every build as `recorded` with
`matchesRepository: true`. Building every branch into one shared folder overwrites
one build with another, library by library; a folder per source state keeps each
build whole and its record true.

The catalogues stay the source of truth, and a key that appears in or
disappears from the C++ never fails a plan. A plan compares them with the scan:
- a key, sub-dictionary, menu value or selection table the C++ reads and the
  catalogue lacks is a `plugin_catalog_uncatalogued` note whose `detail` is
  what was scanned (type, default, whether it is required, where, and the
  `entry` arguments to write the catalogue entry from). A literal the C++ compares a
  value against is a menu value, except a test against the read's own default
  in a function that accepts any other value: that asks whether the key is
  unset;
- a catalogued key the C++ no longer reads is a `plugin_catalog_unread` note
  ("catalogued; the supplied C++ no longer reads it"), and a case or study that
  sets it gets an `unread_case_dict_key` warning saying it has no effect;
- a catalogue claim the C++ refutes is a `plugin_catalog_disagreement` warning
  stating both sides: a type the C++ reads differently, a menu value no table
  registers, a required key the C++ gives a default, an optional key the C++
  requires, or a catalogued `default` the C++ reads differently (literals are
  compared as numbers, switches or words; an expression is not compared). A read counts against an entry only when it agrees with the entry
  beyond the final name, or is in a file the entry cites, so a same-named key
  elsewhere disagrees with nothing.

The C++ wins when a value is judged: a study's value is checked against the
type the C++ reads the key as, and an enum value outside the names the C++'s
selection table registers refuses the case. Only an invalid value refuses.

A study may set an uncatalogued key at exactly the path where the C++ reads
it, even when the case does not hold it yet: a validated key is written with
an upsert. The scan places a dictionary from the catalogued keys read on it
and from the calls that pass it along; a key at another path, or read only
through a dictionary the scan cannot place, is refused, and the refusal says
where the C++ does read it. The value is checked against the scanned type.
A model a scanned selection table registers but the catalogue's menu lacks
(a new `ionicModel`, say) is accepted the same way.

```bash
omnidriver scan --plugin cardiacfoam --scratch-dir <dir>        # rescan, print a summary
omnidriver catalog --plugin cardiacfoam --uncatalogued         # every uncatalogued read, with its entry arguments
omnidriver catalog --plugin cardiacfoam --unread               # every catalogued key the C++ no longer reads
```

`catalog --uncatalogued` lists each uncatalogued read with its type,
`value_kind`, default, scope and source location: what an agent needs to
describe it and add it to the catalogue. A suggested entry's `source_refs`
are relative to the repository when the scanned root is its declared
`source` (`repository.source_prefix`), and to the scanned root otherwise.

Both commands also compare each utility manifest with the command line its
C++ declares (the utility found by its `Make/files`; its `addOption`,
`addBoolOption`, `addArgument` and `getOrDefault` literals), under
`utility_manifests`: `compared`, then either `reason` (no manifests, no
scanner, or no `--repo`) or `findings` and `not_built`. `--uncatalogued` lists
an option the manifest lacks (`uncatalogued`) and a default or positional
count stated differently (`disagreement`); `--unread` a flag the C++ never
declares. A strict plan reports the same for each utility its DAG runs, and
none of it fails a plan. Each plugin's
`dict_key_allowlist.json` records what the scan cannot establish:
`unseen_reads` (catalogued keys read outside the source, such as by
OpenFOAM's `Foam::Time`, or through a non-literal key) and, for
cardiacFOAM, `runtime_selection` (which table each enum's menu comes from).

## A solver's shell: `omnidriver env`

```bash
OPENCARP_MPI_BIN=/usr/local/lib/opencarp/lib/petsc/bin DYLD_LIBRARY_PATH=/opt/homebrew/lib \
HYDRA_IFACE=lo0 omnidriver env --plugin opencarp
```

Each plugin's manifest declares its environment: the variables you supply
(each with why it is needed and whether it is required), the file to source,
the directories to put first on `PATH`, and its MPI launcher. The OpenFOAM
layer declares one shell for cardiacFOAM and cardiacSubstrateFOAM. `env` reads only
what is set; it never searches the disk, except that OpenFOAM's
`OPENFOAM_BASHRC`, when unset, is resolved in the order `plan` and `run` use
(see "Environment preflight" below). It prints JSON with:
- each variable, set or unset, with its value;
- `shell_prefix`, the bash commands in the one safe order: source first, then
  every export (macOS strips `DYLD_*` when bash starts), then `PATH`;
- the launcher `mpirun` resolves to after that prefix: path, real path and
  version;
- every authorized command's path, or `null`;
- `preflight`: the stack's own preflight on that environment, over its solver
  command;
- `parallel`: the same preflight over a 2-rank solve, reported on its own
  (`ranks`, `status`, `diagnostics`). A failed `parallel` turns an `ok`
  `status` into `degraded`, never `failed`: a serial-only user needs no
  working launcher;
- `host`: the machine before anything runs: host name, OS, CPU, core count
  and the ambient `SLURM_*`/`OMP_*` variables, so a laptop and a cluster
  allocation are told apart.

Run commands behind the prefix: `bash -c '<shell_prefix> omnidriver run ...'`.
It exits 0 for `ok` and `degraded`, and 1, with the refusal named, when a
required variable is unset or the serial check fails. Each solver's shell puts
only its own MPI first, and a launcher from the other MPI is refused
(`openfoam_mpi_launcher_mismatch`, `opencarp_mpi_launcher_mismatch`). Every
step a run executes records the same `host` in `workflow_state.json`, under
`steps[].host`, with the declared variables and, under a launcher, its path,
version and rank count.

## Checking a solver you are working on: `omnidriver check`

```bash
omnidriver check --repo <cardiacFOAM> --scratch-dir <dir> --record singleCell --checks C1,C4,C6 \
  --benchmarks <omnidriver>/benchmarks
```

`check` runs the conformance checks C1 to C14, and with `--regression` the
record's native regression script (the one its case-file rules name) in a copy
under the scratch root, against the solver your shell holds, and prints the
verdicts as JSON, each `passed`, `failed` or `not_applicable` (the check verifies
nothing for this record: C12 with no step declaring an output format, C13 and C14 with
no declared quantity, C13 for a serial-only record), with the three counted
apart in `summary`; each record's `verified` lists the checks that passed, so a
record whose status is `passed` shows what it actually verified. C14 checks the mechanism (sweep, compare, attach), never that
the two resolutions agree. It **reports and gates nothing**: the exit code is 0
whenever the checks ran, and a failing check is the report doing its job. Each record
declares how it is exercised briefly (`TutorialRecord.conformance`: a short
study, a patch, a sweep and, for a record that compares against a benchmark, the
quantity C13 and C14 compare); a record that declares none is reported
`no_study`. A record whose commands are not on `PATH` is `not_run`, naming them
(each a `program_not_on_path` diagnostic whose `field` is the program): run
from the solver's shell (`omnidriver env`). A record that needs a supplied
input takes `--input NAME=PATH`, as in a plan. The native tree is never written:
a check fails if anything under the cases root changed while it ran.

### Every native study: `check --studies`

```bash
omnidriver check --repo <cardiacFOAM> --scratch-dir <scratch> --studies <cardiacFOAM>/tutorials \
  --environment-source <env.sh>
```

In place of the conformance checks, `check --studies DIR` plans every sweep
spec under `DIR` as `sweep-plan` does. A sweep spec is any `*.json` under `DIR`
holding a JSON object with `base` and `sweep`; any other JSON file is left out,
and one that is not readable JSON is reported (`spec_unreadable`). `DIR` is
supplied, never searched for, and omniD names no layout inside it: pass the
tutorials folder for every study, or one tutorial's folder for its own. Each
study is staged into `<scratch>/studies/<its path under DIR, less .json>`; a
scratch root inside `DIR` is refused, and nothing is written outside it. The
report lists each study's `status` (`ok`, `blocked` or `failed`, as
`sweep-plan` would exit) with its `code`, its `case_count`, and each case's
`status`, with the `code` and `error` of a case that is not ok; `summary` counts
studies and cases. It reports and never gates: the exit code is 0 whenever the
studies were planned, and a refused study costs that study alone. It takes
`--plugin` or `--repo`, `--scratch-dir`, `--input`, `--environment-source` and
`--max-cases`, which reach every study's plan.

## Discovering what's valid

Every answer below is a command, not a module to import. Each prints JSON, and a
command a caller got wrong prints one shape, `{"status": "failed", "code": ...,
"error": ...}`, on stdout with exit 1 (`--help` is argparse's own text). A
refusal by rules adds `refusals`, one plan diagnostic per broken rule
(`{level, code, message, source, field, detail}`: `source` the document, `field`
the dotted key or the axis), whose `detail.rule` is the declaration it broke
(`{"exclusive_minimum": 0}`, `{"menu": [...]}`, `{"required_when": {...}}`);
`detail` is `null` when `code` names the rule. A bound is always a number
(`minimum`, `exclusive_minimum`, `maximum`); a bound the solver states as an
expression of other parameters is a string under its own key
(openCARP's `{"maximum_expression": "tend"}`). `code` is one of these
(`omnidriver.core.refusal.CODES`):

| code | meaning |
|---|---|
| `usage` | a command-line flag or argument is wrong or missing |
| `unknown_record` | no record of the stack has the --entry name |
| `unknown_key` | a study key the solver's catalogue does not declare and its C++ does not read there |
| `unknown_document` | a study key names a document the solver does not read |
| `catalog_rule` | a study value breaks its catalogue entry's rule (refusals[].detail.rule) |
| `axis_rule` | an axis value breaks the axis's kind, bound or menu, or the axis refused it |
| `case_rule` | the resolved case breaks the stack's case rules (one refusal per rule) |
| `shadowed_key` | a study key spells, as a pattern, a key its document already holds literally, so the solver would never read it |
| `cases_failed` | a sweep ran or planned, and at least one case failed; each case carries its own code |
| `cases_blocked` | a sweep planned, and every case that is not ok is blocked (a valid plan whose environment is not ready) |
| `benchmark_unreadable` | a --benchmarks reference could not be read or is not a point reference |
| `scratch_root_not_supplied` | an operation that stages needs --scratch-dir or OMNIDRIVER_SCRATCH_DIR |
| `scratch_root_inside_cases_root` | the supplied scratch root lies inside the cases root |
| `lease_held` | another attempt owns the case or output directory |
| `spec_unreadable` | the sweep spec is not readable JSON |
| `plan_failed` | the case's strict plan has an error diagnostic |
| `plan_blocked` | the case's strict plan is blocked |
| `plan_incomplete` | the strict plan produced no workflow to run |
| `allocation_mismatch` | a run document's MPI process count differs from the scheduler allocation it is run in |
| `environment_preflight_failed` | the execution environment failed its preflight |
| `required_check_unavailable` | a check the run requires could not run |
| `run_document_unreadable` | the run document could not be loaded |
| `run_document_plugin_mismatch` | the run document was planned by another stack |
| `run_document_invalid` | the run document fails validation (diagnostics) |
| `workflow_state_failed` | the workflow state is failed; rerun a step explicitly |
| `workflow_without_current_step` | the workflow is pending but names no current step |
| `attempts_exhausted` | the maximum total step attempts was reached |
| `fresh_would_delete_case` | --fresh would delete the case itself |
| `fresh_refused` | --fresh could not empty the output directory |
| `case_edit_interrupted` | an earlier edit of the case was interrupted; plan again |
| `cxx_source_undeclared` | the stack declares no C++ source to scan |
| `cxx_source_not_scanned` | the C++ source could not be scanned |
| `build_products_undeclared` | the stack lists no build of the repository that only a build record can identify |
| `nothing_built` | the stack lists builds of the repository but none exists where the environment says it is built; run in the solver's shell after building |
| `build_environment_mismatch` | the shell and the environment a plan loads find different builds of the repository; pass --environment-source naming the environment the build was made in |
| `run_without_report` | a child run exited without a JSON report |
| `case_timeout` | a sweep case exceeded --case-timeout-s |
| `sweep_stopped` | a signal stopped the sweep |
| `unknown_problem` | a problem library holds no problem of that id |
| `problem_invalid` | a problem definition breaks its library's schema |
| `results_invalid` | a solver's results for a verification problem are malformed, repeat a level or give a field at only some levels |
| `non_finite_values` | a field to be compared holds a NaN or an infinity, so it has no error norm |
| `errors_unusable` | an error that is not finite and positive has no convergence order |
| `spacings_unusable` | a grid spacing that is not finite, positive and successively distinct has no convergence order |
| `weights_invalid` | the weights of an error norm cannot be built from the grid or elements given |
| `internal_error` | an unexpected exception: a defect in omniD or a plugin, not in the request |
| `unclassified` | a refusal that names no code of its own; read error |

1. **What does this stack offer?** `omnidriver describe --repo <tree>` (or
   `--plugin <id>`), with no `--entry`, lists `records` (name, native case,
   axes, inputs, `serial_only`), the repository's `scripts`, and
   `installed_plugins`, the ids `--plugin` takes. An unknown `--plugin` is
   refused with the same list.
2. **What may I set in this record?** `describe --entry <record>`:
   `record_surface.keys` lists the keys active in the record's case in light
   form (`document`, `key`, `value_kind`, `unit`, `menu`, `default`,
   `required`, `validated: false` for an open document, and `value`; an empty
   field is left out). `record_surface.reachable` names each group of keys a
   study could switch on, with what switches it on (`enabled_by`) and its
   `count`; `record_surface.ruled_out` counts the keys the record's own
   solver rules out, says why, and gives the `catalog` call that lists every
   key. A key another setting makes apply is never ruled out: a key held back
   by a setting is grouped by it (`when:<key>=<value>`), and one under a block
   the case lacks by that block (`block:<path>`); in cardiacFOAM's
   `electroProperties` both are spelled inside the `<solver>Coeffs` block.
   `omnidriver catalog --entry <record>` lists every key, narrowed with
   `--document` or `--key`. Each entry carries `driver_path`, `value_kind`,
   `menu`, `unit`, `typical_value` and its relations (`applicable_when`,
   `forbidden_when`, `required_when`, `mutually_exclusive_with`).
   `record_surface.axes` lists each axis's `value_kind`, `unit` (`null` for a
   name, a count or a mapping), a `description` of what it sets, and its
   `minimum`, `exclusive_minimum` or `maximum` where it declares one; a value outside a
   bound is refused before the axis runs. `record_surface.conformance_quantity`
   is the one quantity `omnidriver check` compares for the record (C13, C14), or
   `null`: its `artifact_format`, the `study` its runs take, its `reference`,
   and its points (`at`, `pairs`), whose unit `at_unit` is also
   `max_sampling_offset_unit`. When `points_from` is `reference`, pass
   `describe --benchmarks <dir>` to read the points and their unit from the
   reference; without it they are `null`. `record_surface.readers` is, for each
   format a step declares on its output, the steps producing it and the
   `reader` `compare` uses (`value_unit`, `sampling_rule`, `coordinate_unit`,
   `takes_points`, `sentinels`), `null` when no reader takes the format; `[]`
   when no step declares a format.
3. **What models can I pick?** `describe` lists each named catalog's items by
   name (`plugin_catalogs`: for cardiacFOAM the ionic and active-tension
   models). `omnidriver catalog --plugin P --named ionic_model_catalog` prints
   the catalog in full and `--item TNNP` one model: its states, compatible
   solvers and tissues, recommended exports.
4. **What utilities may a step run?** Plain `describe`
   lists `capability_manifest.utility_manifests`: each allowed utility's purpose, inputs, flags
   with their defaults, positional arguments and `produces`. A manifest with
   no `produces` authorises no step (`utility_without_produces`). Core names no
   solver's utilities.
5. **What does the C++ read that the catalogue lacks?** `omnidriver catalog --repo <tree> --uncatalogued`
   (see "The C++ scan" above). It fails by name when nothing was scanned (no C++
   source supplied, or a stack with no C++): an empty list would read as "all
   catalogued". (`omnidriver.plugins` is the entry-point group name, not a
   package path.)
6. **What commands may a workflow step run, and what fields may a function object sample?** Read the `capability_manifest` block of plain `describe` (and `describe_stack(...)` programmatically); `describe --entry` and `plan --strict` do not repeat it, and a plan's `run_document` carries the plan itself. It is the authoritative, machine-readable accept-surface: `allowed_commands` (`core`, `environment`, `plugin`, `case_scripts`, `utilities`) mirrors the command allowlist, beside the applications the loaded environment installs, and `samplable_fields` lists the field names the stack reports for no resolved model,
keyed by region. A plan's `unknown_sampled_field` check judges against the
resolved model's fields. **Both blocks are plugin-dependent.** For cardiacFOAM
a single-region case's fields are under OpenFOAM's `region0`; read the keys
that are there rather than assuming a fixed set. Author `workflowDag` commands and `functions{}` field lists against this instead of guessing — a command outside `allowed_commands` is rejected before execution, and a field outside `samplable_fields` is dropped silently by the solver (see below).

A plan reports a note about an uncatalogued or unread key only for a dictionary
the case holds; a read the scan cannot place in a dictionary is not noted.
`catalog --uncatalogued` and `--unread` list them all.

## What the rules catch

Every record case passes the stack's rules once its study is written and
before anything runs: `plan --strict`, `run` and each case of a sweep. A rule
that finds an error refuses the case by name (`tutorial record 'X': the
resolved case breaks N rule(s): <field>: <message>`, code `case_rule`), with
the rule's own message, and each rule as one of its `refusals`. The rules read the resolved case's files, so a direct key, an axis
and the native case all count.

- **Catalogue relations** (cardiacFOAM's `electroProperties`, `prePacingProperties`
  and `system/controlDict`, each cardiacSubstrateFOAM utility dictionary and its `system/controlDict`)
  — `applicable_when` / `required_when` / `forbidden_when` / `mutually_exclusive_with` /
  `co_required_with` / `required_one_of`, once per instance of a `<name>` block. A
  predicate on a selector the case omits reads the selector's catalogued `default`
  where it has one. An enum value outside its menu is refused: the names the
  supplied C++'s selection table registers when the source is supplied, the
  catalogue's menu and the literals the C++ compares the value against otherwise.
  A number outside its entry's `minimum` or `exclusive_minimum` is refused. Value
  types are the C++'s: a study's value is checked against them when it is written.
- **Keys the C++ requires** — a key the supplied C++ reads with `get<T>` or
  `lookup` and no default, in a class the case selects (a selection table
  registers it under a name the case holds, or the plugin's reviewed
  `built_when` says the case builds it), that the catalogue lacks and the case
  does not set. The refusal names the key, its dictionary, its type, the C++ file
  and class, and says the catalogue does not list it. A key the same function
  tests with `found` first is optional.
- **Solver coupling** — pairings like (`singleCellSolver`, any Purkinje) reject with the table's stated reason.
- **Block references** — `domainCouplings.<name>.conductionNetworkDomain` must point at a declared block.
- **Tissue heterogeneity** — `ionicHeterogeneity` requires a supported `ionicModel` and well-formed regions and gradient axes.
- **Tissue compatibility** — `tissue` must be in the `ionicModel`'s `compatible_tissues`.
- **ECG consistency** — `personalizedTemplates` and the pseudo-ECG `anisotropic` switch must agree with the verifier and solver they sit beside.
- **Purkinje resistance** — `reactionDiffusionPvjCoupler` needs `rPvj` unless its materialized graph carries `pvjResistances`.
- **Purkinje graph** — the materialized `constant/<graphFile>` must meet its catalogue document `purkinjeGraph` (`common_dict_entries.PURKINJE_GRAPH_ENTRIES`: the required keys and each entry's `constraints`), and fit the case beside it: `rootStimulus.node` within the graph, and `pvjLocations` within `pvjRadius` of the mesh's bounding box where `constant/polyMesh` exists.

A rule refuses a combination it knows is wrong, never a name the C++ accepts:
an ionic model, tissue or verifier the catalogue lacks but the scan finds
registered (reported `uncatalogued`) passes every rule. `step --apply` runs the
same rules after its edit, and rolls the edit back when they refuse the case.

## Function objects (probes, sampling, sets, …)

Function objects are **OpenFOAM's, not omnidriver's.** Anything you put in a
case's `controlDict` `functions { … }` block is defined by the OpenFOAM
documentation, not by this driver — so there is no driver catalog, builder, or
helper for them, and there shouldn't be. Author them the normal OpenFOAM way:

- **Reuse OpenFOAM's shipped library.** `functions { #includeFunc probes(...) }`
  pulls a ready-made, documented object from `$FOAM_ETC/caseDicts/postProcessing/`.
  `ls "$FOAM_ETC/caseDicts/postProcessing"` lists what is available — that
  directory *is* the reference; do not re-derive these from tutorials.
- **Or write a full typed block** (`type probes; libs (...); fields (...);
  probeLocations (...);`) exactly as the OpenFOAM docs specify. To attach it to
  an existing case, write the fragment into `system/<Name>` and `#include` it
  from a `functions{}` entry, or set it through the `system/<dict>:<entry>`
  override form (the `system/path/to/dict:entry_path` form documented above).

**The only parts you can't get from OpenFOAM docs — because they are
cardiacFoam-specific:**

- **Sample-able field names.** The *object* is OpenFOAM's; the *fields* it can
  sample are this solver's: membrane voltage `Vm`, `activationTime`, total
  ionic current `Iion`; active tension `Ta` and fibre stretch `lambda`;
  bidomain potentials `phiE` / `phiI`; per-ionic-model species (e.g. `Ca_i`).
  The authoritative, model-specific list is the catalogs under
  "Discovering what's valid" (`catalog --named ionic_model_catalog --item <model>`:
  states / algebraic / `recommended_exports`; `active_tension_catalog`). Sample only names that
  exist for your chosen model, or the solver drops them.
- **Regions (multi-region cases only).** Electromechanical cases split fields
  across two regions: `electro` (`Vm`, `Ca_i`, ionic state) and `solid` (`Ta`,
  `lambda`, mechanics). A function object on such a case must carry
  `region electro;` or `region solid;` accordingly. Single-region electro cases
  take no `region` entry. But see the electromechanics note below before
  driving such a case at all.

> ### Electromechanics has no tutorial record
>
> **Do not invent one.** cardiacFOAM ships two electromechanical cases,
> `manufacturedSolutions/monodomainTotalLagrangianEM` and
> `electromechanicsProtocols/springSupportedSlab`, and omniD has a record for
> neither. Both lay their dictionaries out per region
> (`constant/electroMechanicalProperties`, `constant/physicsProperties`,
> `constant/electro/electroProperties`, `constant/solid/solidProperties`, ...),
> while every cardiacFoam record's `solve` step reads
> `constant/electroProperties`. A record for them waits on per-region
> documents. The native cases are untouched, and the
> electromechanics/active-tension catalog content described above still
> stands.
>
> This is a deliberately deferred gap, not a defect to discover. Either name
> is refused like any other unknown entry; `--case` on either folder plans its
> own `Allrun` as one step, with no axis and no study key. If you are here
> because you want electromechanics to work, the correct response is to
> report that it has no record yet and stop -- not to add one as a side quest.

Outputs land where OpenFOAM puts them:
`postProcessing/<functionObjectName>/<time>/<field>`.

**Strict planning checks sampled field names.** `plan --strict` parses each
`controlDict` `functions{}` sub-dict's `fields (...)` list and emits a
**warning-level** `unknown_sampled_field` diagnostic (in the report's
`plugin_diagnostics`) for any field the resolved model does not expose in the
block's `region` (OpenFOAM's `region0` when the block names none); a region the
stack does not describe is not checked. This is
**non-blocking**: it never fails a plan, because the catalog can lag the C++
solver and a false positive must not block a run — but it turns the solver's
otherwise-silent field drop into a visible signal. `#includeFunc` shorthands are
not parsed (their field lists live in `$FOAM_ETC/caseDicts`).

## Common patterns

### Override a single dict key

```python
build_electro_properties(
    selectors={"myocardiumSolver": "monodomainSolver",
               "ionicModel": "TNNP",
               "tissue": "epicardialCells"},
    overrides={
        "$ELECTRO_MODEL_COEFFS.singleCellStimulus.stim_amplitude": "60",
        "$ELECTRO_MODEL_COEFFS.solutionAlgorithm": "implicit",
    },
)
```

Override paths use the full `$ELECTRO_MODEL_COEFFS.<key>` form. Top-level keys (like `myocardiumSolver`) live in `selectors`, not `overrides`.

**Block-gated families.** Some groups only appear once you configure them.
`singleCellStimulus.*` is one: override any key under it — as above — and the
rest of the family fills from its typical values, so the four keys the solver
requires together (`stim_start`, `stim_period_S1`, `stim_duration`,
`stim_amplitude`) are never written half-complete. Override none of them and
**no stimulus block is generated at all**, which is deliberate: a run without a
stimulus is legal, and inventing one from defaults would silently pace a case
that asked for nothing. `bathPotentialDomain.*`, `ecgDomains.*` and
`conductionNetworkDomains.*` behave the same way.

### Configure a bath bidomain run

```python
build_electro_properties(
    selectors={"myocardiumSolver": "bidomainSolver",
               "ionicModel": "bathBidomainFDAManufactured"},
    overrides={
        "$ELECTRO_MODEL_COEFFS.bathPotentialDomain.bathCellZones": "(bath organ)",
    },
)
```

Declaring any `bathPotentialDomain.*` override auto-enables the bath block — the bath leaves typical-value default unless overridden.

### Build a case from the catalogue

A native case is the default: a solver repository's tutorial already holds a
case that runs, and a record points at it. `omnidriver build` is for when there
is no native case to run. It writes a case from the dict-entry catalogue into
`--out`, and nothing in the record path uses it.

```bash
omnidriver build --plugin cardiacfoam --out <dir> \
  --select myocardiumSolver=monodomainSolver --select ionicModel=TNNP \
  --select tissue=epicardialCells --option dx=0.0004 --option endTime=0.2 \
  --set '$ELECTRO_MODEL_COEFFS.externalStimulus.stimulusLocationMin=(0 0 0)' \
  --set '$ELECTRO_MODEL_COEFFS.externalStimulus.stimulusLocationMax=(0.002 0.002 0.002)'
omnidriver run --strict --plugin cardiacfoam --case <dir> --scratch-dir <scratch>
```

- `--select NAME=VALUE`: the discriminators the catalogue branches on
  (`myocardiumSolver`, `ionicModel`, `tissue`, `conductivitySource`), and
  `type` for `physicsProperties` (default `electroModel`).
- `--set PATH=VALUE`: a catalogue key by its driver path. A key the catalogue
  lacks is written as asked when the supplied C++ source (the variable
  `omnidriver env` names) reads it at exactly that path, and reported as
  `plugin_catalog_uncatalogued`; a key neither places is refused by name, as
  is any key when no source is supplied. `omnidriver catalog --uncatalogued`
  lists what the C++ reads and the catalogue lacks. A build with no source
  supplied reports `plugin_cxx_source_not_supplied`: the required keys the
  C++ adds were not checked.
  A stimulus box needs both corners, each as one value or as a `...List`
  (`required_one_of`): `build` refuses a block that names neither by name.
- `--option`: `dx` (metres, isotropic cell size), `deltaT`, `endTime`.
  `--overwrite` replaces the dictionaries of an existing case; without it a case that already holds `electroProperties` is refused, and one that holds only `system/` files keeps its `controlDict`, `fvSchemes` and `fvSolution`.

The command commits one write: `constant/electroProperties` and
`physicsProperties`, `system/fvSchemes`, `fvSolution`, `controlDict`, a
`system/blockMeshDict` and an executable `Allrun` (`blockMesh`, then
`cardiacFoam`). It then holds the written case to the pre-run rules a record's
case passes and reports them as `diagnostics`; `status` is `failed`, with exit
code 1, when one is an error.

The mesh is a generic slab sized by `dx`, which must divide it evenly
(`cell_counts_from_dx` refuses rounding); `singleCellSolver` gets one cell and
refuses `dx`. An existing `system/blockMeshDict` is always kept. A short `endTime`
still writes its last time step. The case holds only what the catalogue
places: keys the built solver requires that the catalogue lacks are yours to
`--set` (the plan names each one), and a binary built from a different source
than the scanned tree may require more.

The module is `omnidriver.cardiacfoam.case_builder`, and its OpenFOAM
primitives are `omnidriver.openfoam.case_builder`. A solver package offers a
builder by naming one under the `omnidriver.builders` entry-point group.

### Parsing Complex OpenFOAM Dictionaries

`omnidriver.openfoam.dictionary_reader` reads and writes nothing else:
`read_foam_entry` and `read_foam_entries` return a value's source text
verbatim (`5e-6` stays `5e-6`), handling block comments, `#include` and
`#calc`. `omnidriver.openfoam.mutators` writes: a line-based writer first,
then foamlib (`foam_backend.py`) where it cannot locate the target, most
often a brace inside a quoted value. Neither evaluates `#calc` or
`#codeStream`. A case is written only through the case writer
(`commit_case_write`), as a study's `document:key` patches.

omnidriver does not shell out to the `foamDictionary` binary, and its
behaviour does not depend on whether OpenFOAM is sourced. A tool that queries
these dictionaries uses `dictionary_reader`, not `grep` or `sed`.

## Known gaps

These are real limitations; the agent must not assume them:

- **Automatic retry** is mechanical and bounded. `run --strict` retries a step
  whose failure is classified *retryable* (currently `workflow_step_timeout`) up
  to its `retry_policy.max_attempts`, with
  exponential backoff (`retry_policy.backoff_seconds`). Fatal failures
  (`missing_artifacts`, exec errors, generic nonzero exit / FOAM FATAL ERROR) are
  never retried. Between retryable attempts the persisted `workflow_state.json` is
  kept resumable, so a crash during backoff resumes into another retry. It does
  **not** read logs to reclassify failures or mutate configuration between
  attempts (that is deferred). A *terminal*-failed saved state is still refused by
  `run`; use `step --run-document` to rerun it manually.

- **Environment preflight** is command-aware but not exhaustive. Strict planning
  derives the executables your plan will run from its `workflowDag` steps (the plan's `run_document`) and
  errors (`environment_diagnostics`, a first-class report field) if any are missing
  from `PATH` (`program_not_on_path`, whose `field` names the program), if `WM_PROJECT_DIR` is unset, or if the plan is parallel but no
  `mpirun`/`mpiexec` is found. It warns on a partially-sourced environment
  (`WM_PROJECT_VERSION` / `FOAM_USER_LIBBIN` unset). It does **not** yet check free
  disk space or output-directory writability. The OpenFOAM bashrc is supplied, never
  searched for: `--environment-source`, else `OPENFOAM_BASHRC`, else the `etc/bashrc`
  of the install a sourced shell names through `WM_PROJECT_DIR`; a plan that needs
  OpenFOAM and has none refuses with `missing_openfoam_env`. `omnidriver env` resolves
  an unset `OPENFOAM_BASHRC` by the same order, minus `--environment-source`, and says
  where it found the file in that variable's `resolved_from` (`WM_PROJECT_DIR`).

If your agent depends on any of these, expect failure and consider a workaround (e.g. starting from an existing tutorial template and overriding deltas rather than constructing from scratch).

## Where to read further

- `omnidriver/core/contracts/dictionary.py` — `DictEntry`, the catalogue entry (core)
- `omnidriver/cardiacfoam/dict_entries_catalog.py`, `omnidriver/cardiacfoam/common_dict_entries.py` — every dict key with its constraints (`omnidriver.plugins` is the entry-point group name, not a package)
- `omnidriver/cardiacfoam/ionic_model_catalog.py` — every ionic model
- `omnidriver/core/utility_catalog.py` — utility manifest schema and `load_utility_manifests()`; roots come from the active plugin, not an ambient catalog
- `omnidriver/cardiacfoam/solver_coupling.py` — cross-domain coupler rules
- `omnidriver/core/strict_planning.py` — strict preflight report and RunDocument v3 assembly
- `omnidriver/core/runtime/run_model.py` — RunDocument v3 model (any other version is refused)
- `omnidriver/core/runtime/workflow.py` — workflow DAG normalization and validation
- `omnidriver/core/runtime/workflow_state.py` — persisted step state model
- `omnidriver/core/runtime/workflow_runner.py` — low-level strict step executor
- `omnidriver/schemas/run-document.json` (packaged resource) — canonical RunDocument v3 JSON Schema

## Adding a New cardiacFoam Tutorial

Every cardiacFoam tutorial is a **tutorial record**
(`docs/superpowers/specs/2026-09-24-tutorials-are-pointers-design.md`), a
thin declarative pointer at a native case plus its studies, not Python that
builds cases. Electromechanics has no tutorial record yet (see above).

To add a new tutorial, add a `TutorialRecord` under
`omnidriver/cardiacfoam/records/` and wire it into
`records/__init__.py`'s `TUTORIAL_RECORDS`. `records/single_cell.py` is
the smallest complete worked example; `records/manufactured_bidomain.py`
shows a record with several studies and a shared axis. See the design doc
above for the record/axis/workflow-step shape, and
`docs/solver-learning/cardiacfoam.md` for what each tutorial's native case
actually reads and writes.

Once registered, drive it exclusively through `omnidriver`
(plan/run/sweep) per `CLAUDE.md` — never a bespoke shell script.

---

## Plugin Guide — Adding a New Solver to omnidriver

This section is for **plugin authors** — developers or AI agents who need to
add support for a new solver to omnidriver. End-users running existing
solvers do not need to read this section.

### What a plugin is

A plugin is a stack of providers: a Python class implementing `SolverPlugin`
(`omnidriver/core/plugin_interface.py`), layered on any environment it
`requires:` in its profile (cardiacFOAM and cardiacSubstrateFOAM on the OpenFOAM layer;
openCARP stands alone).

**Only the identity is required:** `plugin_name`, `plugin_id` (reverse-DNS,
matching the profile), `plugin_version`, `plugin_api_version` (`"3"`). Every
other member of `SolverPlugin` is optional. `provider_stack.MEMBERS` says
how a stack composes each member across providers and what the stack answers
when no provider implements it: an empty value for most, and a refusal naming
the member and the operation for those an operation cannot do without.
Implement what your solver has; omit the rest. Do not write stubs.

| operation | refused by name without | read when present |
|---|---|---|
| join a stack | — | `get_profile` (case files, C++ mapping, environment connection, `requires`) |
| `describe`, `catalog` | — | `get_tutorial_records`, `get_record_key_catalog`, `partition_record_keys`, `get_agent_guidance`, `get_named_catalogs`, `get_dictionary_catalog` (the stack derives `get_dict_entries` from it, and refuses a provider that implements that), `get_owned_documents`, `get_utility_manifests`, `get_dict_key_scanner`, `get_utility_manifest_scanner` |
| strict plan | — (no `get_environment_diagnostics` is an `environment_capability_unavailable` error in the plan) | the command members, `predict_data_artifacts`, `get_plan_diagnostics`, `inspect_effective_configuration`, `get_case_runtime_conventions` |
| run a record case | `get_record_key_validator`, `get_case_value_comparator`, `get_config_value_reader` | `validate_run_semantics`, `get_loaded_environment`, `explain_step_failure`, `get_step_log_files`, `get_log_redaction_patterns`, the provenance members |
| write a case (a study patch) | `resolve_case_mutation` + `get_supported_mutation_modes`, `render_case_files` + `get_rendered_formats` (each pair from one provider) | — |
| run in parallel | `get_parallel_steps` | `get_solve_step_commands` |
| compare a quantity | — | `get_artifact_value_reader` (no reader: the quantity is `not_evaluated`) |

The smallest provider that runs a record serially:

```python
class MySolver:
    plugin_id = "org.example.mysolver"
    plugin_name = "MySolver"
    plugin_version = "0.1.0"
    plugin_api_version = "3"

    def get_solver_commands(self):
        return frozenset({"mysolver"})

    def get_tutorial_records(self):
        return {"demo": DEMO_RECORD}           # core.tutorial_records.TutorialRecord

    def get_record_key_validator(self, *, driver_context):
        return validate_key                    # (document, key_path, value) -> (value_kind, validated)

    def get_case_value_comparator(self):
        return lambda kind, requested, current: requested == current

    def get_config_value_reader(self):
        return read_value                      # (path, key_path_tuple) -> value | None

    def get_environment_diagnostics(self, workflow_dag, *, env=None, environment_source=None, driver_context=None):
        return ()
```

`get_record_key_validator`, `get_record_key_catalog` and
`validate_run_semantics` receive the stack's `driver_context` as a keyword,
as `get_plan_diagnostics` does: a provider that needs the solver repository
reads `driver_context.repository` (`None` with `--plugin` alone).
`validate_plugin` refuses a public callable that names no member, so a
misspelled member fails loudly; keep helpers private (`_name`). For a
complete plugin outside OpenFOAM, read `OpenCARPPlugin`
(`packages/omnidriver-opencarp/src/omnidriver/opencarp/plugin.py`); for an
environment layer, `OpenFOAMEnvironmentPlugin`
(`packages/omnidriver-openfoam/src/omnidriver/openfoam/environment.py`).
`omnidriver check` runs the conformance checks C1–C14 against your solver, but
only for a record that sets `conformance=` (`TutorialRecord.conformance`, a
`ConformanceStudy`): without it the record is reported `no_study`. Its patch
and sweep need the four write members (`resolve_case_mutation`,
`get_supported_mutation_modes`, `render_case_files`, `get_rendered_formats`).

### Files

| File | Purpose |
|---|---|
| `my_solver_plugin.py` | the provider class |
| `plugin.yaml` | optional profile: identity, `requires`, case-file rules, C++ mapping, environment connection |
| `pyproject.toml` entry-point | `[project.entry-points."omnidriver.plugins"]` |
| `omnidriver.toml` | In a solver's own repository, if it has one: `plugin`, `tutorials`, `source`, `scripts` (see "Selecting the stack") |

### Entry-point registration

```toml
[project.entry-points."omnidriver.plugins"]
mysolver = "my_package.my_solver_plugin:MySolverPlugin"

[tool.setuptools.package-data]
"my_package" = ["plugin.yaml"]
```

### Validation commands

```bash
# Verify entry-point is discoverable
python -c "from importlib.metadata import entry_points; \
           print(list(entry_points(group='omnidriver.plugins')))"

# Load and validate
python -c "
from omnidriver.core.plugin_interface import load_plugin_context
ctx = load_plugin_context('mysolver')
print('OK:', ctx.identity)
"

# Strict plan
omnidriver plan --strict --plugin mysolver --cases-root <tutorials> --scratch-dir <scratch> --entry <record>
```

### Common errors

| Error | Cause |
|---|---|
| `KeyError: 'mysolver'` | Wrong entry-point group or not installed |
| `TypeError: SolverPlugin is missing required members: X` | An identity property is absent |
| `TypeError: ... X is not a plugin contract member` | A public callable names no member: a misspelling, or a helper to make private |
| `TypeError: ... X() needs Y() from the same provider` | Half of a pair (resolver and modes, renderer and formats) |
| `TypeError: profile id does not match plugin_id` | YAML id ≠ class property |
| `TypeError: duplicate paths: X` | Two `DictEntry` share same `driver_path` |
| `MemberAbsent: ... implements no X(), which <operation> needs` | The operation needs a member no provider implements |

### See also

- `omnidriver/core/plugin_interface.py` — the contract, member by member
- `omnidriver/core/provider_stack.py` — `MEMBERS`: each member's composition and its answer when absent
- `omnidriver/openfoam/environment.py` (`OpenFOAMEnvironmentPlugin`) — closest
  in-repo example of a plugin with no domain-specific semantics
- `omnidriver/opencarp/plugin.py` (`OpenCARPPlugin`) — the complete
  non-OpenFOAM plugin example, passing C1–C14 against the real binary
- `omnidriver/cardiacfoam/cardiacfoam_plugin.py` — full reference
  (`omnidriver.plugins` is the entry-point group name, not a package; the
  real path is `packages/omnidriver-cardiacfoam/src/omnidriver/cardiacfoam/cardiacfoam_plugin.py`)
- `KEY_FILES.md` — navigational map for all reader types
