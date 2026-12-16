# cardiacFOAM's per-topic dictionaries: the omniD change

What omniD must change to plan and run cardiacFOAM `development`, where the
electro model reads one dictionary per topic and five tutorials became folders
of sibling cases (#117, merged 2026-12-14 with #101, #111, #114, #115 and
#116). Every fact about cardiacFOAM below was read on `development`: its C++,
its tutorials and its `CHANGELOG.md` `[Unreleased]` section.

## Branches

cardiacFOAM keeps `main` for the last release (v0.1) and takes every pull
request into `development`. omniD mirrors that:

| omniD | follows | state |
|---|---|---|
| `main` | cardiacFOAM v0.1, cond2cardiacFOAM v0.9.0, openCARP v18.1, TorchCor 1.0.6 | the records plan against v0.1 |
| `development` | cardiacFOAM `development`; the others as on `main` | this change |

- Work for this change goes on branches cut from omniD `development` and merges
  into it.
- A change that does not depend on the layout (core, other plugins) goes to
  `main` and is merged into `development`.
- omniD `development` merges into `main` when cardiacFOAM releases
  `development`, so that omniD `main` always plans the solvers' released
  versions.
- Drift shows on the day a native pull request merges, not at release: every
  record is planned `--strict`, and the scanner's `--uncatalogued` and
  `--unread` reports are run, against a `git archive` of cardiacFOAM
  `development`. This reports and never gates, like `omnidriver check`.

## Where omniD stands on `development` today

Planned `--strict` against an archive of each branch:

| record | cardiacFOAM v0.1 | cardiacFOAM `development` |
|---|---|---|
| `cable1DCVConvergence` | blocked only by the unsourced OpenFOAM environment | `declares other physics than the record's signature` |
| `singleCell` | same | same |
| `electroHeartMonodomain` | needs its generated mesh | same; the folder is now three sibling cases |

The signatures refuse each case instead of running other physics. Until
this change lands, no cardiacFOAM record plans against `development`.

## What #117 merged

### The files and how the C++ reads them

`electroDictionaries` opens every file through `io(file)`. The file names are
`static const word` members: `rootFile`, `myocardiumFile`, `ionicFile`,
`conductionSystemFile`, `torsoFile`, `ecgFile` and `activeTensionFile`.

| file | read when | holds |
|---|---|---|
| `electroProperties` (root) | always | `electroModel electrophysiology\|singleCell` (`dictionaryKeyCheck::checkValue`). Tissue: `torsoCoupling none\|bath\|leadField`, the switches `conductionSystem` and `ecg` (each required, `get<Switch>`). Single cell: the `activeTension` switch, `singleCellStimulus`, `writeAfterTime`, `writeFrequency` |
| `myocardiumProperties` | `electroModel electrophysiology` | first entry `myocardiumModel monodomain\|bidomain\|eikonal` (checked the same way); every tissue key, flat; the optional `electroporation` sub-dictionary (#115) |
| `ionicProperties` | the selected model integrates a cell model | `ionicModel` or `ionicModels`, `tissue`, the ODE keys, `ionicHeterogeneity` |
| `conductionSystemProperties` | `conductionSystem yes` | one entry per network, holding its own `ionic { }` and `coupling { type …; }` |
| `torsoProperties` | `torsoCoupling` other than `none` | the torso keys, flat |
| `ecgProperties` | `ecg yes` | one entry per ECG domain, each with its own `electrodePositions` and `verificationModel` |
| `activeTensionProperties` | by `electroDictionaries`, for a single cell with `activeTension yes` | the active-tension model; read from `constant/`, never from a region |

- **The cell model reads two files as one.** It sees `ionicProperties` with the
  entries of `myocardiumProperties` added (the root's for a single cell).
  `ionicProperties` wins where both hold a key. So a key an ionic model reads
  may sit in either file.
- **Unchanged:**
  - `physicsProperties` (`type electroModel;`);
  - `prePacingProperties`;
  - `electroMechanicalProperties`;
  - the electromechanical cases' `constant/electro/` region (electromechanics
    stays parked).
- **Gone as keys:** `myocardiumSolver`, every `<x>SolverCoeffs`,
  `electroDomainCoupler`, `ecgDomains`, `conductionNetworkDomains`,
  `domainCouplings` and `vm1DRest`. `myocardiumSolver` and
  `electroDomainCoupler` remain only as C++ class names.
- **Gone from the C++:** the key-level checks (`[Unreleased]` "Removed"). The
  selector checks remain: `checkValue`, runtime selection and `Foam::Enum`.
  omniD's catalogue is now the only place that refuses, before the run, a key
  unknown to its file, a key the selected model does not read, or a key in
  the wrong file (naming the right one).

### Variants

Every option of a varied dictionary, the default included, is a
`constant/<file>.<variant>`. The plain `constant/<file>` is a relative
symlink, tracked in git, to the default. `Allrun` re-points it and
`Allclean` points it back. There are 15 links in 10 cases:

| case | link → default |
|---|---|
| `manufacturedSolutions/monodomain/cube` | `electroProperties` → `.pseudoECG`, `myocardiumProperties` → `.anisotropic` |
| `manufacturedSolutions/monodomain/sphericalShell` | `electroProperties` → `.noECG` |
| `manufacturedSolutions/eikonal/cube` | `electroProperties` → `.eikonalECG`, `myocardiumProperties` → `.rotated`, `ecgProperties` → `.five` |
| `manufacturedSolutions/eikonal/sphericalShell` | `electroProperties` → `.noECG` |
| `manufacturedSolutions/eikonal/coupled1D3DSphere` | `electroProperties` → `.graph` |
| `manufacturedSolutions/leadFieldECG` | `myocardiumProperties` → `.monodomain.anisotropic`, `torsoProperties` → `.slab`, `ionicProperties` → `.monodomain` |
| `manufacturedSolutions/bathBidomain/slab` | `torsoProperties` → `.groundElectrode` |
| `manufacturedSolutions/bathBidomain/sphericalShell` | `torsoProperties` → `.insulated` |
| `benchmarks/NiedererEtAl2011verification/bidomain` | `myocardiumProperties` → `.equal` |
| `electrophysiologyProtocols/ionicHeterogeneity` | `ionicProperties` → `.default` |

### Tutorials

| omniD record(s) | v0.1 | `development` |
|---|---|---|
| `electroHeart{Monodomain,Hybrid,Eikonal}` | `idealizedHeart/electroHeart`, an `electroProperties.<word>` overlay | `idealizedHeart/electroHeart/{monodomain,hybrid,eikonal}` |
| `ionicPathology{Ischemia,Brugada}` | `idealizedHeart/pathos/ionicPathology`, overlay | `…/ionicPathology/{ischemia,brugada}` |
| `purkinjeRestitution2D{Antegrade,Retrograde,Monodomain}` | one folder, `electroProperties.<word>` and `system/controlDict.<word>` overlays | `electrophysiologyProtocols/purkinjeRestitution2D/{antegrade,retrograde,monodomain}` |
| `idealizedTorso` | `idealizedHeart/idealizedTorso` | `…/idealizedTorso/leadField`; a `bath` sibling has no record |
| — | `electroMechHeart` | `…/electroMechHeart/{monodomain,eikonal}`; no record (electromechanics parked) |

- Each sibling the records sign with `regression=True` carries its own
  `regression/regressionTest.sh`: the three electroHeart cases, the three
  restitution cases and `idealizedTorso/leadField`.
- `runPurkinjeGraph` names its network with `-network` (it was
  `-conductionDomain`).
- The 53 study JSONs under the tutorials' `setup/studies` already use the new
  files:

  | file | keys set |
  |---|---|
  | `myocardiumProperties` | 29 |
  | `ionicProperties` | 14 |
  | `torsoProperties` | 5 |
  | `ecgProperties` | 4 |
  | `conductionSystemProperties` | 3 |

### New keys from the other merged pull requests

- `myocardiumProperties.electroporation` (#115).
- `ionicModels` inside `personalizedTemplates` (`eikonalECG`) and
  `activeTensionTemplates` (#116).
- The boundary non-orthogonal correction for fixed-value walls, and a
  corrected Gauss gradient scheme (#111). The scheme tables must accept the
  scheme. The eikonal cube's options that use it are axes to check.

The scanner reports each of these as `uncatalogued` until the catalogue
holds it.

## What changes in omniD

### 1. The catalogue and the readers

Everything in the plugin assumes one document with one selected
`<solver>Coeffs` block. The catalogue writes that block as the scope token
`$ELECTRO_MODEL_COEFFS`, which `dict_entries_catalog.py` uses 242 times.

| where | depends on | becomes |
|---|---|---|
| `dict_entries_catalog.ELECTRO_PROPERTY_ENTRY_GROUPS` | one document; `applicable_when`/`required_when`/`forbidden_when` on `myocardiumSolver: <x>Solver` | one group per file, with flat paths and no token; conditions on the root's `electroModel`, `torsoCoupling`, `conductionSystem`, `ecg` and `activeTension`, and on `myocardiumProperties:myocardiumModel` (`monodomain`, no `Solver` suffix) |
| `common_dict_entries` (`$ELECTRO_MECHANICAL_COEFFS`, `_PRE_PACING_SOLVERS`, the `ecgDomains.<name>` and `conductionNetworkDomains.<name>.purkinjeGraphModelCoeffs` re-rootings) | the Coeffs blocks; the old block names | `electroMechanicalProperties` flat; `conductionSystemProperties:<network>.{ionic,coupling}`; `ecgProperties:<domain>`, with `electrodePositions` inside each domain |
| `cardiacfoam_plugin.get_dictionary_catalog`, `get_owned_documents`, `plugin.yaml` `case_profile` | three documents, `electroProperties` required | the root required; each topic file conditional on the root, as in the table above |
| `record_key_validation` (`ELECTRO_DOCUMENT`, `_COEFFS_TOKEN`, `_coeffs_names`, `record_key_catalog`, `partition_record_keys`) | study keys valid only in `constant/electroProperties`, under a `<solver>Coeffs` the menu sanctions | one `CataloguedDocument` per file; the selectors read from the root and `myocardiumProperties`. Today a study key `constant/myocardiumProperties:conductivity` is refused as an unknown document |
| `validation.electro_rule_context`, `case_diagnostics` and the cross-field rules | a context of the Coeffs block's leaves plus `myocardiumSolver`, `torso.` and `ecgDomains.`; rules match `conductionNetworkDomains.`, `domainCouplings.`, `.electroDomainCoupler` and `.purkinjeGraphModelCoeffs.` | a context composed from the files the root declares, each under its own prefix. A coupling now lives inside its network, so `_evaluate_block_references` has nothing left to check and goes |
| the cell model's two files | — | one rule, not duplicated entries: a key an ionic model reads is catalogued once, in `ionicProperties`, and accepted in the owner file (`myocardiumProperties`, or the root for a single cell). If both files hold it, the plan says `ionicProperties` wins |
| `detection`, `case_introspection.resolve_case_models` | `myocardiumSolver` and `ionicModel` read from the Coeffs block | `electroModel` from the root, `myocardiumModel` from `myocardiumProperties`, `ionicModel` from `ionicProperties` (or each block of `ionicModels`), the active-tension model from `activeTensionProperties` |
| `artifacts_predictor` (7 reads of `constant/electroProperties`) | the presence of `ecgDomains` and `conductionNetworkDomains` blocks | the root's `ecg` and `conductionSystem` switches, then the entries of `ecgProperties` and `conductionSystemProperties` |
| `physics_layout.region_of` | the region names inside `<electroMechanicalModel>Coeffs` | read flat |
| `ionic_catalog_verification` | `$ELECTRO_MODEL_COEFFS.*` overrides and `myocardiumSolver singleCellSolver` | `ionicProperties` keys and `electroModel singleCell` |
| `dict_key_allowlist.json` | token paths | rebuilt from the new catalogue |

Which file each old key moves to is settled by the files `development`'s
tutorials write. The scanner (§2) confirms it.

### 2. The C++ key scanner

The OpenFOAM layer's scanner places a read in a document by the IOobject name
it is opened with (`document:<name>`), or else by the catalogued keys read on
the same dictionary (`dict_keys_scanner.locate`). The scan of `development`'s
`src/`, before any catalogue change:

| | v0.1 | `development` |
|---|---|---|
| reads | 730 | 692 |
| rooted at a `document:` | 11 | 8 (`prePacingProperties` 5, `electroMechanicalProperties` 3); **none in the seven electro files** |
| reads with no root | 78 | 91; the new ones are `printElectrophysiologySummary.H` (18) and `electroDictionaries.C` (4) |

Two gaps, both solver-free, are fixed in the OpenFOAM layer and never as a
cardiac special case:

- **A file name held in a constant.**
  - `root_(io(rootFile))` and `read(myocardiumFile, true)` reach
    `IOobject(file, …)` through a parameter. The parameter is a
    `static const word` initialised with a string literal.
  - Following the argument to that literal gives each read its `document:`
    root.
  - Today the root keys get only `member:electroDictionaries:root_`.
- **A dereferenced `autoPtr`.** `myocardiumPtr_().get<word>("myocardiumModel")`
  gets no root at all. The scanner should treat `xPtr_()` as the member
  `xPtr_`.

Placement by key alone was approximated by matching each top-level
dictionary's keys against the files `development`'s tutorials write them in.
Of 121 top-level dictionaries:
- 68 fall in exactly one file;
- 47 read no key a tutorial sets at top level, which includes the network and
  ECG entries one level down;
- 6 fall in several.

Of those 6, four are real:
- `ionicHeterogeneity`, `batchedIntegrator` and `singleCellStimulus` are read
  through the merged cell-model dictionary, so they fall in two files by
  design (§1, the cell model's two files);
- `phiERefPoint` is read from `myocardiumProperties` or `torsoProperties`, as
  on v0.1.

The other two are artefacts of the approximation: `chi`, `cm` and
`verificationModel` in a network, and `solver` in a linear solve. The real
check is the scanner report with the new catalogue: `uncatalogued`, `unread`
and `disagreement` reach 0 again, as on v0.1.

### 3. Records

22 of the 25 record modules depend on the layout:
- 106 lines name `ELECTRO_PROPERTIES`;
- 81 lines call `electro_slot(`;
- about 40 axes, derivations and key paths patch or read `<x>SolverCoeffs`,
  `conductionNetworkDomains`, `domainCouplings`, `ecgDomains` or `torso`.

| where | change |
|---|---|
| `case_outputs.ELECTRO_PROPERTIES`, `electro_slot`, `WITH_DEFAULT_VALUES` | one constant per file; every slot names its file; the solve declares one `<file>.withDefaultValues` per file the reader reads |
| `routes.SOLVE_DOCUMENTS`, `set_manufactured_fields_step`, `build_lead_fields_step`, and the explicit `consumes` in `manufactured_monodomain_1d3d`, `manufactured_eikonal_1d3d`, `ionic_heterogeneity`, `purkinje_restitution_2d`, `cable_1d_restitution` | consume the root plus the files the step reads |
| signatures: `myocardiumSolver = <x>Solver` | `electroProperties:electroModel = electrophysiology` and `myocardiumProperties:myocardiumModel = <x>`; the single cell `electroProperties:electroModel = singleCell` |
| signatures with `ecgDomains` / `conductionNetworkDomains` `ABSENT` (`cable_1d_eikonal_cv`, `manufactured_monodomain_pseudo_ecg`) | the root's `ecg no` / `conductionSystem no` |
| axes with a `scope=("<x>SolverCoeffs",)` parameter: `ionic_model_axis`, `s1_s2_protocol_axis`, `cable_1d_restitution._s1_s2_protocol_axis`, `idealized_heart.purkinje_tree_axis`, `manufactured_solution_axes.dimension_axis`, `manufactured_shell_axes.verifier_n` | take a document and drop the scope; `ionic_model_axis` and `dimension_axis` write into two or three files |
| `manufactured_lead_field_ecg.myocardium_axis` | picks `myocardiumProperties.<monodomain\|bidomain>.<conductivity set>`; the three heart conductivity blocks collapse into `myocardiumProperties` |
| `manufactured_eikonal_1d3d`, `manufactured_monodomain_1d3d`, `purkinje_restitution_2d` coupling keys | `conductionSystemProperties:<network>.coupling.{type,rPvj,…}`. The coupling's own name and its `conductionNetworkDomain` key go, and `vm1DRest` goes. The network's cell model moves into `<network>.ionic` |
| `purkinje_restitution_2d`'s `runPurkinjeGraph -conductionDomain purkinjeNetwork` | `-network purkinjeNetwork` |
| `conformance_studies` (23 studies, 80 old-layout lines; `_PURKINJE_COUPLING` reused by 5) | re-point each `patch`, `untouched` and `unknown_name` to its new file; each `unknown_name` stays a near miss of a key in its new document |

### 4. Split tutorials and variants

- **The split removes code.**
  - `_variant_input`, `_variant_signature`'s overlay document and
    `VARIANT_INPUT_NAME` all go.
  - Each split record points at its sibling folder, with the same signature
    selections in the new files.
  - omniD hard-codes no regression reference path: `regressionTest.sh` is
    found by its file role, and `get_regression_environment` walks up to
    `regression/lib.sh` from any depth.
- **A record signs through the tracked link.** The case reader follows the
  link to the default, as the C++ does.
- **An axis that picks a variant does what `Allrun` does.** It replaces the
  plain `constant/<file>` in the staged copy with a link to
  `<file>.<variant>`. The tracked tree is never written.
  - The stagers do not agree on links. Most copy with `symlinks=True`. Two
    copies dereference and leave a plain file holding the default: the
    `sweep_runner` copy without `symlinks=True`, and `conformance.checks`
    staging a record's case.
  - Replacing the plain path with a link works either way, so the axis does
    not depend on the stager.
  - A case write through `commit_case_write` to a linked file must keep the
    link's meaning. Test both shapes.
- **`idealizedTorso/bath`** can take a second record once the
  `torsoCoupling` selector is an axis.

### 5. Tests and fixtures

| scope | dependence | change |
|---|---|---|
| cardiacfoam fixtures (30 electro dictionaries, 3,155 lines; 4 case folders that split) | verbatim copies of the v0.1 layout | re-copied from `development`: per-topic files, links included, and the sibling folders |
| tests that edit fixture text (`test_validation`, `test_rules_on_fixture_cases`, `test_manufactured_eikonal_1d3d_sphere_record`, `test_case_signature`, `test_torso_layout`, `test_ecg_is_3d_only`, `test_record_signatures`, …) | the edit targets an old key or file | rewritten with the fixtures |
| 42 of 70 cardiacfoam test files name the old layout | old paths | follow the catalogue and records. `test_detection`'s Coeffs-depth cases and `test_override_round_trip`'s "lands inside the Coeffs block" no longer mean anything and go |
| OpenFOAM tests and core tests | cardiac strings used as example data for generic machinery | nothing fails. Refresh the verbatim C++ snippets the scanner tests rely on, and add the constant-held file name and `autoPtr` cases from §2 as verbatim snippets of `electroDictionaries.C`. Add the new file and selector names to core's `_CARDIAC_TOKENS` denylist |

Whether fixtures stay as copies, or tests read a supplied cardiacFOAM
checkout as the verifier reads cardiac-mms, is the owner's decision. Until
then they are re-copied.

### 6. Docs and benchmarks

- These change on omniD `development`:
  - `guidance.md`;
  - the partition paragraph of `ARCHITECTURE.md`;
  - the case-signature spec's examples;
  - the reference parts of `docs/solver-learning/` (conduction graph,
    cross-solver variables).

  The run history stays as written.
- The nine Niederer `cross_*` benchmark requests name
  `constant/electroProperties` only in free-text notes. These are never
  parsed and their digests are pinned, so leave them.

## Order

All on omniD `development`, after `omnidriver build` was retired
(svcHeidi/omniD#11), so nothing writes a whole case from the catalogue any
more.

1. **The scanner's two gaps (§2)**, in the OpenFOAM layer, with verbatim
   snippets. Re-scan `development`: the seven electro files get `document:`
   roots.
2. **A catalogue per document**, with the readers (`detection`,
   `case_introspection`, `physics_layout`, `record_key_validation`,
   `validation`, `artifacts_predictor`, `plugin.yaml`) and the cell-model rule.
3. **The scanner report against `development`'s `src/`.** `uncatalogued`,
   `unread` and `disagreement` reach 0, with the keys of #111, #115 and #116
   catalogued.
4. **Fixtures re-copied** from `development`, links and sibling folders
   included.
5. **Records, routes and conformance studies**, with the variant overlays
   removed and the variant axes made link-based.
6. **Tests**, then the three suite shapes and the five gates.
7. **Every record planned `--strict`** against an archive of cardiacFOAM
   `development`, and `omnidriver check` on a few.
8. **Docs.**

Steps 2–6 are one change: the plugin does not work halfway. Step 1 can merge
first, since it changes no catalogue.
