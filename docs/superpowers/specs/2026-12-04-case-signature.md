# Case signature: a record finds its case by physics, and its path is only a hint

**Status:** phase 1 implemented on `claude/case-signature`: the core seam, and one migrated record
(`manufacturedMonodomainPseudoECG`). Other records are migrated with this document.

## Why

omniD follows each solver's current main or a released version, and discovers what it needs from the
supplied checkout. A record that names its case by path alone breaks when the solver moves a tutorial
(cardiacFOAM moved `manufacturedSolutions/monodomainPseudoECG` to `manufacturedSolutions/monodomain/cube`,
and PR #88 split `benchmarks/NiedererEtAl2011verification/` into `monodomain/`, `bidomain/`, `eikonal/`).
Worse, it would silently run whatever case now sits at the old path. A signature states what the case
*is*, so omniD can find it after a move and refuse when the case at the path has become something else.

Searching inside a supplied cases root is allowed discovery (CLAUDE.md, "Supplied versus discovered"):
the root is supplied, the search is declared, and there is no default root.

## The signature

`omnidriver.core.tutorial_records.CaseSignature`, the record's `signature` field (default `None`):

| field | meaning |
|---|---|
| `selections` | `{"<document>:<dotted.key>": value}`: the model selections the case's files make, in the study-key notation an agent writes studies in. `value` is the selection **as the file spells it** (a word, integer or boolean), `ABSENT` (the case does not set the key), or a tuple of values any of which matches. |
| `regression` | `True` when the case must carry the stack's regression script (the case file with role `case.regression_test`; for OpenFOAM stacks `regression/regressionTest.sh`, declared in `openfoam-environment.yaml`). Default `False`. |
| `documents` | Case-relative files the case must hold, by **presence only**: what tells a case from its siblings when they agree on every selection (a dictionary only that case's workflow reads). Default `()`. |

What goes in `selections`:

- the selections that make the case the physics it is: for cardiacFOAM the myocardium solver, the ionic
  model, the verification model, the ECG solver and its verifier, the tissue model; for openCARP the
  `.par` selections (`bidomain`, the ionic model `imp`, ...); for TorchCor the `case.json` model keys.
- the mesh dimension **only where it is fixed and a file names it** (cardiacFOAM's
  `monodomainSolverCoeffs.dimension`, spelled `'"3D"'` since the file quotes it). A dimension an axis
  switches is no part of the signature, and neither is one only the mesh fixes: reading a mesh's
  dimension needs the mesh, which a case may only generate when it runs.
- a key the case must not set, as `ABSENT` (`omnidriver.core.tutorial_records.ABSENT`), or as one alternative of a
  tuple: cardiacFOAM's eikonal cable requires `ecgDomains` and `eikonalSolverCoeffs.conductionNetworkDomains`
  absent, and `eikonalSolverCoeffs.verificationModel.type` to be `(ABSENT, "none")`, since the solver builds no
  verifier for a missing block or for `none`. Core gives `none` no meaning; the record spells the alternative.
- enough selections to tell the case from its siblings under the root. Check by running `describe` against
  an export of the solver's main: a refusal `record_case_ambiguous` lists the siblings that matched.

What goes in `documents`: a file whose presence is what the case is, when no selection, present or absent, tells it
apart, and only then. The cond2cardiacFOAM slab variant holds `system/setPurkinjeSlabDict`, whose keys are all
numeric, where its tree siblings hold `generatePurkinjeTreeDict`. A document is named by its path, not by a stack case-file
role: roles name the layout every case of a stack shares (`openfoam-environment.yaml`), and a file that tells one
case from its siblings belongs to that solver, so a role for it would put a solver's file in a layer that must not
know it. A document a selection already reads is refused as redundant, since reading it requires it.

What never goes in: tolerances, parameter values, time steps, resolutions, electrode positions. Tutorials
change them legitimately. A selection the record's own axes switch is written as the tuple of every value
the axes set (the pseudo-ECG record accepts both manufactured fields' tissue verifiers).

A slot is a path in the file as the solver reads it today. When the solver restructures a dictionary (the
2026-11 move of `ecgDomains` to the top level of `electroProperties`), the signature must follow, and until
it does the record refuses by name, which is the point.

Construction refuses (`TutorialRecordError`): no selection (an empty signature matches every case), a slot
that is not `document:dotted.key`, a document escaping the case, an empty or non-scalar value other than `ABSENT`; a `documents`
entry that is empty, escapes the case, repeats, or is already read by a selection. A record must
declare `native_case_relpath`, a `signature`, or both; with a signature the path may be `None`.

## Resolution

`omnidriver.core.case_signature.resolve_record_case(record, cases_root, *, driver_context)` returns the
record with `native_case_relpath` set to the case it resolved, and a `case_resolution`:

| situation | result |
|---|---|
| no signature | the record unchanged; `{"by": "path", "path": hint}` |
| the hinted directory exists and matches | `{"by": "hint", "path": hint, "signature": ...}` |
| the hinted directory exists and differs | refused `record_case_differs` |
| the hinted directory exists and the reader cannot settle a slot of it (see below) | refused `record_case_unreadable` |
| no hint, or the hinted directory is gone, and exactly one directory matches | `{"by": "signature", "path": found, "hint": hint, "signature": ..., "unchecked": [...]}` |
| ... and none matches | refused `record_case_not_found` |
| ... and several match | refused `record_case_ambiguous` |
| the stack has no config-value reader or comparator | refused `record_case_unreadable` |

A directory **matches** when, for every selection, the stack's config-value reader returns a value at
that slot and the stack's case-value comparator agrees it with one of the declared values, or returns no value
(`None`) from a document the directory holds and `ABSENT` is one of them; when every one of
its `documents` is a file in it; and, with `regression`, when the regression case file exists in it. The
**candidates** are every directory under the root holding all the documents the selections read; hidden
directories are not walked, and neither is the supplied repository's `configuration_checks` folder. A directory lacking one of the `documents` is still a candidate, so a refusal lists
it as a near miss. The walk
happens only when the hint fails.

Absence is a fact the reader reports, never an inference from a failure. A missing document is no absence: the
slot differs (and the directory is no candidate). The reader is called `read(case_root, document, key_path)`, and
a slot it cannot settle is **unresolved**, never absent and never a difference:

- *unreadable*: the reader refuses the document (`ValueError`, `OSError`);
- *undetermined*: the reader raises `omnidriver.core.plugin_interface.ConfigValueUndetermined`, saying the case alone
  cannot tell whether, or to what, the key is set. An undetermined slot fails to match `ABSENT` and fails a value
  selection alike. `declares` shows the slot as `"unreadable"` or `"undetermined"`.

A reader must return a value for every key that is set: the OpenFOAM reader returns a set sub-dictionary as its
text.

A **searched** directory with an unresolved slot and no slot that differs might match: it is no match and no
refusal, and the search lists it as `unchecked` (`path`, `document`, `status`, `reason`, and the unresolved
`slots`). A directory with a slot that clearly differs is an ordinary non-match, whatever else is unresolved in it.
With exactly one match the record resolves `by: signature` and carries the list, and the plan adds the warning
`record_case_search_unchecked` naming each; refusing would block a real case for an unrelated file the reader
cannot settle. `record_case_not_found` and `record_case_ambiguous` list `unchecked` too. The **hinted** case with
an unresolved slot and nothing that differs is refused `record_case_unreadable`: the record names it, so omniD
does not pass over it.

**Configuration checks.** A solver repository may declare, in its own `omnidriver.toml`,
`configuration_checks = "<path>"`: cases that exercise configurations rather than physical problems, some of which
hold a tutorial's dictionaries unchanged (cardiacFOAM's `configurationChecks/variants/eikonal` holds the eikonal
cable's selections exactly). The search skips that folder; a hint may still point into it. It is read only from the
supplied repository (`Repository.configuration_checks`), like `tutorials`; without it the search walks everything.

Run output inside the root (a sweep's case copies) is a candidate too,
so a root with run output in it may be ambiguous: hand omniD a clean tree, as `check` already asks.

Every refusal is the one omniD refusal shape (`{"status": "failed", "code", "error", "refusals"}`); its
one diagnostic's `detail` carries:

- `record_case_differs`: `path`, `signature`, `declares` (the value read at each slot, `"absent"` where the case
  does not set it, `"present"` where it does and the slot accepts only absence, `null` where the document is
  missing; `true`/`false` for each of the `documents`, and `regression`),
  `differs` (the slots that disagree), `matching_elsewhere` (directories that do match: a hint to the
  agent, never taken).
- `record_case_not_found`: `hint`, `signature`, `candidates` (`path`, `declares`, `differs`), the closest first.
- `record_case_ambiguous`: `hint`, `signature`, `candidates` (`path`, `declares`).
- both searches add `unchecked`, and `excluded`, the configuration-checks folder skipped, when the repository
  declares one.
- `record_case_unreadable` from the hinted case: `path` (the case), `document`, `status`, `reason` (also as
  `error`), `slots`.

A signature's JSON (`signature.selections`) writes `ABSENT` as `"absent"`.

## Where each piece lives

- **Core** names no file format and no solver word. It owns the `CaseSignature` record field, the walk,
  the rules and the codes, and reads cases only through two contract members that already exist, are
  optional, and already refuse by name when absent for running a record (`get_config_value_reader`,
  `get_case_value_comparator`). No new contract member was needed. The regression case file is found by
  the profile role `case.regression_test`, which core already declared (`regression_script` moved from
  `conformance/report.py` to `core/case_signature.py`).
- **`omnidriver-openfoam`**: the matcher is its reader (`dictionary_scope.read_dictionary_value`) and comparator
  (`literals.values_agree`, so `yes` agrees with `true`, and a quoted word must be declared quoted). cardiacFOAM
  and cond2cardiacFOAM share both, and so the matcher; nothing in either solver package reads a signature. The
  reader reads a dictionary as OpenFOAM does (`includeEntry`, `removeEntry`, `entry::New` in v2412's
  `src/OpenFOAM`):
  - `#include` and `#includeIfPresent` splice the file in at the scope where they stand, top level or inside a
    sub-dictionary; `<case>`, `<constant>`, `<system>` and `$FOAM_CASE` name the case root, a relative path the
    including file's folder, and an included file's own includes resolve the same way;
  - a missing `#includeIfPresent` target contributes nothing: genuinely absent;
  - `#remove name` and `#remove (a b)` drop the entries from the enclosing dictionary at that point;
  - a repeated key takes its last value and a repeated sub-dictionary merges into the earlier one (the default
    input mode, `MERGE`), so an include overrides what precedes it and is overridden by what follows;
  - `$name;` splices in the sub-dictionary it names (`$:a.b` from the top level, `$name` from the enclosing
    scopes, as `csearchScoped` does);
  - what the case alone cannot resolve makes every key the directive could reach **undetermined**, unless a later
    entry settles it: `#includeEtc` (it needs an install, and supplied-not-discovered says not to look for one),
    `#includeFunc`, a missing `#include` target, a path with any other variable, a macro the reader cannot follow,
    a regular-expression `#remove`, and a value computed by `#calc` or `#codeStream`.

  `tutorials/**/local/` is git-ignored in cardiacFOAM: each `Allrun` writes its per-run options there (e.g.
  `local/verifier`, and `#remove ecgDomains` into `local/ecg` for 1D and 2D runs). In a clean tree the committed
  dictionary is the case's default, as the solver would read it; in a tree where `Allrun` has run, the signature
  reads what that run selected, and a record may then differ at its hint. Hand omniD a clean tree.
- **openCARP** (describe only): its reader reads a `.par` key (`get_config_value_reader` in
  `opencarp/plugin.py`) and its comparator compares by `value_kind`; core passes `"enum"`, so values are
  compared as text. A signature would name `<case>/<file>.par:<key>` slots, e.g. the model selections of
  `02_EP_tissue/03E_study_resolution/nversion.par`. openCARP declares no `case.regression_test` role, so
  `regression` stays `False`.
- **TorchCor** (describe only): its reader reads a dotted key of `case.json`, its comparator compares
  JSON values by type. A signature names `case.json:<dotted.key>` slots; no regression role.

## How it is reported

- `describe` (no entry): each record lists `native_case_relpath` (the hint) and `case_signature` (`null`
  when it declares none).
- `describe --entry`: `entry.entry_path` is the resolved path, `entry.case_resolution` says how.
- `plan --strict`, `sweep-plan`, `sweep-run`: `resolved_entry.entry_path` and `resolved_entry.case_resolution`;
  the run document's `resolvedEntry.entryPath` and `resolvedEntry.caseResolution`; and a case found away
  from its hint adds the `info` diagnostic `record_case_found_by_signature`, naming both paths, to the
  plan's validation diagnostics. It is not an error: the agent sees the move, and the plan proceeds. A search
  that left cases `unchecked` adds the `warning` `record_case_search_unchecked`, naming each with its document and
  reason (`detail.unchecked`); the plan proceeds.
- `check`: each record entry carries `case_resolution`; a refusal makes the entry
  `status: case_unresolved` with the refusal under `refusal`, and no check runs for it.
- `catalog --entry` resolves the same way.

Every operation resolves once at its entry, and everything after it (staging, the record surface, the
conformance checks, the regression run) reads the resolved `native_case_relpath`.

## Migrating a record (for the agents doing the rest)

1. Read the case on the solver's main, never a frozen copy: `git -C <checkout> archive origin/main | tar -x -C <scratch>/x`.
2. Write `SIGNATURE = CaseSignature(selections={...}, regression=...)` beside the record, from the
   case's own files, by the rules above. Set `signature=SIGNATURE`; point `native_case_relpath` at the
   current path. A record whose case has a `regression/regressionTest.sh` sets `regression=True`.
3. Run `omnidriver describe --repo <scratch>/x --entry <record>` (`--plugin opencarp --cases-root ...` for
   a solver with no repository) and read `entry.case_resolution`: `by: hint` is the goal. A
   `record_case_ambiguous` names siblings to tell apart; add the selection that differs, a key the siblings set
   and the case does not (`ABSENT`), or, when they agree on every selection, a document only the record's case
   holds. A sibling under the repository's configuration checks needs none of these once the repository declares
   `configuration_checks`.
4. Test the matcher, not the solver: build case trees in `tmp_path` from the solver's files copied verbatim
   into `tests/fixtures` (with their source path, no commit), as
   `packages/omnidriver-cardiacfoam/tests/test_case_signature.py` does. Never assert where a case lives in
   the solver.
5. Do not change records that share a case folder with another's signature: two records may share one case
   (the cable records do); each resolves on its own.

Things a migrating agent should know:

- `niederer2011` points at `benchmarks/NiedererEtAl2011verification`, which on main is three cases
  (`monodomain/`, `bidomain/`, `eikonal/`). A signature on `myocardiumSolver` resolves the record to one of
  them; whether the record becomes three records is that agent's call with the owner.
- Records with workflow variants keep one signature: the variants are routes through one case.
- cond2cardiacFOAM's three `idealizedHeart/*` records are three sibling cases of one study. The two tree
  variants are told apart by their tree dictionary's model selections, the slab variant by holding
  `system/setPurkinjeSlabDict`.
- An unsigned record is unchanged (`by: path`), so migration can proceed one record at a time.
