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
   and manifests against it. Do not hand-copy keys the scan can list. An entry
   refuses only what the solver refuses: a key the solver defaults is optional,
   with that `default`.
5. Validate with `omnidriver plan --strict`, a focused native run with
   explicitly named inputs, and `omnidriver check` on the record's
   conformance study.

For adapter-side Python, define inputs, outputs, error behaviour, owner and
tests. Do not recreate a native scientific algorithm in Python because its
inputs or outputs are visible.

## Adding a New cardiacFoam Tutorial

A tutorial with an `Allrun` needs no record: `plan --case`, `describe --case`
and a sweep's `base.case` take its folder. A record adds what the folder cannot
state (separate steps, supplied inputs, named axes, output formats).

A record is a `TutorialRecord` under `omnidriver/cardiacfoam/records/`, wired
into `records/__init__.py`'s `TUTORIAL_RECORDS`: a pointer at a native case plus
its studies. `records/single_cell.py` is the smallest.

## Plugin Guide — Adding a New Solver to omnidriver

A plugin is a stack of providers, each a class implementing `SolverPlugin`
(`omnidriver/core/plugin_interface.py`). Only the identity is required:
`plugin_name`, `plugin_id` (reverse-DNS, matching the profile),
`plugin_version`, `plugin_api_version` (`"3"`). Implement what your solver has
and omit the rest; do not write stubs. `validate_plugin` refuses a public
callable that names no member, so keep helpers private (`_name`).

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

A provider that needs the solver repository reads `driver_context.repository`
(`None` with `--plugin` alone). `omnidriver check` runs C1–C14 only for a record
that sets `conformance=` (a `ConformanceStudy`); its patch and sweep need the
write members. Complete examples: `OpenCARPPlugin` (no OpenFOAM) and
`OpenFOAMEnvironmentPlugin` (an environment layer).

Entry point, in the package's `pyproject.toml`: the provider under
`[project.entry-points."omnidriver.plugins"]`.
