# Agent context layering: an agent reads what its case needs

**Status:** design for the owner's approval, 2026-11-15. Approach B chosen by the owner.

## The problem

An agent working through omniD reads far more than its task needs. One
command, `describe --entry <record>`, prints everything the stack knows,
whatever the record or the agent's question. Measured on 2026-11-15 (bytes as
printed; tokens ≈ bytes/4):

| stack, record | `describe --entry` | composition |
|---|---|---|
| cardiacFOAM `singleCell` | 317 KB (~80k tokens) | `record_surface.keys` 193 KB: all 212 keys, 184 of them electroProperties; `capability_manifest` 35 KB, of which `utility_manifests` 30 KB (identical to plain `describe`); guidance 10 KB; case README 7 KB |
| cardiacSubstrateFOAM `idealizedHeart` | 144 KB (~36k tokens) | `keys` 95 KB: the same 85 keys for all three records, 32 of them (22 KB) in dictionaries this case does not hold; `capability_manifest` 24 KB, of which `utility_manifests` 17 KB |
| either stack, `plan --strict` | ~77 KB | `capability_manifest` again (19–35 KB); `workflow_dag`, `workflow_state`, `launch`, `expected_artifacts`, `plugin` printed at the top level and again inside `run_document`; `plugin_identity` three times |

Three causes:

- **No filter by case.** `describe` narrows keys only by cardiacFOAM's
  `myocardiumSolver` (`RECORD_SELECTORS`, through
  `record_key_validation.narrow_to_selectors` and `case_rules.applicable_given`),
  which drops 19 of 212. cardiacSubstrateFOAM declares no selector and lists every
  document's keys, including those of dictionaries its case does not hold.
- **Every key at full weight.** A key entry carries `description`,
  `menu_attributes`, `source_refs`, `notes` and the relations, whether or not
  the agent will touch the key. The OpenFOAM layer's `fvSchemes` keys alone are
  35 KB in both stacks, 19.7 KB of it `menu_attributes` (scheme order and stability).
- **Repetition.** Stack-level content (`utility_manifests`, `scripts`,
  `records`, `plugin_catalogs`, `plugin_identity`) is printed again by
  `describe --entry` and by `plan`; `catalog --entry` repeats the key list.

Beyond the CLI, an agent that opens `AGENT_GUIDE.md` reads 98 KB whole, and
nothing tells a runner to stay out of a native repository's `src/` (cardiacFOAM:
3.6 MB of C++).

## Intent

An agent should get, by default, the part of a solver's surface that its case
actually has, in a light form, and should be able to see what else it could
switch on and fetch that on request. omniD's job is to make that menu small and
deterministic. The agent's job is to reason from its task to a precise request.

## Goals

- `describe --entry` lists in light form the keys **active** in the record's
  case. It names what is **reachable**, one line per group, with the exact
  `catalog` call that lists each group in full.
- Every key in the stack's catalogue is accounted for in exactly one tier:
  active, reachable or ruled out. Nothing is hidden silently.
- Stack-level content is printed once, by plain `describe`. Record-level
  commands do not repeat it.
- `plan` prints its verdict and a pointer to `run_document.json`, not a second
  copy of the run document.
- cardiacFOAM and cardiacSubstrateFOAM get the case filter the same way, from
  the OpenFOAM layer (CLAUDE.md "One reality").
- A runner is pointed at the `AGENT_GUIDE.md` sections each step needs, and is
  told that a native repository's C++ is read by `omnidriver scan`, not by the agent.
- One before/after measurement with `omnidriver-agents` on a real task. It
  gives the first recorded token figures.

Expected effect, estimated rather than measured: cardiacFOAM `singleCell` goes
from 212 keys at 193 KB to 66 active keys at about 12 KB in light form, and the whole
`describe --entry` from ~80k to ~7–8k tokens.

## Non-goals

- **omniD does not read the agent's message.** It does no ranking by keyword
  or embedding, and no inference of intent from text. Such a filter gives
  different answers for the same question worded differently. It cannot be
  recorded or replayed, and a wrong guess hides a key without saying so. The
  agent turns its message into explicit arguments.
- Guidance (`get_agent_guidance`) and the case's own README
  (`case_documentation`) stay as they are. Together they are 17 KB, and
  sectioning them waits for the measurement.
- openCARP and TorchCor get the light form and the deduplication through core.
  No case filter is written for them; they declare none.
- `catalog` stays the full-detail tier. Its only change is cardiacSubstrateFOAM
  dropping documents the case does not hold (§1).

## Anti-goals

The work has failed, even if every test is green, if:

- an agent cannot discover that a feature exists (an ECG domain, a Purkinje
  network, an ionic override) because its keys were filtered out without a
  reachable line;
- the tiers depend on anything but the case, the record and the catalogue.
  The same inputs must give the same output;
- a "full" or "legacy" output mode is kept beside the new one (no
  compatibility paths);
- core gains an OpenFOAM or cardiac concept to make the filter work.

## Constraints

- Core names no solver concept (`scripts/check-core-shape.py`,
  `check-import-boundaries.py`). The light-form field set is core's, because the
  key fields are core's grammar (`get_record_key_catalog`'s contract). What makes
  a key active is the stack's call.
- Every plugin contract member is optional (`provider_stack.MEMBERS`). A stack
  that implements no partition gets every key active, in light form.
- `case_rules` is the one evaluator of `applicable_when`, `forbidden_when` and
  the relations. The filter reuses it; it does not reimplement it.
- cardiacFOAM's virtual presence keys (`$singleCellStimulus_present` and the
  like) are inferred only by the plugin (`validation.infer_virtual_presence`).
  The layer's filter takes the plugin's context builder; it does not learn those names.
- Native cases are read, never written. The filter reads the native case that
  `record_surface` is already given (`native_case_root`).

## Approaches considered

| approach | trade-off | verdict |
|---|---|---|
| A. Trim only: light form, deduplication, detail on request | cheap, no contract change, about 60% smaller; still lists keys the case cannot use | folded into B |
| **B. Layered by case** | everything in A, plus a case-state filter with active, reachable and ruled-out tiers; changes what `describe` promises about a key a study could make apply; about 90% smaller | **chosen by the owner** |
| C. Rank by the agent's message | could be smaller still for a well-worded question; nondeterministic, unrecordable, hides keys on a wrong guess | rejected (non-goals) |

## The design

### 1. Three tiers in `record_surface`

`record_surface` replaces `keys` and `keys_omitted` with:

```json
"keys": [ { "document": "...", "key": "...", "value_kind": "...", "unit": "...",
            "menu": ["..."], "default": "...", "required": true, "value": "..." } ],
"reachable": [ { "group": "...", "enabled_by": { "<key>": ["<value>", "..."] },
                 "count": 20, "catalog": ["catalog", "--entry", "<record>", "--key", "<pattern>"] } ],
"ruled_out": { "count": 19, "why": "..." }
```

- **Active** (`keys`): a key whose `applicable_when` holds in the full case
  context, whose `forbidden_when` does not, and which sits at its document's top
  level or under a block the case holds. Each is listed in light form:
  - Fields: `document`, `key`, `value_kind`, `unit`, `menu` (names only),
    `default`, `required`, `validated` when false, and `value`, the case's
    current value when the case sets it.
  - Empty fields are dropped.
  - Including `value` is my call. It spares the agent opening the dictionary
    to see what the case already says.
  - `validated: false` stays on a document written as asked, without a
    catalogue. That is a fact the agent acts on, and conformance check C10 reads it.
- **Templated keys** (`<name>`, `[Int]`) get one tier per template, not per
  instance (my call):
  - A template is active when the case holds at least one instance of its
    block and its predicates hold for one of them. The agent may then add
    further instances.
  - When the case holds no instance, the template is reachable, grouped by its
    block.
  - Its `value` is a mapping from instance name to value.
- **Reachable**: a catalogued key that is not active but that a study could
  make active.
  - Grouped by what would switch the key on, as something a study can
    actually write:
    - A key held back by a predicate on a real key is grouped by that
      predicate (`enabled_by: {"<key>": [values]}`).
    - A key held back only because its parent block is absent is grouped by
      that block (`enabled_by: {"block": "<path>"}`).
    - A predicate on a plugin-inferred virtual key (`$ecgDomains_present`,
      `$singleCellStimulus_present`, …) is never shown raw, because no study
      can set it. The plugin's context builder also declares, for each virtual
      key, the real block or key that sets it. The group shows that instead
      (my call). The layer learns no virtual-key names; it reads the plugin's
      mapping.
  - Each group carries a `catalog` argument list that prints exactly its keys
    in full detail, so the agent's next step is mechanical.
- **Ruled out**: a key the record's fixed selectors exclude (today
  `myocardiumSolver`; a record cannot change its solver). Only a count and
  the reason are given.
- **A document the case does not hold is not in the record's catalogue at all**
  (my call, for "one reality"):
  - `get_record_key_catalog`, and so `catalog --entry`, lists only the
    documents the case holds, as cardiacFOAM already does.
  - cardiacSubstrateFOAM changes to match. Its `catalog --entry
    idealizedHeart` stops listing `generatePurkinjeTreeDict` and
    `setPurkinjeMorphometryDict`, which belong to other records' workflows.
  - This is the only change to `catalog` output.

The key accounting invariant: active + reachable + ruled out = the stack's
`get_record_key_catalog` answer, key for key.

### 2. Where each part lives

- **Core** (`runtime.record_surface.record_surface`): it calls the stack's
  partition member and projects active keys to the light form. With no
  provider, every key is active. Core owns the light-form field list and the
  shape above, and names no document.
- **Plugin contract:** a member that partitions a key catalogue for a case
  replaces `select_applicable_record_keys`, with no rename shim: the old name
  goes. Its absent answer is "all active". The exact name and signature are
  the builder's call, within `provider_stack.MEMBERS`'s rules.
- **OpenFOAM layer** (`record_key_validation`, extending or replacing
  `narrow_to_selectors`):
  - reads the case's leaves (`case_rules.read_leaves`);
  - builds the context through a plugin-supplied context builder (identity
    when the plugin supplies none);
  - judges activity with `case_rules.applicable_entries` and block presence
    with the evaluator's `is_set`;
  - groups the rest into reachable groups and selector-ruled-out keys.
  The OpenFOAM layer's own `system/` keys (`fvSchemes`, `controlDict`,
  `fvSolution`) go through the same partition.
- **Plugins:**
  - cardiacFOAM supplies `RECORD_SELECTORS` and its virtual-presence context
    builder.
  - cardiacSubstrateFOAM supplies none. It gets the "documents the case holds"
    rule from the layer, and drops its own listing of absent documents.

### 3. Deduplication

- **`describe --entry` prints record-level content only:** `entry`,
  `record_preview`, `record_surface`.
  - It drops `records`, `scripts`, `plugin_catalogs` and
    `capability_manifest`.
  - Plain `describe` gains everything it lacks today: `allowed_commands`,
    `plugin_identity`, `samplable_fields` and `plugin_catalogs`. The last of
    these holds the ionic model catalog that an ionic override's constant names
    come from.
  - `runner.md` already orders `describe` before `describe --entry`.
- **`plan` prints its verdict, diagnostics and stage results, and the run
  document once.**
  - It drops the top-level copies of `workflow_dag`, `workflow_state`,
    `launch`, `expected_artifacts` and `plugin`, and `capability_manifest`.
  - The embedded `run_document`, which carries those fields, stays as the one
    copy: the sweep runner reads it from the plan report in process.
  - The run document file is unchanged.
  - Before removing a field, grep every package, script and test for readers
    of the printed plan JSON (the sweep path, `omnidriver-agents`, conformance
    `checks.py`), and move each reader to the run document.
- **`catalog --entry` is unchanged.** It is the full-detail tier and now the
  only place full key entries are printed.

### 4. Guidance pointers

- **`runner.md`:** for each step of its loop, name the `AGENT_GUIDE.md` section
  that explains it, by heading. Add one rule: a native repository's C++ is read
  by `omnidriver scan` and `catalog`; a runner does not open `src/`.
- **`AGENT_GUIDE.md`:** its builder-only and maintainer-only sections ("Adding
  a New cardiacFoam Tutorial", "Plugin Guide", `check`) move to the builder
  documents. The content moves; nothing is deleted.

### 5. Guards

These are pytest guards, each failing on the break it names:

- **Key accounting:** for the toy target and for each OpenFOAM-based plugin's
  records, active, reachable and ruled-out keys partition the full catalogue
  exactly.
- **Determinism:** the same case gives byte-identical `record_surface` output.
- **Reachability:** a key that a study could switch on (its `applicable_when`
  names a non-selector key) is never ruled out; it is reachable.
- **Light form:** an active key entry carries only the light-form fields.
- **No repetition:** `describe --entry` and `plan` carry no stack-level field.
- **Every reachable `catalog` call works:** run as given, it lists exactly the
  group's keys.
- **The conformance checks still pass for the toy target, with the
  open-document plugin included.**
  - C10 (`check_discoverable`) counts a patch key as discoverable when it is
    active or in a reachable group (my call).
  - It reads the groups from the partition's answer in process, without
    running `catalog`.
  - C10's deliberate break must still fail it.

### 6. Measurement

- **Bytes:** record `describe --entry`, `plan` and `catalog` bytes for every
  record of both OpenFOAM stacks before and after, in the spec's executed plan.
- **Agent trial:** run one `omnidriver-agents` trial on a fixed runner task
  before and after, and compare `usage` and turns. Use cardiacFOAM
  `singleCell` with one ionic-model change, or a task the owner names. The
  trial records go where `omnidriver-agents` writes them, not into this
  repository's tests.
  - Billing: the trial runs `claude -p` under an isolated `HOME`, so it needs
    no API key. A subscription token from `claude setup-token`, passed with
    `--env CLAUDE_CODE_OAUTH_TOKEN=…`, counts against the subscription's usage
    limits. The `total_cost_usd` it records is then an estimate, not a charge.
  - Both runs use the same model, because the comparison is before against
    after.

### Byte measurement (2026-11-16)

Method: bytes are `wc -c` of each command's redirected stdout (decimal KB below). Bytes of stdout as printed, before (`venv-before`, omniD `f1e3c537`) and after (this branch), for every record of both OpenFOAM stacks. cardiacFOAM plans ran with `--environment-source` and came back `ok` before and after; cardiacSubstrateFOAM plans came back `blocked` before and after because no OpenFOAM environment was supplied; the `plan --strict` column for that stack is the printed JSON of a blocked plan, not of a ready one, so its -54% must not be read as a ready plan's output. Every command exited 0 except the blocked plans, which exit 1 before and after. No record failed to describe.

The `describe --entry` after numbers were re-taken after the final-review fixes (block groups keep their outside conditions, the `system/`, `physicsProperties` and `prePacingProperties` keys carry the case's value); the `catalog --entry` and `plan --strict` columns are from the first measurement, as those fixes do not change what they print.

**cardiacFOAM**

| record | `describe --entry` | `catalog --entry` | `plan --strict` |
|---|---|---|---|
| cable1DCVConvergence | 329,891 → 49,913 (-85%) | 267,058 → 267,075 (+0%) | 89,489 → 30,424 (-66%) |
| cable1DEikonalCV | 289,758 → 37,523 (-87%) | 266,445 → 266,462 (+0%) | 89,294 → 30,287 (-66%) |
| cable1DRestitution | 330,349 → 50,341 (-85%) | 267,056 → 267,073 (+0%) | 87,709 → 29,465 (-66%) |
| ionicHeterogeneity | 262,999 → 32,013 (-88%) | 219,170 → 219,187 (+0%) | 79,481 → 23,820 (-70%) |
| manufacturedBathBidomain | 333,594 → 54,701 (-84%) | 266,973 → 266,990 (+0%) | 116,556 → 45,936 (-61%) |
| manufacturedBidomain | 330,621 → 51,885 (-84%) | 266,742 → 266,759 (+0%) | 90,495 → 31,120 (-66%) |
| manufacturedEikonalECG | 295,728 → 70,484 (-76%) | 266,541 → 266,558 (+0%) | 87,129 → 29,451 (-66%) |
| manufacturedMonodomain1D3D | 330,915 → 70,016 (-79%) | 266,955 → 266,972 (+0%) | 94,273 → 33,805 (-64%) |
| manufacturedMonodomainPseudoECG | 328,361 → 76,290 (-77%) | 267,159 → 267,176 (+0%) | 90,727 → 31,488 (-65%) |
| niederer2011 | 325,564 → 43,892 (-87%) | 267,134 → 267,151 (+0%) | 87,855 → 29,562 (-66%) |
| purkinjeRestitution2DAntegrade | 116,739 → 24,899 (-79%) | 49,010 → 49,027 (+0%) | 86,821 → 29,956 (-65%) |
| purkinjeRestitution2DMonodomain | 116,925 → 25,085 (-79%) | 49,011 → 49,028 (+0%) | 85,270 → 28,384 (-67%) |
| purkinjeRestitution2DRetrograde | 116,743 → 24,903 (-79%) | 49,011 → 49,028 (+0%) | 86,884 → 29,998 (-65%) |
| restitutionCurves | 313,600 → 40,770 (-87%) | 266,847 → 266,864 (+0%) | 81,538 → 25,770 (-68%) |
| rotorInstability | 321,718 → 41,064 (-87%) | 267,037 → 267,054 (+0%) | 85,936 → 28,491 (-67%) |
| singleCell | 316,756 → 43,083 (-86%) | 266,925 → 266,942 (+0%) | 81,803 → 26,140 (-68%) |
| **total** | 4,460,261 → 736,862 (-83%) | 3,569,074 → 3,569,346 (+0%) | 1,421,260 → 484,097 (-66%) |

Plain `describe`: 42,273 → 54,068 (+28%).

**cardiacSubstrateFOAM**

| record | `describe --entry` | `catalog --entry` | `plan --strict` |
|---|---|---|---|
| idealizedHeart | 144,037 → 24,438 (-83%) | 101,125 → 73,141 (-28%) | 78,009 → 34,333 (-56%) |
| idealizedHeartEndocardial | 144,927 → 30,030 (-79%) | 101,241 → 92,556 (-9%) | 86,996 → 39,213 (-55%) |
| idealizedHeartPigTransmural | 145,727 → 33,194 (-77%) | 101,154 → 100,051 (-1%) | 100,625 → 47,660 (-53%) |
| **total** | 434,691 → 87,662 (-80%) | 303,520 → 265,748 (-12%) | 265,630 → 121,206 (-54%) |

Plain `describe`: 22,190 → 29,451 (+33%).

- **Target not met.** `describe --entry singleCell` prints 43,083 bytes against the 40,000-byte target (316,756 before, -86%). It is 3,083 bytes over. By top-level field, `record_surface` carries nearly all of it: `keys` (61 active keys, about 15.8 KB as printed, now with the `controlDict`, `fvSchemes` and `physicsProperties` values), `guidance` (10.5 KB), `case_documentation` (6.7 KB), `reachable` (14 groups, 5.0 KB), `axes` (261 B) and `ruled_out` (19 keys, 188 B). `record_preview` and `entry` are 414 B together. The remaining ~4 KB is JSON structure and indentation (nesting adds whitespace at each level). Guidance and the case README, left whole by the non-goals, are 17 KB of the 42 KB.
- **Plain `describe` grew** (cardiacFOAM 42,273 → 54,068; cardiacSubstrateFOAM 22,190 → 29,451) by construction: plain `describe` now holds the stack-level content once, `capability_manifest` (35,158 B compact: `utility_manifests` 30,002, `plugin_identity` 2,900, `allowed_commands` 1,996, `samplable_fields` 172) and `plugin_catalogs` (2,574 B compact), which the record-level commands no longer repeat; the before output held only `utility_manifests`.
- **`catalog --entry` is unchanged for cardiacFOAM** (it is the full-detail tier, +17 bytes) and shrinks for cardiacSubstrateFOAM only by the documents its case does not hold (-12% in total, from -28% for `idealizedHeart` to -1% for `idealizedHeartPigTransmural`, whose case holds nearly every document).
- **Active-key counts for cardiacFOAM `singleCell`, after:** 61 active keys, 14 reachable groups, 19 keys ruled out (the spec estimated 66 active).

### What the first baseline showed (2026-11-16, Sonnet, 3 trials, omniD `f1e3c537`)

- **Agents do not read the 317 KB output whole.** Each one piped
  `describe --entry` through `head` or `grep`. All of an agent's tool results
  added up to only 50–56 KB in each trial.
- **The tokens go elsewhere.** Each trial took 26–29 turns. Every turn re-reads
  the whole conversation so far, so an agent read 0.97–1.17 M cached tokens,
  against a starting context of about 42k.
- **So what the big output costs is turns, not one large read.** Truncated
  output hides the keys the agent needed (`outputVariables.ionic.export`,
  `activeTensionModel`). It then spent turns grepping `describe` output, the
  case files, `AGENT_GUIDE.md`, and in two trials the native C++ (`src/`).
- **The measures that matter are success, turns and total input tokens**
  (cached plus new), not bytes printed.
- **The task setup had two flaws, fixed before the baseline was rerun.**
  - The environment file found the build through `$HOME`, which the isolation
    had changed. Every agent spent turns working that out.
  - The brief left the choice of active-tension model open. That is a physics
    decision, so two agents correctly stopped and asked for it.
  - The rerun's brief names NashPanfilov, and the environment file uses
    absolute paths. The first run is kept as `results/before-v1`.

**The baseline the "after" run is compared with** is
`~/omnid-agent-trials/results/before` (Sonnet, 2026-11-16):

| trial | success | turns | input tokens (cached + new) | tool-result bytes | seconds |
|---|---|---|---|---|---|
| 0 | yes | 18 | 750k | 62 KB | 331 |
| 1 | yes | 16 | 566k | 43 KB | 98 |
| 2 | yes | 24 | 982k | 48 KB | 207 |
| median | 3/3 | 18 | 750k | 48 KB | 207 |

- **The reruns didn't read the native C++ or reset `HOME`.** One trial grepped
  `AGENT_GUIDE.md` for how to write a sweep.
- **Trial 1 reports an `epicardialCells` output file.** It passes the check,
  but its case's `tissue` should be read before trusting that its result
  matches the brief.
- The "after" run uses the same task, model, guidance roles and three repeats.

## Decided by the owner

- Approach B, layered by case (2026-11-15).
- omniD does not interpret the agent's message. B was presented as the
  alternative to message-based ranking (C).
- The builder runs the before/after agent trial, on the owner's Claude
  subscription rather than API credit (2026-11-16). The "before" run is taken
  on `main` before any of this work lands.

## Left to the builder

- The partition member's name and signature, and how the plugin supplies its
  context builder to the layer.
- Group naming for reachable keys, as long as it is deterministic and stable
  across runs.
- How `catalog --key` expresses a group's pattern. Add a flag only if no
  existing pattern can select exactly a group.
- The order of work. Suggested: deduplication first (the smallest change),
  then light form, then the partition, then the guidance pointers, then the
  measurement.

## Result (2026-11-16)

The "after" trial reran the baseline unchanged: same task, same Sonnet model,
three attempts. The only difference was omniD, built from branch
`feat/agent-context-layering` at `e1eaf47d` and frozen in
`~/omnid-agent-trials/venv-after`. The results are in
`~/omnid-agent-trials/results/after`.

| | before (median, range) | after (median, range) |
|---|---|---|
| success | 3/3 | 3/3 |
| turns | 18 (16–24) | 16 (13–21) |
| input tokens, cached and new | 750k (566k–982k) | 659k (499k–790k) |
| tool-result bytes | 48 KB (43–62) | 48 KB (43–61) |
| omniD refusals | 2 (1–2) | 0 (0–1) |
| wall time | 207 s (98–331) | 135 s (87–143) |

- **The medians moved the expected way:** about 12% fewer input tokens, two
  fewer turns, and fewer refusals.
- **This is not significant.** With three trials per side the ranges overlap,
  so the result is a direction, not a measured effect.
- **What changed in the reading.** Two of the three "after" agents read about
  20 KB of `describe --entry` in a single call. Before, agents cut it short
  with `head` or `grep`. So the light form is read whole, as intended.
- **No agent used `catalog --group`.** The task needed only keys that were
  already active.
- **Every agent first ran the stale `cai` output variable into a failing
  solve.** The extra turns that remain are spent there. That is the separate
  pre-run validation gap (an ionic-model switch leaves the case's own export
  list stale), not something this design addresses.
- **What a firmer number needs:**
  - more repeats per side, at least 10;
  - a task that needs a feature the case does not hold, such as adding an ECG
    domain, so that the reachable lines and `catalog --group` get exercised.
