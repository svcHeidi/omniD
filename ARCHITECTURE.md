# OmniDriver architecture

OmniDriver gives an agent deterministic access to simulation solvers, their
environments and the machines they run on. What the agent does with that
access is the agent's reasoning, not omniD's.

## Monorepo and namespace packages

All code lives in one repository, published as separate `pip` packages under
`packages/` (the table in `CLAUDE.md`). No package's `src/omnidriver/` holds an
`__init__.py`: `omnidriver` is a PEP 420 namespace, and each package installs
on its own and imports as `omnidriver.<package>`. The agent harness imports as
`omnidriver_agents`, outside the namespace.

### Architectural Rules
1. **Core Independence:** `omnidriver.core` MUST NOT import anything from `openfoam` or `cardiac`. It must contain **zero** physics rules and **zero** OpenFOAM vocabulary.
2. **Environment Boundary:** `omnidriver.openfoam` depends on `omnidriver.core`, but knows nothing about specific physics.
3. **Domain Implementation:** `omnidriver.cardiacfoam` depends on both.
4. **Sibling adapters:** `omnidriver.cond2cardiac` also depends on core and
   openfoam, and MUST NOT import `omnidriver.cardiacfoam` (nor the reverse).
   What passes between them is declared and mediated, not imported.
5. **Independent adapters:** `omnidriver.opencarp` and `omnidriver.torchcor`
   depend on core only: neither imports `omnidriver.openfoam`, foamlib, either
   cardiac adapter or the other, and no other package imports either of them.
6. **The verifier:** `omnidriver.verifier` imports only core's refusal shape
   and reaches no solver. The mathematics of a problem is read at run time from
   a supplied cardiac-mms checkout (`--mms-root` or `CARDIAC_MMS_ROOT`), never
   searched for. No other package imports it.
7. **The harness stays outside:** `omnidriver_agents` imports nothing from
   `omnidriver`, and nothing under `omnidriver` imports it; it measures omniD
   through the `omnidriver` command and its JSON.

`scripts/check-import-boundaries.py` enforces these import directions.

## Rule 1 in practice

Rule 1's second sentence is not "core names no OpenFOAM word". `Allrun`,
`system/controlDict` and `$FOAM_APPBIN` are one environment's bindings of
concepts core legitimately owns, and core owns the concept, not its spelling.
The checkable rule: core may name a binding only where it is reached through a
declared role, a provider member or a documented, overridable default; a
hardcoded string with no declaration path is a defect.
`scripts/check-core-shape.py` and `scripts/check-openfoam-shape.py` enforce it.

## Following a solver

omniD relates to a solver by its current `main`, a released version or a pull
request number, never by a commit hash, and holds no frozen copy of a solver's
files as the truth about the solver. What a solver states is read from the
checkout or binary the caller supplies; `omnidriver check` and
`catalog --uncatalogued` report where omniD's catalogues differ from it. A
test may hold a snippet of a solver's text as input to omniD's own parser,
citing a path, never a commit. How a record finds its case by physics is
`docs/superpowers/specs/2026-12-04-case-signature.md`.

## Provider composition

A plugin is a stack of providers: a solver plugin layered on the environment
it `requires:`, or one provider on its own. The contract is `SolverPlugin` in
`core/plugin_interface.py`; `provider_stack.MEMBERS` gives each member its
composition and its answer when no provider implements it.

| shape | semantics | example member(s) |
|---|---|---|
| `set` | union of every implementer's set | `get_solver_commands`, `get_environment_commands` |
| `map` | merge in stack order; a duplicate key is an error unless the more specific entry carries `overrides: <provider id>` naming whose entry it replaces | `get_named_catalogs`, `get_tutorial_records`, `resolve_supplied_variables` |
| `catalog` | the `map` rule over a `DictionaryCatalog`'s documents, rebuilt into a catalog | `get_dictionary_catalog` |
| `sequence` | concatenate every implementer's result, in stack order | `validate_run_semantics`, `get_record_key_catalog` |
| `single` | the most specific non-`None` answer | `get_config_value_reader`, `get_parallel_steps` |
| `chain` | thread the first argument through every implementer | `partition_record_keys` |
| `profile` | every provider's profile: case files concatenated, the rest from the most specific | `get_profile` |

## What the agent knows, and how

A fact an agent acts on should be a field of some command's JSON; prose is for
the why. **Data** is a CLI field, **prose** is a document, **unknown** is
nowhere. Where the solvers differ, the row says so.

| fact | cardiacFOAM, cond2cardiacFOAM | openCARP | TorchCor |
|---|---|---|---|
| keys | data: `describe --entry` (`record_surface.keys`, `reachable`, `ruled_out`), `catalog`, `catalog --group`; drift: `catalog --uncatalogued`, `--unread` | data: `catalog`, generated from `+Help` | data with `--repo` (the runner's `--describe`); with `--plugin` alone keys are written unvalidated |
| menus | data: `menu`, `cxx_values` from the scan | data: `menu`, with `menu_labels` for integer codes | data: `device` |
| defaults | mostly unknown: `default` is stated for a few selectors; a catalogued default the C++ contradicts is a `disagreement` warning, but the C++'s default reaches the agent only for an uncatalogued read | data: `default`, or `default_expression` | unknown: every key is required |
| relations, bounds | data: the relation fields, `minimum`/`exclusive_minimum`/`maximum`; some positivity rules are still only `constraints` prose | data: bounds; a bound that is an expression is a refusal's `maximum_expression` | data: the runner's `--check` verdict |
| units | partly data: `unit`, empty on most numeric entries | data: `unit`, in core's spelling | data: in the key names (`_S_per_m`, `_mV`) |
| axes, readers | data: `record_surface.axes`, `record_surface.readers` (a format with no reader is `reader: null`) | same | same |
| numerics, orders | data: `menu_attributes` (`formal_order`, `stated_by`, `settled_by`) on the fvSchemes tables and cardiacFOAM's `solutionAlgorithm`, `batchedIntegrator` and `timeCouplingScheme` | unknown | unknown |
| ionic models | data: `catalog --named ionic_model_catalog` (cardiacFOAM) | unknown: a free string | one model |
| utilities | data: `describe --repo`'s `capability_manifest.utilities`, each utility the repository's `Make/files` build: the command line read from its C++, and the description and `outputs` of the solver's own `utility.manifest.toml` | n/a | n/a |
| native studies | prose: the solver guidance points at `setup/studies/`; no command lists them | prose: `benchmarks/niederer2011/oblique/` | same as openCARP |
| current case values | data: `record_surface.keys[].value`, on each active key of a document the partition judges (`electroProperties`, `physicsProperties`, `prePacingProperties`, `controlDict`, `fvSchemes`, the substrate utility dictionaries) | unknown | unknown |
| shell | data: `env` (`variables`, `shell_prefix`, `commands`, `preflight`) | same | same |
| MPI | data: `env` (`launcher`, the 2-rank `parallel` probe); preflight refuses the other MPI's launcher | same | n/a: `serial_only` |
| builds and source | data: `build-record`, the run document's `solverProvenance`, `stale_build` / `build_source_unknown` / `build_differs_from_shell`, linked libraries by digest | data: `-buildinfo` | data: the editable install |
| machine | data: `env`'s `host`, each step's `host` in `workflow_state.json`; a run document's process count is rechecked against the allocation at dispatch (`allocation_mismatch`) | same | same |
| job submission | unknown: no job script is described; `sweep-plan` writes each case's run document, so a sweep can be one job per case | same | n/a |
| cross-solver mappings | prose: `docs/solver-learning/cross-solver-variables.md` | same | not covered |
| benchmarks | data once named: `describe --benchmarks DIR`; no command lists them | same | same |
| verification problems | data: `omnidriver-verify` (`problems`, `show`, `residual`, `cell-model`, `norms`, `compare`) | same, through the problems' finite-element norms | not mapped |
| verification status | `check` prints `verified` per record and persists nothing; the results are prose in the ROADMAP and `docs/solver-learning` | same | same |
