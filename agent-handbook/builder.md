# Builder role

Use this role to create or extend a solver plugin. The evidence contract
(`docs/BUILDER_AGENT_EVIDENCE_CONTRACT.md`) is authoritative; this page only
selects actions.

1. Identify the user-selected solver and workflow. Inventory the native case:
   its commands, dictionaries, inputs, outputs and existing checks.
2. Classify each fact as mechanical, a domain decision, or an adapter
   algorithm. Discover mechanical facts; ask the user only for the other two,
   when evidence cannot decide them.
3. Publish the smallest evidence-backed slice as the objects core defines: a
   record pointing at the native case whose steps declare the outputs they
   rely on, catalogue entries, and a reader for each declared output format.
   A utility's command line and manifest are the solver repository's, read
   from `--repo`.
4. Reuse omniD, core and the OpenFOAM layer before writing a parser or a core
   abstraction; add to core only for a reproduced generic defect. For
   OpenFOAM dictionaries and utilities, start from the scan
   (`omnidriver catalog --uncatalogued`, `--unread`) and keep the catalogue
   and manifests against it. Do not hand-copy keys the scan can list.
5. Validate with `omnidriver plan --strict`, a focused native run with
   explicitly named inputs, and `omnidriver check` on the record's
   conformance study.

For adapter-side Python, define inputs, outputs, error behaviour, owner and
tests. Do not recreate a native scientific algorithm in Python because its
inputs or outputs are visible.

## Adding a New cardiacFoam Tutorial

Every cardiacFoam tutorial is a **tutorial record**, a
thin declarative pointer at a native case plus its studies, not Python that
builds cases. Electromechanics has no tutorial record yet (see the electromechanics note in `AGENT_GUIDE.md`).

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
`requires:` in its profile (cardiacFOAM and cond2cardiacFOAM on the OpenFOAM layer;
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
| `describe`, `catalog` | — | `get_tutorial_records`, `get_record_key_catalog`, `partition_record_keys`, `get_agent_guidance`, `get_named_catalogs`, `get_dictionary_catalog` (the stack derives `get_dict_entries` from it, and refuses a provider that implements that), `get_owned_documents`, `get_utilities`, `get_dict_key_scanner` |
| strict plan | — (no `get_environment_diagnostics` is an `environment_capability_unavailable` error in the plan) | the command members, `predict_data_artifacts`, `get_plan_diagnostics`, `inspect_effective_configuration`, `get_case_runtime_conventions` |
| run a record case | `get_record_key_validator`, `get_case_value_comparator`, `get_config_value_reader` | `validate_run_semantics`, `get_loaded_environment`, `explain_step_failure`, `get_step_log_files`, `get_log_redaction_patterns`, the provenance members |
| write a case (a study patch) | `resolve_case_mutation` + `get_supported_mutation_modes`, `render_case_files` + `get_rendered_formats` (each pair from one provider) | — |
| run in parallel | `get_parallel_steps` | `get_solve_step_commands` |
| compare a quantity | — | `get_artifact_value_reader` (no reader: the quantity is `not_evaluated`) |
| run the native regression (`check --regression`) | — | `get_regression_environment` (variables the staged script needs for what it finds from the native case's place in the repository) |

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
        return read_value                      # (case_root, document, key_path_tuple) -> value | None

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
| `omnidriver.toml` | In a solver's own repository, if it has one: `plugin`, `tutorials`, `source`, `scripts` (see `AGENT_GUIDE.md`, "Selecting the stack") |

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
