# Agent Context Layering Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `describe --entry` lists, in a light form, the keys active in the record's own case, plus one line per group of keys a study could switch on; stack-level content is printed once. A same-task agent trial then measures the effect against the recorded baseline.

**Architecture:**
- **Core** owns a solver-neutral `KeyPartition` (active, reachable groups,
  ruled out) and a `chain` contract member `partition_record_keys`. Core
  projects active keys to a light form and prints the tiers.
- **The OpenFOAM layer** judges each catalogued entry against the case through
  `case_rules`, the one evaluator. Both OpenFOAM plugins get the partition from
  there. Each supplies only its selectors, its case context and its
  virtual-key sources.

**Tech Stack:** Python 3.11+, pytest, foamlib. CLI JSON is consumed by `omnidriver-agents` trials.

**Spec:** `docs/superpowers/specs/2026-11-15-agent-context-layering-design.md` (read it first; this plan argues from it).

## Global Constraints

- **Core names no solver concept.** `scripts/check-import-boundaries.py`,
  `check-core-shape.py` and `check-openfoam-shape.py` stay green, with empty
  waivers and baselines.
- **Every contract member is optional.** `provider_stack.MEMBERS` gives its
  composition and its absent answer. A provider callable that names no member
  is refused, so a removed member's implementations are removed with it.
- **No compatibility paths.** `select_applicable_record_keys`,
  `narrow_to_selectors`, `applicable_given` and `keys_omitted` are deleted,
  not aliased. No "full" output mode.
- **`case_rules` is the one evaluator** of `applicable_when`, `forbidden_when`
  and relations.
- **Native cases and the native trees are read, never written.** Nothing is
  rebuilt under `~/OpenFOAM`.
- **House style** (CLAUDE.md): docstrings on the public surface only, comments
  explain why, no history in code, no `file.py:123`.
- **Verification is three test shapes plus the static gates plus the wheel**
  (CLAUDE.md "How to verify anything"). The only claim made is "0 failed".
- **Work happens in a git worktree made by hand from local `main`**
  (`git worktree add ../omnidriver-context -b feat/agent-context-layering main`),
  with its own venv built from the worktree. `/tmp/od311` imports the main
  checkout and gives false greens there.

## Review Focus

1. **A case whose `electroProperties` cannot be parsed, or names a solver with
   no `<solver>Coeffs` block.** Expected: `describe` still prints. That
   document's keys stay active and unjudged, and `plan` refuses it as today.
   Owned by Task 3, `test_an_unreadable_document_leaves_its_keys_active`.
2. **A templated block held twice** (two `ecgDomains.<name>` instances).
   Expected: the template is listed once, active, with `value` mapping each
   instance name to its value. Owned by Task 3,
   `test_a_template_held_twice_is_one_active_key_with_a_value_per_instance`.
3. **A key whose `applicable_when` names a selector and a non-selector.**
   Expected: if the selector holds and the other key does not, the key is
   reachable; if the selector fails, it is ruled out. Owned by Task 3,
   `test_a_selector_failure_rules_out_and_any_other_unmet_predicate_is_reachable`.
4. **A key forbidden by a value the case holds** (its `forbidden_when` holds
   on a non-selector). Expected: reachable, with
   `enabled_by: {"<key>": {"not": <value>}}`, never silently dropped. Owned by
   Task 3, `test_a_key_forbidden_by_a_held_value_is_reachable_by_changing_it`.
5. **An open document** (`key: "<any>"`, `validated: false`). Expected: it
   stays active, keeps `validated: false` in light form, and C10 still finds
   the toy open-document patch key. Owned by Task 2
   (`test_an_open_document_stays_active_and_says_so`) and Task 4 (C10).

---

### Task 1: Print stack-level content once

**Files:**
- Modify: `packages/omnidriver/src/omnidriver/core/introspection.py`
  (`describe_stack`, `describe_entry`)
- Modify: `packages/omnidriver/src/omnidriver/core/strict_planning.py`
  (`StrictPlanReport.to_json`)
- Modify: `packages/omnidriver/src/omnidriver/core/runtime/sweep_runner.py`
  (it reads `payload["run_document"]`, which stays; check that nothing else it
  reads moved)
- Test: `packages/omnidriver/tests/core/test_describe_output.py` (create)
- Update the readers found by
  `grep -rn '"capability_manifest"\|"utility_manifests"\|"plugin_catalogs"\|\["workflow_dag"\]\|\["expected_artifacts"\]\|\["launch"\]' packages/*/tests packages/*/src scripts`.
  Known readers:
  - `test_cli_discovery.py`, `test_capability_manifest.py`,
    `test_record_preview.py`, `test_generic_plan_has_no_cardiac_semantics.py`
  - `test_all_packages_wheel_install.py`
  - `test_case_folder_options.py`, which reads `planned["plan"]["workflow_dag"]`

**Interfaces:**
- Produces:
  - `describe_stack(ctx)` returns `plugin`, `records`, `scripts`,
    `plugin_catalogs` and `capability_manifest`. The last holds the
    `capability_manifest(ctx)` keys plus `plugin_identity`; `installed_plugins`
    stays.
  - The top-level `utility_manifests` key is gone; it lives under
    `capability_manifest`.
  - `describe_entry(...)` returns exactly `entry`, `record_preview` and
    `record_surface`.
  - `StrictPlanReport.to_json()` drops the top-level `launch`, `workflow_dag`,
    `workflow_state`, `expected_artifacts`, `capability_manifest` and
    `plugin`. The `run_document` it embeds is the single copy and carries them.
  - The dataclass attributes are unchanged.

- [ ] **Step 0: Make the worktree and its venv, and confirm the baseline**

```bash
git worktree add ../omnidriver-context -b feat/agent-context-layering main
cd ../omnidriver-context
uv venv --python 3.11 /tmp/odctx && VIRTUAL_ENV=/tmp/odctx uv pip install -q \
  -e "packages/omnidriver[post]" -e packages/omnidriver-openfoam -e packages/omnidriver-cardiacfoam \
  -e packages/omnidriver-cond2cardiac -e packages/omnidriver-opencarp -e packages/omnidriver-torchcor \
  -e packages/omnidriver-agents -e packages/omnidriver-verifier pytest numpy
export CARDIAC_MMS_ROOT=/tmp/cardiac-mms   # a clone of svcHeidi/cardiac-mms at v1
/tmp/odctx/bin/python -m pytest packages/ -q -m "not slow"
```

Expected: 0 failed.

- [ ] **Step 1: Write the failing tests** in `test_describe_output.py`, using the toy stack (`plugins.toy:ToyStack`, as `test_conformance_toy.py` does):
  - `test_describe_entry_prints_record_level_content_only`: asserts
    `set(payload) == {"entry", "record_preview", "record_surface"}`.
  - `test_describe_prints_the_stack_level_content_once`: asserts
    `{"plugin_catalogs", "capability_manifest"} <= set(stack)`,
    `"plugin_identity" in stack["capability_manifest"]`, and
    `"utility_manifests" not in stack`.
  - `test_a_plan_prints_its_run_document_once`: plans the toy record with
    `strict_plan`. It asserts that none of
    `{"launch", "workflow_dag", "workflow_state", "expected_artifacts", "capability_manifest", "plugin"}`
    is in `report.to_json()`, and that `report.to_json()["run_document"]["launch"]`
    is present.
- [ ] **Step 2:** Run `python -m pytest packages/omnidriver/tests/core/test_describe_output.py -v`. Expected: 3 FAIL.
- [ ] **Step 3: Implement the three changes** in the Interfaces block, then move
  each known reader:
  - stack facts now come from plain `describe`'s `capability_manifest`;
  - plan facts from `run_document` (`launch`, `workflowDag`, …, the run
    document's own key names).
- [ ] **Step 4:** Run `python -m pytest packages/ -q -m "not slow"`. Expected: 0 failed.
- [ ] **Step 5:** Commit: `feat: describe --entry and plan print record-level content only`.

---

### Task 2: The key partition contract, light form and tiers in core

**Files:**
- Modify: `packages/omnidriver/src/omnidriver/core/plugin_interface.py`. Add
  `ReachableGroup` and `KeyPartition`, and replace the
  `select_applicable_record_keys` stub with `partition_record_keys`.
- Modify: `packages/omnidriver/src/omnidriver/core/provider_stack.py`
  (`MEMBERS`: `"partition_record_keys": ("chain", None)` replaces
  `select_applicable_record_keys`)
- Modify: `packages/omnidriver/src/omnidriver/core/runtime/record_surface.py`
  (`record_key_partition`, `LIGHT_KEY_FIELDS`, `light_key`, and the new
  `record_surface` key tiers)
- Modify:
  `packages/omnidriver-openfoam/src/omnidriver/openfoam/record_key_validation.py`.
  `narrow_to_selectors` becomes `partition_by_case` with selector-only
  behaviour; Task 3 widens it.
- Modify:
  - `packages/omnidriver-cardiacfoam/src/omnidriver/cardiacfoam/cardiacfoam_plugin.py`
    and its `record_key_validation.py`
  - `packages/omnidriver-cond2cardiac/src/omnidriver/cond2cardiac/plugin.py`
    and its `record_key_validation.py`
  - In each, `applicable_record_keys` becomes `partition_record_keys`.
- Test:
  - `packages/omnidriver/tests/core/test_record_inputs.py`: replace
    `test_record_surface_lists_only_the_keys_a_provider_leaves_applicable_and_counts_the_rest`.
  - `packages/omnidriver/tests/core/test_key_partition.py`: create.
  - `packages/omnidriver-cardiacfoam/tests/test_record_key_catalog.py`: port
    the two `select_applicable_record_keys` tests.

**Interfaces:**
- Produces (core, `plugin_interface.py`):

```python
@dataclass(frozen=True)
class ReachableGroup:
    name: str                          # "block:<path>" or "when:<k>=<v>[;<k>=<v>]", sorted
    enabled_by: Mapping[str, Any]      # {"block": "<path>"} or {"<key>": [values]} or {"<key>": {"not": value}}
    keys: tuple[Mapping[str, Any], ...]

@dataclass(frozen=True)
class KeyPartition:
    active: tuple[Mapping[str, Any], ...]
    reachable: tuple[ReachableGroup, ...] = ()
    ruled_out: tuple[Mapping[str, Any], ...] = ()
    ruled_out_why: tuple[str, ...] = ()   # one reason per provider that ruled keys out
```

- Contract member: `partition_record_keys(self, partition: KeyPartition, case_root: Path) -> KeyPartition`.
  - Shape `chain`. Each provider moves keys of the documents it owns out of
    `active`; it never touches another provider's keys.
  - Absent answer: the partition unchanged, so every key stays active.
- Produces (core, `record_surface.py`):
  - `record_key_partition(native_case_root: Path, *, driver_context) -> KeyPartition`
    calls `get_record_key_catalog`, then
    `stack.call("partition_record_keys", KeyPartition(active=listed), root)`.
    Groups are merged by `name` across providers, sorted by name, and keys
    within a group are sorted by `(document, key)`.
  - `LIGHT_KEY_FIELDS = ("document", "key", "value_kind", "unit", "menu", "default", "required", "validated", "value")`.
  - `light_key(entry: Mapping[str, Any]) -> dict[str, Any]` keeps those
    fields. It drops empty values (`""`, `[]`, `{}`, `None`) and
    `validated: True`.
  - The `record_surface(...)` key tiers become:
    - `"keys": [light_key(e) for e in partition.active]`;
    - `"reachable": [{"group": g.name, "enabled_by": g.enabled_by, "count": len(g.keys), "catalog": ["catalog", "--entry", record.name, "--group", g.name]}]`;
    - `"ruled_out": {"count": n, "why": "; ".join(partition.ruled_out_why)}`
      only when n > 0.
- Produces (OpenFOAM layer):
  - `partition_by_case(partition: KeyPartition, case_root: Path, *, document: str, entries: Mapping[str, Any], selectors: tuple[str, ...] = ()) -> KeyPartition`.
  - In this task it moves to `ruled_out` the entries of `document` that the
    case's `selectors` values exclude, which is today's `narrow_to_selectors`
    rule.
  - `narrow_to_selectors` and `case_rules.applicable_given` are deleted once
    nothing calls them.

- [ ] **Step 1: Write the failing tests** in `test_key_partition.py`, with toy providers defined in the test as `test_record_inputs.py` does:
  - `test_no_partitioning_provider_leaves_every_key_active`: a stack that
    does not implement the member gives `partition.active == listed` and
    `reachable == ruled_out == ()`.
  - `test_record_surface_prints_light_active_keys_reachable_groups_and_a_ruled_out_count`:
    a provider moves `"b"` into a group `"when:x=1"` and `"c"` into
    `ruled_out`. Assert:
    - `surface["keys"] == [light_key(a)]`;
    - `surface["reachable"] == [{"group": "when:x=1", "enabled_by": {"x": [1]}, "count": 1, "catalog": ["catalog", "--entry", <record>, "--group", "when:x=1"]}]`;
    - `surface["ruled_out"]["count"] == 1`.
  - `test_light_key_drops_detail_and_empty_fields`: an entry with
    `description`, `menu_attributes`, `source_refs`, `notes`, `unit: ""` and
    `validated: True` keeps only `document`, `key`, `value_kind` and `menu`.
  - `test_an_open_document_stays_active_and_says_so`: `light_key({"document": "d", "key": "<any>", "validated": False}) == {"document": "d", "key": "<any>", "validated": False}`.
  - `test_every_key_is_in_exactly_one_tier`: for the toy provider above,
    the multiset of `(document, key)` over active, all group keys and
    ruled_out equals the catalogue's.
  - `test_the_same_case_gives_the_same_surface`:
    `json.dumps(record_surface(...))` is byte-identical across two calls.
- [ ] **Step 2:** Run `python -m pytest packages/omnidriver/tests/core/test_key_partition.py -v`. Expected: FAIL (`ImportError: KeyPartition`).
- [ ] **Step 3: Implement the core interfaces above.** Rewrite the
  `partition_record_keys` docstring in `plugin_interface.py`, which is public
  contract. Update `ARCHITECTURE.md`'s `chain` row and `AGENT_GUIDE.md`'s
  member table, which name the old member.
- [ ] **Step 4: Port both plugins.**
  - cardiacFOAM's `partition_record_keys` calls `partition_by_case(...,
    document=ELECTRO_DOCUMENT, entries=_ELECTRO_ENTRIES_BY_PATH,
    selectors=("myocardiumSolver",))`. The `RECORD_SELECTORS` dict goes.
  - cond2cardiacFOAM returns its partition unchanged. It declares no
    selector, so it implements nothing yet; delete its method.
  - Port the two cardiacFOAM tests. The kept/gone assertions now read
    `partition.active` and `partition.ruled_out`.
  - Keep the assertion that `singleCellSolverCoeffs.tissue` is not ruled out.
- [ ] **Step 5:** Run `python -m pytest packages/ -q -m "not slow"` and `python3 scripts/check-core-shape.py`. Expected: 0 failed, gate exit 0.
- [ ] **Step 6:** Commit: `feat: describe lists keys in tiers through one partition member`.

---

### Task 3: Partition by the case's state in the OpenFOAM layer

**Files:**
- Modify: `packages/omnidriver-openfoam/src/omnidriver/openfoam/case_rules.py`
  (`EntryJudgement`, `judge_entry`)
- Modify:
  `packages/omnidriver-openfoam/src/omnidriver/openfoam/record_key_validation.py`
  (`partition_by_case` widened)
- Modify: `packages/omnidriver-cardiacfoam/src/omnidriver/cardiacfoam/validation.py`.
  Extract `electro_rule_context` from `case_diagnostics` and derive
  `VIRTUAL_KEY_SOURCES` from `_VIRTUAL_PRESENCE_TRIGGERS`.
- Modify:
  `packages/omnidriver-cardiacfoam/src/omnidriver/cardiacfoam/record_key_validation.py`
  (`partition_record_keys` passes the context)
- Modify:
  `packages/omnidriver-cond2cardiac/src/omnidriver/cond2cardiac/record_key_validation.py`.
  `record_key_catalog(case_root)` lists only the documents the case holds.
- Test:
  - `packages/omnidriver-openfoam/tests/test_partition_by_case.py`: create.
    It uses `DictEntry`s built in the test.
  - `packages/omnidriver-cardiacfoam/tests/test_record_key_catalog.py`:
    tests on the real `singleCell` and `restitutionCurves_s1s2Protocol`
    fixtures.
  - `packages/omnidriver-cond2cardiac/tests/test_record_key_validation.py`.
    `test_the_catalogue_lists_every_key_the_validator_accepts` now writes
    every document into `tmp_path` first.

**Interfaces:**
- Consumes: `KeyPartition` and `ReachableGroup` (Task 2), and
  `partition_by_case`'s Task 2 signature.
- Produces (`case_rules.py`):

```python
@dataclass(frozen=True)
class EntryJudgement:
    unmet: Mapping[str, Any]   # predicate key -> expected values that do not hold; a forbidden predicate that holds -> {"not": value}
    absent_block: str | None   # outermost block of the entry's path the context does not hold, for an entry whose predicates all hold
    value: Any                 # the case's value; for a template, {instance: value}; None when unset

def judge_entry(entry: Any, context: Mapping[str, Any]) -> EntryJudgement: ...
```

  `judge_entry` reuses `_Instance` (`holds`, `is_set`, `forbidden_by`). A
  template entry is judged per held instance; it is met when any instance
  meets it.
- Produces (layer):
  `partition_by_case(partition, case_root, *, document, entries, selectors=(), context: Mapping[str, Any] | None = None, virtual_sources: Mapping[str, Mapping[str, Any]] = {}) -> KeyPartition`.
  Each active key of `document` whose `driver_path` is in `entries` goes to
  exactly one tier:
  - **ruled out** when any `unmet` key is in `selectors`;
  - **reachable** when `unmet` is non-empty, grouped by `unmet`, with each
    virtual key replaced by `virtual_sources[key]`. Group name `when:` plus
    the sorted predicates.
  - **reachable** when `absent_block` is set, as group `block:<path>` with
    `enabled_by {"block": path}`;
  - **active** otherwise, with `value` attached when it is not `None`.
  - `context=None` (unreadable or absent document) leaves the keys active.
- Produces (cardiacFOAM):
  - `electro_rule_context(case_root: Path) -> tuple[dict[str, Any], str] | None`
    returns the rule context (`myocardiumSolver` plus the solver's coeffs
    leaves, with virtual presence inferred) and the document path. It returns
    `None` when the case has none or it cannot be read. `case_diagnostics`
    calls it, so both read the case one way.
  - `VIRTUAL_KEY_SOURCES: dict[str, dict[str, Any]]` maps each trigger's
    virtual key to `{"block": <prefix without the dot>}`.
    `"$ionicHeterogeneity_supported"` maps to
    `{"ionicModel": sorted(HETEROGENEITY_MODELS)}`.
  - Derive both from the existing constants; do not restate the names.

- [ ] **Step 1: Write the failing layer tests** in `test_partition_by_case.py`:
  - `test_a_selector_failure_rules_out_and_any_other_unmet_predicate_is_reachable`:
    for entries `A{applicable_when: {sel: "s1", m: ["x"]}}` and
    `B{applicable_when: {sel: "s2"}}`, with context `{sel: "s1", m: "y"}` and
    `selectors=("sel",)`, A is in group `when:m=x` and B is ruled out.
  - `test_a_key_under_an_absent_block_is_reachable_by_that_block`: an entry
    `net.<name>.cv` with no predicate, against a context holding no `net.`
    leaf, lands in group `block:net` with `enabled_by == {"block": "net"}`.
  - `test_a_virtual_predicate_is_shown_as_what_sets_it`: an entry with
    `applicable_when {"$net_present": True}` and
    `virtual_sources={"$net_present": {"block": "net"}}` gets
    `enabled_by == {"block": "net"}`, and the group name names no `$` key.
  - `test_a_key_forbidden_by_a_held_value_is_reachable_by_changing_it`:
    `forbidden_when {m: "y"}` with context `{m: "y"}` gives
    `enabled_by == {"m": {"not": "y"}}`.
  - `test_a_template_held_twice_is_one_active_key_with_a_value_per_instance`:
    `ecg.<name>.solver` with context `{ecg.a.solver: "p", ecg.b.solver: "q"}`
    is active once, with `value == {"a": "p", "b": "q"}`.
  - `test_an_unreadable_document_leaves_its_keys_active`: `context=None`
    returns the partition unchanged.
  - `test_another_documents_keys_are_untouched`.
- [ ] **Step 2:** Run `python -m pytest packages/omnidriver-openfoam/tests/test_partition_by_case.py -v`. Expected: FAIL (`ImportError: judge_entry`).
- [ ] **Step 3:** Implement `EntryJudgement`, `judge_entry` and the widened `partition_by_case`. Run the step 2 command. Expected: PASS.
- [ ] **Step 4: Write the failing plugin tests on the real fixtures.**
  - **cardiacFOAM, on `fixtures/tutorials/electrophysiologyProtocols/singleCell`,**
    through `record_key_partition`:
    - `test_single_cell_lists_its_own_keys_active_and_its_features_reachable`:
      - `singleCellSolverCoeffs.ionicModel`, `.activeTensionModel` and
        `.outputVariables.ionic.export` are active, each with the case's
        `value`.
      - No `conductionNetworkDomains.`, `ecgDomains.` or `domainCouplings.`
        key is active.
      - Groups `block:conductionNetworkDomains` and `block:ecgDomains` exist.
      - No group's `enabled_by` names a key starting with `$`.
    - `test_no_key_a_study_could_switch_on_is_ruled_out`: every ruled-out
      entry's unmet predicates include `myocardiumSolver`.
    - `test_every_catalogued_key_is_in_exactly_one_tier` and
      `test_the_partition_is_deterministic`, as in Task 2, on this real case.
  - **cond2cardiacFOAM, on a `tmp_path` case holding
    `system/setCardiacConductivityDict` and `system/controlDict`:**
    `test_the_catalogue_lists_only_the_documents_the_case_holds`. It asserts
    that no listed key's document is `system/generatePurkinjeTreeDict`.
- [ ] **Step 5:** Run them. Expected: FAIL.
- [ ] **Step 6: Implement the cardiacFOAM and cond2cardiacFOAM parts** in
  the Interfaces block.
  - cardiacFOAM's `partition_record_keys` reads `electro_rule_context(case_root)`
    and passes `context` and `virtual_sources=VIRTUAL_KEY_SOURCES`.
  - cond2cardiacFOAM implements `partition_record_keys` again. For each
    document in `_ENTRIES_BY_DOCUMENT` that the case holds, it calls
    `partition_by_case(..., context=case_rules.read_leaves(path))`, so its
    six keys with `applicable_when` are judged the same way ("one reality").
  - Add `test_substrate_keys_are_judged_by_their_case` beside the substrate
    test from Step 4. Take one of those six keys, give it a case that does not
    meet the condition, and assert the key is reachable.
- [ ] **Step 7:** Run `python -m pytest packages/ -q -m "not slow"`, then
  `python3 scripts/check-openfoam-shape.py` and
  `python3 scripts/check-case-writes.py`. Expected: 0 failed and both gates
  exit 0. The `check-openfoam-shape.py` gate is why the layer takes virtual
  sources as data and names none.
- [ ] **Step 8:** Commit: `feat: the OpenFOAM layer partitions a record's keys by its case`.

---

### Task 4: `catalog --group`, and C10 reads the partition

**Files:**
- Modify: `packages/omnidriver/src/omnidriver/core/catalog_query.py`
  (`catalog_query(..., group: str | None = None)`)
- Modify: `packages/omnidriver/src/omnidriver/cli.py`. Add `--group`, valid
  only with `catalog --entry` or `--case`, and exclusive with
  `--document`/`--key`.
- Modify: `packages/omnidriver/src/omnidriver/conformance/checks.py`
  (`check_discoverable`)
- Test: `packages/omnidriver/tests/core/test_key_partition.py`,
  `packages/omnidriver/tests/core/test_conformance_toy.py`, and
  `packages/omnidriver-cardiacfoam/tests/test_record_key_catalog.py`

**Interfaces:**
- Consumes: `record_key_partition` (Task 2).
- Produces:
  - `catalog --entry R --group G` prints exactly group `G`'s keys, in full
    detail.
  - An unknown `G` is refused (`TutorialRecordError`) by a message that lists
    the record's group names.
  - C10 counts a patch key as discoverable when `lists_key` matches an active
    key or any reachable group's key in `record_key_partition(...)`.

- [ ] **Step 1: Write the failing tests:**
  - `test_each_reachable_catalog_call_lists_exactly_its_group`: on the
    cardiacFOAM `singleCell` fixture, run each `surface["reachable"][i]["catalog"]`
    through `cli.main`. The printed `entries`' `(document, key)` set equals
    that group's keys.
  - `test_an_unknown_group_is_refused_by_name`.
  - In `test_conformance_toy.py`, the existing C10 test and its deliberate
    break still hold, for the open-document plugin too.
- [ ] **Step 2:** Run them. Expected: FAIL (`unrecognized arguments: --group`).
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run `python -m pytest packages/ -q -m "not slow"`. Expected: 0 failed.
- [ ] **Step 5:** Commit: `feat: catalog --group lists one reachable group; C10 reads the partition`.

---

### Task 5: Point a runner at what it needs

**Files:**
- Modify: `agent-handbook/runner.md`
  - Step 3 describes the tiers and `catalog --group`.
  - Each step names its `AGENT_GUIDE.md` section by heading.
  - One rule: "A native repository's C++ is read by `omnidriver scan` and
    `catalog`; a runner does not open its `src/`."
- Modify: `AGENT_GUIDE.md`. `## Discovering what's valid` (the
  `keys_omitted` paragraph) and `## The entries of one dictionary` describe
  the tiers and `--group`.
- Move: `AGENT_GUIDE.md`'s `## Adding a New cardiacFoam Tutorial` and
  `## Plugin Guide — Adding a New Solver to omnidriver` (with their
  subsections) into `agent-handbook/builder.md`. The content moves verbatim,
  with only its links fixed. `AGENT_GUIDE.md` keeps a one-line pointer.
  `test_agent_guide_plugin.py` must still find the minimal plugin it tests;
  point it at the new location.
- Test: `packages/omnidriver/tests/core/test_agent_guide_plugin.py` (path update)

- [ ] **Step 1:** Make the edits.
- [ ] **Step 2:** Run `python -m pytest packages/ -q -m "not slow"`, then `grep -rn "keys_omitted\|select_applicable_record_keys" . --include=*.md --include=*.py | grep -v docs/superpowers/`. Expected: 0 failed, and no grep hits.
- [ ] **Step 3:** Commit: `docs: runner guidance names the section each step needs`.

---

### Task 6: Verify, measure and run the "after" trial

**Files:**
- Modify: `docs/superpowers/specs/2026-11-15-agent-context-layering-design.md`
  (add a "Result" section)
- Create, outside the repository: `~/omnid-agent-trials/run-after.sh` and
  `~/omnid-agent-trials/venv-after`

- [ ] **Step 1: Run every shape in CLAUDE.md "How to verify anything"**:
  - all packages;
  - core alone, in a fresh `/tmp/odctxcore` built from the worktree;
  - the five static gates;
  - the rebuilt wheel, with `scripts/check-wheel-artifact.py`.

  Expected: 0 failed in every shape, and every gate exits 0.
- [ ] **Step 2: Measure bytes, as the spec's problem table did.**
  - Measure `describe`, `describe --entry`, `catalog --entry` and `plan
    --strict` for every record of cardiacFOAM (a checkout of `main` at PR #77)
    and of cond2cardiacFOAM (`~/cond2cardiacFOAM`).
  - Record the before and after numbers in the spec. Before is the venv
    `~/omnid-agent-trials/venv-before`; after is the worktree's venv.
  - Expected: `describe --entry singleCell` is under 40 KB.
- [ ] **Step 3: Build `venv-after` and the run script.**
  - Build `venv-after` non-editable from the worktree.
  - `run-after.sh` is `run-before.sh` with `venv-before` changed to
    `venv-after`, `results/before` to `results/after`, and `--omnid-repo`
    pointed at the worktree.
  - Run it in the background (3 × Sonnet; about 15 minutes).
- [ ] **Step 4: Compare with the baseline in the spec**
  (`omnidriver-agents summarize`, plus per-trial turns and input tokens):
  - success, out of 3;
  - median turns, against 18;
  - median input tokens, against 750k;
  - tool-result bytes, against 48 KB.

  Write the table and one paragraph into the spec's "Result" section. Report
  a regression as a regression.
- [ ] **Step 5:** Commit: `docs: agent context layering measured against its baseline`.
