# Learning cardiacFOAM: the evidence log

**Method:** [`method.md`](method.md): a claim about what the solver or a
tool does is settled by a real run.
**Machine:** macOS arm64, the owner's workstation; OpenFOAM v2412
(`/Volumes/OpenFOAM-v2412`), cardiacFoam built into the user platform
directory. **Started:** 2026-09-26, by conformance Task 14.

Every entry records the command and what it printed (abridged). The native
tree is a `git archive` of the native feature branch's committed files (plan
§4, "a clean native tree"), never the owner's checkout. Runs happen in
scratch copies.

Sections: **R** was started by conformance Task 14 (P4); **G** by the tutorial plan's P5 (gmsh); **B** by step 5.4b-B (`manufacturedBidomain`). Merged 2026-09-26. **N** by step 5.4b-N (`niederer2011`); **E** by step 5.4b-E (`manufacturedEikonalECG`); **Q** by topic B Task 7 (the activation-probe reader), 2026-09-26. **X** by topic B Task 8 (openCARP against cardiacFOAM, the first cross-solver benchmark), 2026-09-26. **T** by the controller's TNNP integrator timing (owner question), 2026-09-26. **Y** by the Niederer campaign's 0.5 mm proof, 2026-09-27. Rows B11-B12, E4-E6 and N5-N6 were added by the review 54b fixes, 2026-09-26. Corrected 2026-09-26 (review 54b I4): this line did not name section E. **P** by PAR (niederer2011 in parallel), 2026-09-26. **BB** by step 5.4a (`manufacturedBathBidomain`), 2026-09-27. **S** by the controller's Niederer parameter and single-cell check (owner question: do both solvers solve the same problem?), 2026-09-27. **CABLE** by steps 5.2/5.3 (`cable1DRestitution`/`cable1DCVConvergence`), 2026-09-27. **MD1D3D** by the `manufacturedMonodomain1D3D` migration (replacing `manufactured_monodomain_1d3d` and `manufactured_purkinje_graph` together), 2026-09-27.

## CABLE. cable1DRestitution / cable1DCVConvergence (`electrophysiologyProtocols/cableProtocol/monodomain1DCableCV`, plan 5.2/5.3)

Every run used a `git worktree` of native `omnid/cables` (based on
`omnid/tutorials-are-pointers` of 2026-09-27), OpenFOAM v2412 sourced.

| # | command | observed | conclusion |
|---|---|---|---|
| CABLE1 | `plan --strict --entry cable1DRestitution` with a mapping-valued `externalStimulus.stimulusStartTimeList` patch rendered as pre-joined OpenFOAM text (the old direct-write shape) | refused: `does not fit catalogued value_kind 'scalar_list': must be a sequence` | `externalStimulus.stimulusStartTimeList`/`DurationList`/`IntensityList` are catalogued `scalar_list`, and `stimulusLocationMinList`/`MaxList` are `vector3_list` (`dict_entries_catalog.py`) -- a catalog-validated axis patch for these keys must carry a real Python sequence (a list of floats, or of 3-tuples), never pre-formatted list text. `spatial_pacing.py`'s two emitters were changed to return native sequences; the `.12g` string-precision fix they existed for is now the renderer's own job |
| CABLE2 | the postprocess step's command declared as `("python3", "setup/postProcessing_cableRestitution.py", ...)` | refused at `plan --strict`: `Workflow command 'python3' is not a declared core, environment, plugin, case-script, or utility command` | a `WorkflowStep` may only run an authorized command; `openfoam_case_runtime_conventions().case_script_commands` already authorizes `Allrun`/`Allclean`/`Allrun.pre`/`Allrun.post` -- the native `Allrun.post` (`python3 setup/postProcessing_cableRestitution.py "$@"`) is the correct, already-authorized way to invoke it, not a direct `python3` command |
| CABLE3 | a real `run --run-document` at `dx=0.001` (20 cells), `n_s1=2, n_s2=1, s2_interval_ms=500, end_time_buffer_s=0.1` (`endTime` resolves to 2.6 s), native `writeInterval 4.25`, `deltaT 1e-5` | the `solve` step failed: `missing expected artifacts: monodomain_vm_series` even though the real probe file (`postProcessing/cableProbes/0/Vm`) and `constant/electroProperties.withDefaultValues` were both present and matched | `predict_data_artifacts` (`cardiacfoam.artifacts_predictor._predict_monodomain`) unconditionally predicts a REQUIRED, `instance_indexed` `{instance}/Vm` field-write artifact for any `monodomainSolver` case, independent of a record's own declared `produces` -- this is `normalize_workflow_dag`'s generic solver-family prediction, not specific to this record. It needs at least one elapsed `writeInterval` (`runTime` write control) to be satisfied; `endTime=2.6 < writeInterval=4.25` never triggers a field write at all. Not a record defect: a genuinely short verification run must set `system/controlDict:writeInterval` (a direct key, not part of any axis) short enough to be crossed before `endTime` |
| CABLE4 | the same run repeated with `system/controlDict:writeInterval=1.0` added as a direct key | `status: ok`, all three steps (`mesh`, `solve`, `postprocess`) completed, ~57 s wall clock (dominated by `deltaT 1e-5` over 2.6 s = 260,000 steps). Every declared artifact matched, including the `postprocess` step's `postProcessing/*_event_summary.json`/`*_events.csv`/`*_restitution.csv`. Central CV measured 2.94 m/s against the README's own "~3.0 m/s with Stewart/myocyte" | the record end to end, real solver, real postprocessor, no sidecar. `.driverfoam_case_id` was absent throughout (deleted natively) and never needed: the rewritten `postProcessing_cableRestitution.py` derives `--case-id` from its own case directory's name when not given, and reads the S1/S2 split from `--n-s1`/`--n-s2` (the `s1s2SpatialProtocol` axis's own `AxisResult.command_arguments` contribution to the `postprocess` step -- the same mechanism `dimension`/`tetNumberCells` use for `-dict`/`-setnumber`), and the stimulus times themselves from the case's own `constant/electroProperties:monodomainSolverCoeffs.externalStimulus.stimulusStartTimeList` |
| CABLE5 | `case_record.json` after CABLE4's run (a single, non-swept `run --strict`/`run --run-document`, not a sweep) | `{"resolved_axis_values": {}, ...}` -- always empty for this path (`core.runtime.case_records.build_standalone_case_record` never threads `resolved_axis_values` through for a standalone run; only a real sweep's own manifest populates it, via `sweep_runner`) | "omniD's per-case case record" (design doc, owner decision (b)) cannot literally mean `case_record.json` for the single-run proof path every migrated record uses (C5/C6, `plan --strict` + `run --run-document`) -- it is always empty there. CABLE4's `--n-s1`/`--n-s2` command-argument contribution is this record's actual answer: it reads what the record itself resolved for this case, without inventing a core feature to thread axis values through a file no caller of this path populates. Flagged as a concern, not silently assumed |
| CABLE6 | `blockMesh` on `system/blockMeshDict` (a single `hex (` block, `(100 1 1)`, over a 20 mm x 0.1 mm x 0.1 mm cable, `scale 0.001`); the `dx` axis at `dx=0.0001` (0.1 mm) | `constant/polyMesh/{boundary,faces,neighbour,owner,points}` -- the same five files every other migrated record's hex route produces; the resolved cell counts are `(200 1 1)` (only the along-cable direction is refined; the cross-section stays 1 cell, decision (d)) | reuses `case_outputs.POLY_MESH_OUTPUTS`; the `dx` axis's own `cell_counts_from_dx` reads the cable's length from `system/blockMeshDict` itself (`block_mesh_resolution_axis`'s `extents`), never a Python constant |
| CABLE7 | `cardiacFoam` (`monodomainSolver`) | writes `constant/electroProperties.withDefaultValues` (`electroModel::end`, as every non-`singleCellSolver` step does) | matches P4's R4/every other non-single-cell record; declared on the `solve` step |
| CABLE8 | the native case's own `constant/electroProperties:monodomainSolverCoeffs.externalStimulus` (all six entries, read directly): `stimulusLocationMinList ((0 0 0) ...)` (x6), `stimulusLocationMaxList ((2e-3 2e-4 2e-4) ...)` (x6), `stimulusDurationList (4e-3 ...)` (x6), `stimulusIntensityList (50000 ...)` (x6), `stimulusStartTimeList (0 1 2 3 4 4.5)` | every one of the first four lists is uniform across all six entries (one stimulus geometry/duration/intensity for the whole schedule); the first two `stimulusStartTimeList` entries are `0`/`1`, one second apart | `s1s2SpatialProtocol` reads the per-stimulus geometry/duration/intensity from each list's own first entry, and the S1 interval as `t[1] - t[0]` of `stimulusStartTimeList`, from the STAGED case at resolve time -- never a Python-side restatement of what the native default already holds (one-source-of-truth fix, controller review). Refuses by name if a list is not uniform, or `stimulusStartTimeList` has fewer than 2 entries |
| CABLE9 | the parity check after that fix: `commit_record_case` for the coupling-interval, requested-DI90 and automaticity study values, before and after | byte-identical `constant/electroProperties` and `system/controlDict` in all three cases | reading the native defaults live reproduces the same previously-hardcoded literals exactly, as expected (the literals were themselves transcribed from this same file) |
| CABLE10 | `constant/electroProperties`'s key catalog (`dict_entries_catalog.py`), queried for `$ELECTRO_MODEL_COEFFS.externalStimulus` as one composite key | no such `DictEntry`; only the five leaves (`stimulusStartTimeList`/`stimulusLocationMinList`/`MaxList`/`stimulusDurationList`/`stimulusIntensityList`) are catalogued | `cable1DCVConvergence`'s own study states each leaf directly (owner decision, "its study states its own `externalStimulus` explicitly"); a study cannot set the whole sub-dictionary as one mapping value here (unlike bath's `groundElectrode`, a different, already-catalogued composite key) |
| CABLE11 | `cable1DCVConvergence`'s old factory `make_spec`'s own `workflow_dag`, and the native `run_convergence.sh` | `expected_artifacts: []`; `run_convergence.sh` calls `blockMesh`/`cardiacFoam`/`python3 setup/extract_cv.py` directly, never through `Allrun`/`Allrun.post` | no postprocess step for this record either (mirrors `restitutionCurves`'s excluded conditional `plotVoltage`): CV extraction stays a manual script outside the record's own workflow |

`cable1DCVConvergence` shares the same native case and `dx` axis
(:mod:`cable_axes`); its own real-run proof is C5/C6 through the
conformance suite (mesh + solve only, no postprocess step -- the old
factory's own `workflow_dag` had none either).

## R. restitutionCurves (`electrophysiologyProtocols/restitutionCurves_s1s2Protocol`)

| # | command | observed | conclusion |
|---|---|---|---|
| R1 | `strict_plan("restitutionCurves", {"blockMeshResolution": [40, 6, 14]})`, then `omnidriver run --run-document` (the path conformance C5/C6 take), in a sourced shell | rc 0, 12.9 s. Added to the staged case: `constant/polyMesh/{boundary,faces,neighbour,owner,points}`, `postProcessing/BuenoOrovio_epicardialCells_S1_2000_S2_250.txt`, and core's own `workflow_state.json`, `case_record.json`, `workflow_logs/*`, `.omnidriver-attempt.lock.guard`. Nothing else, and nothing removed | `blockMesh` produces `constant/polyMesh`; `cardiacFoam` produces one trace in `postProcessing/`. The solve log ends `Results written to: ".../postProcessing/BuenoOrovio_epicardialCells_S1_2000_S2_250.txt"` |
| R2 | `singleCellSolver`'s constructor (`src/electroModels/myocardiumModels/singleCellSolver/singleCellSolver.C`) and `stimulusIO::protocolSuffix` (`src/genericWriter/stimulusIO.C`) | the name is `<ionicModel type>_<tissue>_<protocolSuffix>[_<constant-override suffix>].txt`, where the suffix is `noStim`, `S1_<s1>` or `S1_<s1>_S2_<s2>` | the trace name depends on study values (step 4c's run wrote `TWorld_epicardialCells_S1_1000_S2_1500.txt`), so a record declares it as `postProcessing/*.txt` |
| R3 | in a copy of the native case (plus R1's mesh for `cardiacFoam`), remove one file, run `blockMesh -case <copy>` or `cardiacFoam -case <copy>` | `blockMesh`: fatal without `system/blockMeshDict` or `system/controlDict`; rc 0 without any other file. `cardiacFoam`: `cannot find file` without `system/controlDict`, `system/fvSchemes`, `system/fvSolution`, `constant/electroProperties` or `constant/physicsProperties`; rc 0 without `constant/sweepCurrents` or `system/blockMeshDict` | these are the two steps' authored `consumes`. `constant/sweepCurrents` is read by neither; `grep` finds it only in `applications/utilities/sweepCurrents` and `src/genericWriter/ionicModelIO.C` |
| R4 | `ls constant/` after R1 and after every rc-0 run of R3 | `electroProperties physicsProperties polyMesh sweepCurrents`: no `electroProperties.withDefaultValues` | `singleCellSolver::end()` overrides `electroModel::end()` (which renames and writes `.withDefaultValues`) and does not call it. **A single-cell record does not produce `.withDefaultValues`**; plan §2 item 1's "every cardiacFoam solve step produces it" does not hold here. `singleCellSolver` is the only myocardium solver under `src/electroModels/myocardiumModels/` that overrides `end()` (`grep '::end'`), so by source the rule holds for the others; the owner's checkout shows the file after in-place runs of eikonalECG, pseudo-ECG and Niederer (plan §4's table). Each of those records settles it by its own run |

## G. gmsh and the `.geo.template` tet route (P5)

| # | command | observed | conclusion |
|---|---|---|---|
| G1 | `which gmsh`; `gmsh --version` | `/opt/homebrew/bin/gmsh`; `4.15.2` | the binary the tet route calls |
| G2 | `gmsh -3 box.geo.template -o m.msh` (bidomain's committed template, `setup/studies/tetConvergence/box.geo.template`) | exit 0, but `Error : 'box.geo.template', line 21: Unknown variable '__LC__'`, then `Wrong mesh element size lc = 0`; a 1421-byte `.msh` | **gmsh parses a file with the unknown extension `.geo.template` as a `.geo` script** (the error is a parse of its line 21). Exit 0 despite the errors: exit status alone cannot tell a good mesh from a failed one |
| G3 | as G2 with `-setnumber lc 0.2` and `-setnumber lc 0.1` | the same `Unknown variable '__LC__'` error and the same 1421-byte `.msh` for every value | `-setnumber` does nothing to these templates |
| G4 | `grep -nE '__[A-Z_]+__\|DefineConstant\|^\s*lc\s*=' <every *.geo* in the export>` | all five templates (bidomain, eikonalECG, monodomainPseudoECG `box.geo.template`; bathBidomain `three_domain_box.geo.template`; NiedererEtAl2011verification `slab.geo.template`) write `lc = __LC__;`. None uses `DefineConstant` | the native templates are **text-substitution templates**. Today the substitution is omniD Python: `omnidriver-openfoam`'s `tet_mesh_provisioning` (`_LC_PLACEHOLDER`) and `niederer_2011.py`'s `_apply_case`, both slated for deletion by the migration |
| G5 | a copy of G2's template with line 21 replaced by `DefineConstant[ lc = {0.25, Name "lc"} ];`; `gmsh -3` with no flag, then `-setnumber lc 0.2`, then `0.1` | 0 errors each; `143 nodes 704 elements`, `237 nodes 1203 elements`, `1184 nodes 6462 elements` | **`-setnumber lc v` overrides `DefineConstant[ lc = … ]`**, and the `DefineConstant` value is the default when the flag is absent |
| G6 | the templates' own comments | bidomain: "`__LC__` is substituted by run_corrector_study.sh"; bath: "replaced by setup/run_mesh_gate.sh"; Niederer: "substituted by niederer_2011.py's `_apply_case`" | the named scripts are not in the native tree (`find` finds neither); the comments are stale |

**Consequence for the 5.4 records (owner decision, not settled here).** Both P5
facts hold for gmsh itself, but they apply to the native templates only if the
templates declare `lc` with `DefineConstant`. There are two options:
- change the five native templates to `DefineConstant[ lc = {<default>, Name "lc"} ]`,
  after which a record's mesh step is `gmsh -3 <template> -setnumber lc <value>`
  with no rendered file, and the substitution code is deleted;
- or keep `__LC__` and have each record render a `.geo` file through the case
  write channel, which collides with the OpenFOAM layer's
  `generated_file_suffixes` (`.geo` is dropped at staging and git-ignored natively).

The first is the minimum-code route, and the native case stays the pointer.

**Owner decision (2026-09-26, plan §5g Q2/Q3/Q7/Q8), executed.** The first
option: all five native templates were converted to
`DefineConstant[ lc = {<default>, Name "lc"} ]`, a native commit of 2026-09-26
(worktree `omnid-tutorials-are-pointers`, branch `omnid/tutorials-are-pointers`).
Defaults are each study's own coarsest tet level (§5c's mapping,
confirmed by reading each study's `sweep_tet_*.json`): coarsest
`number_cells` is `10` for bidomain, eikonalECG and monodomainPseudoECG's
`box.geo.template` and for bathBidomain's `three_domain_box.geo.template`
(`sweep_tet_electrodePair.json`'s `number_cells: [10, 20, 40]` is coarser
than `sweep_tet_generic.json`'s `[80]`), giving `lc = 1/10 = 0.1`; coarsest
`dx_values` for `NiedererEtAl2011verification/slab.geo.template` is `0.5`
mm `= 0.0005` m.

| # | command | observed | conclusion |
|---|---|---|---|
| G7 | `gmsh -3 <template> -o a.msh -format msh2` at each template's new default, in a `git stash create` export of the worktree (uncommitted templates at the time), gmsh 4.15.2 | 0 errors for all five: bidomain/eikonalECG/monodomainPseudoECG `1184 nodes 6462 elements`; bathBidomain `3304 nodes 18996 elements`; Niederer `3739 nodes 20810 elements` | every template's `DefineConstant` default parses and meshes cleanly with no flag given |
| G8 | as G7 with `-setnumber lc <finer>` (`0.05` for the four box/bath templates, `0.0002` m for Niederer) | 0 errors for all five: bidomain/eikonalECG/monodomainPseudoECG `7408 nodes 42954 elements`; bathBidomain `21243 nodes 127148 elements`; Niederer `45154 nodes 267666 elements` | `-setnumber lc <value>` overrides the default and refines the mesh as expected, matching G5's finding on this repo's actual five templates (not a copy) |
| G9 | `gmsh -3 <template> -o /tmp/x.msh -format msh2 2>&1 \| grep -ci error` for all five, post-conversion | `0` for every template | confirms 0 parse errors by exact count, not by eyeballing the tail of the log |

## B. manufacturedBidomain (`manufacturedSolutions/bidomain`, step 5.4b-B)

Every run below used a `git archive HEAD tutorials/manufacturedSolutions/bidomain`
copy (never the native worktree itself), OpenFOAM v2412 sourced.

| # | command | observed | conclusion |
|---|---|---|---|
| B1 | `blockMesh -dict system/blockMeshDict.3D` at the committed `(20 20 20)`, then again after editing to `(5 5 5)` | rc 0 both times; `constant/polyMesh/{boundary,faces,neighbour,owner,points}` only, no zones | identical to `restitutionCurves`'s own hex mesh outputs (single, zone-free `hex (` block) -- the `mesh` step's `produces` |
| B2 | `cardiacFoam` after B1's `(5 5 5)` mesh | rc 0, ~0.07 s. New: `constant/electroProperties.withDefaultValues`, `postProcessing/3D_5_cells.dat`, and time directories `0.1`/`0.2` (dropped as instances) | bidomainSolver does NOT override `electroModel::end()` (only `singleCellSolver` does, R4), so `.withDefaultValues` IS produced here -- the `solve` step declares it. The verifier's output name is `<dim>_<N>_cells.dat` with `N` the resolved per-direction count (5, not the committed 20), confirming a literal path cannot be declared |
| B3 | `gmsh -3 setup/studies/tetConvergence/box.geo.template -o box.msh -format msh2 -setnumber lc 0.2`, then `gmshToFoam box.msh`, then `checkMesh` | gmsh: rc 0, `237 nodes 1203 elements`. gmshToFoam: rc 0, warns "Found 398 undefined faces ... adding to default patch defaultFaces", writes `constant/polyMesh/{boundary,cellZones,faceZones,faces,neighbour,owner,pointZones,points,sets/internal}` (one cellZone/cellSet `internal`, from the template's single `Physical Volume("internal")`). checkMesh (no `-writeAllFields`): rc 0, "Mesh OK", writes nothing but its own log | the tet route's `gmsh`/`gmshToFoam`/`checkMesh` steps' `produces`, exactly as declared on the record. `-setnumber lc` trailing every other flag (`-o ... -format msh2 -setnumber lc 0.2`) works identically to leading it (re-run at `lc 0.3` gave a different mesh, `143 nodes 706 elements`) -- the record's own `argv()` always appends an axis's contribution after every kept default, so this order had to be checked |
| B4 | `cardiacFoam` on B3's tet mesh | rc 0, ~0.12 s. Same two new files as B2: `.withDefaultValues` and `postProcessing/3D_9_cells.dat` | confirms B2's conclusion holds for the tet route too |
| B5 | direct `omnidriver.openfoam.mutators.update_foam_entry`/`read_foam_entry` against a copy of this case's own `system/fvSolution` | reading the quoted-regex key `solvers."phiE|phiEFinal|phiI|phiIFinal".tolerance` (scope `["solvers", '"phiE|phiEFinal|phiI|phiIFinal"']`) returns `1e-15`; writing `1e-06` to it succeeds and reads back correctly. Writing `1` to `PIMPLE.nNonOrthogonalCorrectors` (absent from this file) with `add_if_missing=False` (the tutorial-record direct-key channel's only mode -- `case_write.ParameterAssignment.operation` defaults to `"set"`, and neither `AxisPatch` nor `patches_to_parameters` carries any per-patch override) raises `KeyError`; the same write with `add_if_missing=True` (what the OLD factory code passed explicitly for this exact key) succeeds | plan §2 item 3's quoted-key question is settled: `sort_study_name`'s dotted-path split and the OpenFOAM reader/writer both handle a quoted segment correctly, proven directly, not assumed. `PIMPLE.nNonOrthogonalCorrectors` is a real gap: a tutorial-record study cannot add a key its native document lacks. Confirmed again end to end through `strict_plan` against the real `corrector`/`correctorN80` studies (all cases, `nNonOrthogonalCorrectors` 0 or 1 alike) -- every one raises the same `KeyError` at plan time, not merely at commit time |
| B6 | `strict_plan("manufacturedBidomain", overrides=<one case from each rewritten study>)` for all 7 rewritten studies | `cartesianConvergence`, `temporalConvergence`, `linearToleranceControl`, `tetConvergence` and `tetTemporalControl` all plan `status="ok"` with no refusal. `corrector` and `correctorN80` both raise the B5 `KeyError` for every case (the `PIMPLE.nNonOrthogonalCorrectors` gap, not a rewrite mistake) | 5 of 7 rewritten studies preview/plan cleanly; the remaining 2 are blocked on a real, confirmed core-adjacent gap, not on anything this migration could rewrite around |
| B7 | `record_key_validator("system/fvSchemes", ("gradSchemes","default"), "Gauss linear")` before/after a `record_key_validation.py` fix | before: `_infer_unvalidated_value_kind` returned `"word"` for any `str`, including a whitespace-containing one, which `"word"`'s own shape check then refuses ("must contain no whitespace") -- so a direct study key naming `system/fvSchemes:gradSchemes.default = "Gauss linear"` was refused before ever reaching the OpenFOAM writer (which `test_foam_backend.py::test_update_entry_writes_bare_multiword_scheme_spec` already proves writes such a value correctly). After: a whitespace-containing `str` infers `"string"` (K6), fixing it | a real defect this tutorial's `grad_scheme`-carrying studies (`linearToleranceControl`, `tetConvergence`, `tetTemporalControl`) exposed; fixed in `omnidriver-cardiacfoam` (an adapter package, not core), following the same "Corrected" pattern this file already used once for `block_mesh_resolution_axis`'s tuple/list value |
| B8 | writing `bidomainSolverCoeffs.dimension = "1D"` (bare, unquoted) through the record channel | `case writer (ValueError): cannot write value '1D' to 'dimension': invalid string: '1D'` (`foamlib`'s own tokenizer: an unquoted `1D` parses as a malformed number, not a word). Pre-quoting the value (`'"1D"'`, literal quote characters -- the old factory code's own `f'"{dimension}"'` convention) writes and reads back correctly | the `dimension` axis's patch value must carry its own quotes; `value_kind="word"`'s shape check (`"1D"'`, no whitespace) is unaffected by the extra quote characters |

**Corrected 2026-09-26 (controller decision, same day as B5/B6): fix it
natively, not in core.** B5/B6 read `PIMPLE.nNonOrthogonalCorrectors`'s
absence as a core-adjacent gap in the write channel. The controller's own
read of the same facts: the native case should state the key its studies
change, and the write channel's `add_if_missing=False` is *correct* -- a
study changes keys that exist, and never invents one. Rows B9-B10 are that
fix, checked directly, not the channel.

| # | command | observed | conclusion |
|---|---|---|---|
| B9 | `regression/regressionTest.sh`, full `Allrun parallel` + real `cardiacFoam`, in two separate `git archive` copies of native `omnid/54b-bidomain`: one before and one after adding `nNonOrthogonalCorrectors 0;` to `system/fvSolution`'s `PIMPLE` block, with the OpenFOAM v2412 `solutionControl.C`/cardiacFoam `extracellularPotentialDomain.C` default-0 evidence cited in the file itself) | both runs: `23 checks, 0 failures`, `Regression test PASSED`; `diff` of the two full logs is empty (byte-identical) | stating the native default explicitly changes nothing: the fix is behaviour-neutral, proven, not assumed |
| B10 | `strict_plan("manufacturedBidomain", ...)` for all 4 `corrector` cases and all 4 `correctorN80` cases (the same cases B6 found refused), then a real `run --run-document` of `corrector`'s coarsest case (`tetNumberCells=10`, `nOuterCorrectors=1`, `nNonOrthogonalCorrectors=0`) | every one of the 8 cases now plans `status="ok"`. The real run: rc 0, `status="ok"`, every declared artifact `"matched"` (`record.gmsh.0`, the 9 `record.gmshToFoam.*` mesh entries, `record.solve.0`/`.1`, `verification_error_summary`, the `bidomain_*_series` traces) | B5/B6's gap is closed by the native fix alone; no core or `omnidriver-cardiacfoam` write-channel change was needed. All 7 rewritten studies now `strict_plan` cleanly (was 5 of 7) |

Native commits for B9/B10 (2026-09-26): the `fvSolution` fix, and
README corrections to `corrector`/`correctorN80`, reversing
their own B5/B6-era "open gap" notes.

**Corrected 2026-09-26 (review 54b I2/I4).** B6 and B10 overstated what
they proved. Each passed one hand-built case per study straight to
`strict_plan`, which bypasses the study's own expansion, so "all 7
rewritten studies now `strict_plan` cleanly" was not shown: three of them
(`tetConvergence`, `tetTemporalControl`, `linearToleranceControl`, 16
cases) derived `caseId`/`output_dir_name` from
`system/fvSchemes:gradSchemes.default`, whose value is now `"Gauss
linear"`, and `sweep-plan` refused them ("caseId 'Gauss linear_10' is not
path-safe"). Native commits of 2026-09-26 restored the path-safe
`gauss_linear`/`least_squares` names; B11 proves every study through its
own expansion. B10 also said "all 4 `corrector` cases": `corrector` has
**12** cases (`correctorN80` has 4), so B10 planned 4 of 16.

| # | command | observed | conclusion |
|---|---|---|---|
| B11 | `omnidriver --plugin cardiacfoam sweep-plan --spec tutorials/manufacturedSolutions/bidomain/setup/studies/<study>/<file>.json --output-dir <scratch>` from the native repository root, for each of the 7 studies; also `test_record_studies_native.py`, which does the same for every study of every record | 52 cases, every one `status: ok` (cartesianConvergence 12, corrector 12, correctorN80 4, linearToleranceControl 4, temporalConvergence 8, tetConvergence 8, tetTemporalControl 4). Against native from before those commits (2026-09-26) the same test fails naming exactly the three tet studies | the studies' own expansion is the proof; a hand-built case is not |
| B12 | the tet route through the record, no study values but the route: `plan --strict --entry manufacturedBidomain --config {"mesh": "tet"}`, then the advertised `run --run-document`, from native of 2026-09-26 | the gmsh command line carries no `-setnumber` (the record declares no `lc` default any more); gmsh `1184 nodes 6462 elements`, G7's count at the template's own `lc = 0.1`. rc 0, workflow `completed`; reconciliation 22 predicted, 22 matched, 0 missing; the 13 record-declared artifacts (`box.msh`, gmshToFoam's 10 `constant/polyMesh` entries, `.withDefaultValues`, `postProcessing/*_cells.dat`, here `3D_17_cells.dat`) all matched | "absent by default, added by an axis" holds: with no `tetNumberCells` the template's `DefineConstant` default applies. B3's nine-entry `gmshToFoam` output reproduced through the record |

Native commits, all of 2026-09-26: the five templates; Q11
(`ecgDomains.ECG.verificationModel.anisotropic yes` in
`monodomainPseudoECG/constant/electroProperties`); Q9 (drops
bidomain's unapplied `ode_abs_tolerance`/`ode_rel_tolerance` from all 7
studies plus the `temporalConvergence` README); Q10
(deletes the four byte-identical tet overlays and corrects their
case READMEs).

**Q11 regression outcome.** `regression/regressionTest.sh` (`Allrun
parallel`, 6-way `scotch` decomposition, real `cardiacFoam`) against a
`git stash create` export with `anisotropic yes`: **PASSED, 16/16 checks,
0 failures.** Every value in `regression/monodomainPseudoECG.reference`
(cell count, final time, the tissue `Vm`/`u1`/`u2` L1/L2/Linf error
metrics, and the raw `pseudoECG.dat` E1-E5 final samples) matched to
within its existing tolerance (differences of order `1e-10`-`1e-12`,
floating-point noise from a fresh run, not from the flag). The reference
does not compare `manufacturedPseudoECGSummary_ECG.dat`'s error/delta
columns, which are the ones the `anisotropic` flag actually changes (its
internal-accuracy-checking reference branch) -- so the committed
reference is unaffected and was not regenerated. Old vs new: unchanged
(same file, same values, before and after the flag flip, by design of
what the reference actually checks).

## N. niederer2011 (`NiedererEtAl2011verification`)

| # | command | observed | conclusion |
|---|---|---|---|
| N1 | manual, in a `git archive` scratch copy: `blockMesh` (hex block edited to `(40 6 14)`, dx 0.5 mm), then `cardiacFoam`, in a sourced shell, native `system/controlDict` unchanged (`endTime 0.015`, `deltaT 1e-05`) | rc 0 both, cardiacFoam ~50 s. After `cardiacFoam` alone: `constant/electroProperties.withDefaultValues` exists; `postProcessing/Niedererpoints/0/activationTime` exists with **3** data rows (`0.005`, `0.01`, `0.015`, all under the one instance `0`) plus a 9-probe/1-header preamble (13 lines total); `postProcessing/Niedererlines/0/activationTime` likewise, 3 rows under `0`, 101-probe preamble (105 lines total) | `monodomainSolver` calls `electroModel::end()`, so the solve step writes `.withDefaultValues` (unlike `restitutionCurves`'s `singleCellSolver`, R4) -- declared on `solve`. The `Niederer{points,lines}` function objects (`writeControl writeTime`) write every write time into ONE instance directory, `0` (never `0.005/`, `0.01/`, `0.015/`) -- OpenFOAM's own instance numbering restarts at the case's `startTime` for a function object's own output tree, not at wall/solve time |
| N2 | same scratch copy, then `postProcess -func Niedererpoints -latestTime`, then `-func Niedererlines -latestTime` | rc 0 both. No new directory created (still only `postProcessing/{Niedererpoints,Niedererlines}/0/`). Each file is **replaced**, not appended to: `Niedererpoints/0/activationTime` drops from 3 data rows to exactly **1** (`0.015`, the probes' own header lines unchanged, 11 lines total); `Niedererlines/0/activationTime` likewise, 1 row, 103 lines total | confirms plan §5c item 2's own archived-run evidence exactly: **the `samplePoints`/`sampleLines` steps write LAST**, each producing exactly one data row at the run's `endTime`, at the literal path `postProcessing/Niederer{points,lines}/0/activationTime` -- these are declared as the first (only) `produces` entry of each of those two steps, as plain paths (no format: no reader exists yet, topic B Task 7's own job) |
| N3 | `column 2` (probe 0) of N2's `Niedererpoints/0/activationTime` | `0.00119496` at `dx=0.5 mm`, native reference `0.00119338` at the case's own default resolution (dx 0.2 mm, `(100 15 35)`) | expected: coarser mesh, small but real difference -- not a byte-identical check, this run only settles which step/path/row-count, not the reference numbers themselves (those are retired equivalence_protocol.yaml's own, transcribed verbatim from `regression/NiedererEtAl2011.reference`, §5d) |
| N4 | manual gmsh tet route in a second scratch copy: `gmsh -3 setup/studies/tetConvergence/slab.geo.template -o slab.msh -format msh2 -setnumber lc 0.0005`, then `gmshToFoam slab.msh`, then `checkMesh` | all rc 0. gmsh: `3739 nodes 20810 elements` (matches P5's G7 at the template's own default). `gmshToFoam`: writes `constant/polyMesh/{boundary,cellZones,faces,faceZones,neighbour,owner,pointZones,points,sets/}` (a superset of the hex route's own polyMesh files) plus "Found 4120 undefined faces... adding to default patch defaultFaces". `checkMesh`: `Mesh OK` (max aspect ratio 8.46, max skewness 0.74, non-orthogonality OK) | confirms the tet route's own commands and declared `produces`/`consumes` (`gmsh` consumes the template, produces `slab.msh`; `gmshToFoam` consumes `slab.msh`, produces the same core `constant/polyMesh/*` set the hex `mesh` step declares; `checkMesh` writes nothing declared, only validates) |

**Column numbering** (settled here, for topic B Task 7's own reader and
`test_a_probe_never_reached_is_not_reached`): `regressionTest.sh`'s `awk`
`col` indexes the data line's whitespace-split fields, 1-based, with field 1
the time column -- so `variable "2"` is probe 0 (the first `probeLocations`
entry), `variable "10"` is probe 8 (the ninth and last). At `dx=0.5 mm`
(this section's own coarse proof mesh) N2 found every probe but probe 0
still at `-1` at `t=0.015` -- slower, coarser-mesh conduction than the
committed reference's own default resolution (`dx=0.2 mm`, `(100 15 35)`),
which is expected and not a discrepancy this run is trying to resolve (N3).
The committed retired equivalence_protocol.yaml rows (`variable`s `2`, `4`, `5`,
`6`, `9`, `10`, i.e. probes 0, 2, 3, 4, 7 and 8) are transcribed verbatim
from `regression/NiedererEtAl2011.reference` (§5d), not re-derived from
this coarse run -- probes 2, 3, 7 and 8 (`variable`s `4`, `5`, `9`, `10`)
are the reference's own `-1.0` entries, and this run's own
observation (every non-zero probe still `-1` at this coarser resolution)
is consistent with, though not a proof of, that same set never having
activated by `t=0.015` at the reference's finer resolution either.

| # | command | observed | conclusion |
|---|---|---|---|
| N5 | review 54b, from native of 2026-09-26: `plan --strict --entry niederer2011 --config {"mesh": "tet"}` then the advertised `run --run-document` (no `tetDx`, so the template's own `lc = 0.0005`; native `endTime 0.015`) | gmsh command line with no `-setnumber`; `3739 nodes 20810 elements` (N4's count), `checkMesh` 16442 cells (Q4's). rc 0, workflow `completed`, 245 s; reconciliation 20 predicted, 20 matched, 0 missing; 17 record-declared artifacts matched, including gmshToFoam's `cellZones`, `faceZones`, `pointZones` and `sets/internal`. Final probe row `0.015 0.00119397 -1 -1 -1 0.008078 -1 -1 -1 -1` | N4 observed these four extra entries but the record declared only the hex six; they are declared now. The tet route is proved through the record, not only by hand |
| N6 | N5's case: `grep dimensions 0.015/activationTime` | `dimensions      [0 0 1 0 0 0 0];` | plan §5c 5.4b-N item 5 asked for `activationTime`'s `dimensions` from a run's field file, and this section did not record it (review 54b M10). Q2 had recorded the same line from the hex route, and the reader cites it: the probe values are seconds |
| N7 | native, 2026-09-26 (owner, from section T): `ionicModel TNNPcompactBatched; batchedIntegrator rushLarsen;`, `solver`/`maxSteps` deleted; then `regression/regressionTest.sh` (`Allrun parallel`, 6 ranks) in a `git archive` copy | PASSED 6/6 against the old reference in 31 s; `log.cardiacFoam` `Ionic Model : TNNPcompactBatched`; `.withDefaultValues` `batchedIntegrator rushLarsen;`. Probe values old -> new: col 2 `0.00119338` -> `0.00119338`, col 6 `0.0112286` -> `0.0112285` (1e-7 s), cols 4, 5, 9, 10 `-1` -> `-1`. The reference was regenerated from this run and passes `--check-only` 6/6 | the switch moves one probe by 0.1 microseconds, well inside the 1e-4 s tolerance. `solver`/`maxSteps` are unread for a batched model: `ionicModel::odeSolver()` builds OpenFOAM's `ODESolver` only when a scalar model calls it, and `TNNPBatched.C` never does. retired equivalence_protocol.yaml's six Niederer rows are re-transcribed from the regenerated reference |

## E. manufacturedEikonalECG (`manufacturedSolutions/eikonalECG`, plan 5.4b-E)

Real runs against a `git archive` export of `omnid/54b-eikonalECG` of
2026-09-26 (before this task's own study-rewrite commit), resolution
shrunk to `10x10x10` (the coarsest any study defines) for a fast run,
`source /Volumes/OpenFOAM-v2412/etc/bashrc`.

| # | command | observed | conclusion |
|---|---|---|---|
| E1 | `blockMesh -dict system/blockMeshDict.3D` then `cardiacFoam`, serial (`Allrun`'s own default: no `parallel` argument) | rc 0 both, 13 s total. `ls constant/` after: `electroProperties electroProperties.withDefaultValues physicsProperties polyMesh`. `find postProcessing`: `eikonalECG.dat`, `manufacturedEikonalActivationTime.dat`, `manufacturedEikonalECGSummary_ECG.dat`, `manufacturedEikonalECG_ECG.dat` | unlike `restitutionCurves`'s `singleCellSolver` (R4), `eikonalMyocardiumDomain`'s solve DOES write `.withDefaultValues` -- it does not override `electroModel::end()` without calling it. The four `postProcessing` names are exactly the ones the brief predicted from the C++, confirmed by a real run rather than assumed |
| E2 | remove `0/activationTime` from a copy of E1's already-meshed case, run `cardiacFoam` | `FOAM FATAL ERROR: cannot find file .../0/activationTime`, rc 1 | `0/activationTime` is a real `consumes` entry for the `solve` step, the same way R3 established the pattern for `restitutionCurves` |
| E3 | `gmsh -3 setup/studies/tetConvergence/box.geo.template -o box.msh -format msh2` (template already has `DefineConstant[ lc = {0.1, Name "lc"} ]`, native, 2026-09-26), then `gmshToFoam box.msh`, then `checkMesh`, then `cardiacFoam` | gmsh: `1184 nodes 6462 elements`, matching G7 exactly. `checkMesh`: `Mesh OK`, no extra files written. `cardiacFoam`: rc 0, `ls constant/`/`find postProcessing` identical in NAME to E1 (`.withDefaultValues` plus the same four `postProcessing/*.dat`) | the tet route produces the same declared artifact set as hex; `checkMesh` itself writes nothing beyond its own log, so its workflow step declares no `produces` |
| E4 | review 54b, from native of 2026-09-26: `plan --strict --entry manufacturedEikonalECG --config {"mesh": "<route>"}` then the advertised `run --run-document`, for each of `tet`, `tet-errorLocalisation`, `tet-gradientReconstruction` (the coarsest level: no `tetNumberCells`, so the template's `lc = 0.1`) | each: rc 0, workflow `completed`, ~80 s; reconciliation 20 predicted, 20 matched, 0 missing; 16 record-declared artifacts matched (`box.msh`, gmshToFoam's 10 `constant/polyMesh` entries including `cellZones`, `faceZones`, `pointZones` and `sets/internal`, and the 5 solve outputs); gmsh `1184 nodes 6462 elements` | E3's "the tet route produces the same declared artifact set as hex" was true of the solve step only: `gmshToFoam` writes the three zone files and `sets/internal` beside the hex six (as bidomain's B3 found), and `gmsh` writes `box.msh`, which `gmshToFoam` reads. Both are declared now |
| E5 | E4's three case trees, the files newer than the plan (`find -newer plan.json`, run records and logs excluded) | `tet` and `tet-gradientReconstruction` write the same 20 files; `tet-errorLocalisation` adds exactly `1/C`, `1/Cx`, `1/Cy`, `1/Cz` | `writeCellCentres` writes only into the latest time directory, which cannot be declared and is dropped at staging (the record's comment holds); `gradientReconstructionOrder` writes no file beyond its log, so it declares no `produces`. Both extra routes are now observed in a real run, not assumed |
| E6 | `plan --strict --entry manufacturedEikonalECG --config {"mesh": "tet", "dimension": "2D", "tetNumberCells": 10}`, before and after review 54b I3 | before: rc 0, `status: ok`, the `dimension` value silently unused. After: rc 1, `"tutorial record 'manufacturedEikonalECG''s workflow variant 'tet' admits 'dimension' only as one of ['3D'], or unset; 'base' sets it to '2D'"` | the old `make_spec` refusal (`mesh_family='tet' requires dimensions=['3D']`) is restored for every tet route |

Native commit for this task, 2026-09-26 (rewrites the six studies to
`document:key` vocabulary; no template/case-content change was needed here,
since the commits of the same day had already landed the gmsh `DefineConstant`
conversion and the tet `fvSolution` overlay deletion this task's brief
assumed).

**A record-key-validator defect this task's own studies exposed, fixed in
omniD (not native):** `record_key_validation._infer_unvalidated_value_kind`
used to tag every plain `str` `"word"`, including one containing
whitespace -- but `"word"`'s own shape check refuses whitespace, so a
whitespace-containing string reaching a real `ParameterAssignment` (e.g.
`system/fvSchemes:gradSchemes.default` = `"Gauss linear"`, `errorLocalisation`/
`gradientVerification`/`tetConvergence`'s own `grad_scheme` values) failed at
commit time with "declares value_kind 'word' but its value does not fit".
Never exercised before this task: every prior `system/`-owned string value
committed through the write channel happened to be a single token
(`"leastSquares"`, `"corrected"`, ...). Now returns `"string"` (K6) for a
value that does not fit `"word"`'s own contract, `"word"` unchanged
otherwise -- confirmed by staging all 60 cases the six rewritten studies
expand to with no refusal, and by inspecting a representative case per
study (`constant/electroProperties`'s `conductivity`/
`eikonalAdvectionDiffusionApproach`, `system/fvSchemes`'s `gradSchemes.default`,
`system/fvSolution`'s `PIMPLE.residualControl.activationTime.tolerance`) against
the old module's own literals.

## Q. The activation-time probes as quantities (topic B Task 7)

Every run below used a `git archive` of native after `omnid/54b-niederer2011` merged (2026-09-26)
(`tutorials/NiedererEtAl2011verification`) under the session scratchpad,
OpenFOAM v2412 sourced, except Q8, which is omniD's own `sweep-run`. The
hex mesh is `(40 6 14)` (dx 0.5 mm) unless stated.

| # | command | observed | conclusion |
|---|---|---|---|
| Q1 | `blockMesh`, `cardiacFoam` (native `endTime 0.015`), `postProcess -func Niedererpoints -latestTime`; `cat postProcessing/Niedererpoints/0/activationTime` | 9 lines `# Probe <k> (<x> <y> <z>)` repeating `system/Niedererpoints`' `probeLocations` exactly as configured (`# Probe 2 (0.019999 0 0.007)`), one `# Time 0 1 ... 8` line, one data row `0.015 0.00119496 -1 -1 -1 -1 -1 -1 -1 -1` | the header echoes the agent's input, not a sampled location. Never-activated is spelled `-1`. After `-latestTime` the one row is the final time (N2), so the last row is the value |
| Q2 | `sed -n 17,22p 0.015/activationTime`; `myocardiumDomain.C` (native `src/electroModels/electroDomains/myocardiumDomain/`) | `dimensions [0 0 1 0 0 0 0];`. The field is built as `dimensionedScalar("unactivated", dimTime, -1.0)`; `updateActivationTime` sets `oldTime + w*deltaT` wherever `Vm` crosses `activationThreshold` upward (`lookupOrDefault("activationThreshold", 0.0)`), with no guard on an already-set value | unit **seconds**, sentinel **-1**, both from the solver itself. Two facts for later readers: the threshold is an `electroProperties` key this reader does not report (the brief's deferred M9), and a second upward crossing would overwrite the first, so the value is the *last* crossing, which equals Niederer's "first" only while each cell activates once (true for this single-stimulus case) |
| Q3 | `src/sampling/probes/probes.C` (v2412): `prepare`, `findElements`, `read`; `probesTemplates.C`: `sample` | the header prints `operator[](probei)`, the configured point. `findElements` calls `mesh.findCell(location)`; `samplePointScheme_` defaults to `"cell"`, so `sample` returns the containing cell's value. The cell index is printed only under `debug` (`Pout << "probes : found point ... in cell ..."`), never to the file | option (a) (the solver reports the cell) exists only as a debug log line. Then, in Q1's case: `postProcess -func Niedererpoints -latestTime -debug-switch probes=1` printed cells `3120 0 3159 39 3320 200 3359 239 1539`; `postProcess -func writeCellCentres -latestTime` wrote `0.015/{C,Cx,Cy,Cz}`; `postProcess -func 'Niedererpoints(Cx,Cy,Cz)' -latestTime` wrote `postProcessing/Niedererpoints(Cx,Cy,Cz)/0/{Cx,Cy,Cz}`, same header, one row. For all nine probes `(Cx, Cy, Cz)` equals `0.015/C` at the debug cell exactly, e.g. probe 0 `(0.00025 0.00025 0.00675)`, probe 8 `(0.00975 0.00125 0.00325)`. Probe 8 `(0.01 0.0015 0.0035)` lies on a vertex shared by 8 cells, and OpenFOAM chose cell 1539: a nearest-centre rule (option c) cannot settle that tie, only OpenFOAM's own search can. **Method chosen: probe the cell-centre components with the same function** (option b) |
| Q4 | tet route in a second copy: `gmsh -3 setup/studies/tetConvergence/slab.geo.template -o slab.msh -format msh2 -setnumber lc 0.0005`, `gmshToFoam slab.msh`, `cardiacFoam` (`endTime 0.005`), then Q3's three `postProcess` calls | 16442 cells. Debug cells `15569 15574 15735 15716 15571 15572 15729 15732 11835`; the probed `(Cx, Cy, Cz)` equals `0.005/C` at each, to all six written digits (probe 0 `(0.000182376 0.000182376 0.00681699)`, probe 8 `(0.010088 0.00149746 0.00351858)`) | the method holds on tets too, exact to the case's `writePrecision 6` (both files are written at it). On the hex route the centres are exact in 6 digits; on tets they are rounded there (about 1e-9 m) |
| Q5 | Q1's case: `postProcess -func 'Niedererpoints(C)' -latestTime` | `postProcessing/Niedererpoints(C)/0/C`, each column `(x y z)` | a vector probe file writes parenthesised values; the scalar parser refuses it by name |
| Q6 | Q1's case: `postProcess -func 'Niedererpoints(Cx,probeLocations=((1 1 1) (0 0 0)))' -latestTime` | log: `Did not find location (1 1 1) in any cell. Skipping location.` File `postProcessing/Niedererpoints(Cx,probeLocations=((111)(000)))/0/Cx`: `# Probe 0 (1 1 1)  # Not Found`, value `-1e+300` (-VGREAT); probe 1 `0.00025` | an unfound probe is a number in the file, not a statement; the header flag is what says so, and the reader refuses such a probe by name. The output directory is the whole `-func` argument with whitespace removed (`word::validate`) |
| Q7 | dx 1 mm (`(20 3 7)`) and dx 0.5 mm copies, `endTime 0.2`, `cardiacFoam`, `postProcess -func Niedererpoints -latestTime` | solve 73 s (dx 1 mm) and 396 s (dx 0.5 mm), run concurrently. Final rows, probes 0-8, in s: dx 1 mm `0.00119552 -1 0.0855099 -1 -1 -1 -1 -1 -1`; dx 0.5 mm `0.00119496 0.132315 0.0465183 0.142155 0.0359346 0.133633 0.0559661 0.143067 0.0707206` | picks the self-comparison's `endTime` 0.1 before any comparison was run: by then P1 and P3 (probes 0, 2) are reached at both resolutions, P5, P7, P9 at dx 0.5 mm only, the rest at neither. At dx 1 mm only the probes on the stimulus face along the fibre activate by 0.2 s (the 3-cell-thick direction does not conduct at this resolution) |
| Q8 | `omnidriver sweep-run` of the record at dx 0.5 mm, `endTime 0.015` (`test_activation_probes_native.py`, OMNIDRIVER_NATIVE_TUTORIALS at that tree) | the record's `samplePoints`, `writeCellCentres` and `samplePointCentres` steps write the declared files; each is byte-identical to Q1/Q3's manual output, and the debug-cell check of Q3 passes on the staged case | the record reproduces the manual evidence; the committed unit-test fixtures are that output, gated by this test |
| Q9 (2026-09-27, owner decision: sample the exact point) | `/Volumes/OpenFOAM-v2412/src/sampling/probes/probes.C`/`probes.H` (v2412): the `interpolationScheme` entry, default `"cell"` (`probes.C`: `samplePointScheme_("cell")`; `probes.H`'s own example sets `cellPoint`). `read()` warns only when `!fixedLocations_ && scheme != "cell"`; `system/Niedererpoints` sets no `fixedLocations` (constructor default `true`), so `cellPoint` sets silently. `interpolationCellPoint::interpolate`: `t = psi_[cell]*w[0] + psip_[faceVertices[0..2]]*w[1..3]`, a barycentric blend over one tet of `polyMeshTetDecomposition` (cell centre, a face centre, two face-loop points); `psip_` is `volPointInterpolation::interpolate` of the cell field -- point (vertex) values, not a second cell-centre probe. A probe exactly on a mesh vertex (P1-P8, the slab's corners) gets weight 1 on that vertex's point value and 0 on the cell centre; P9 (the slab's centre) is a genuine interior blend of all four | `cellPoint` is a real, sourced choice, and reading it costs nothing at runtime already paid for (`findElements`'s cell search is unchanged; only what is returned differs). A ``git archive`` smoke run of a scratch copy with this line added (before native set it, 2026-09-27) reproduced Q1's activation value (`0.00119496` s) with `sampled_at` equal to each probe's own configured location, offset 0 |

## X. Cross-solver: openCARP against cardiacFOAM on the Niederer slab (topic B Task 8)

The benchmarker's step 3, run by
`packages/omnidriver-cardiacfoam/tests/test_niederer_cross_solver_native.py`
(markers `native` and `native_opencarp`), on 2026-09-26: one `sweep-run` per
solver, one pre-registered `omnidriver compare` request, the report attached
to both sweeps' experiments. **These numbers are evidence, not a reference.**
Neither solver is the truth here, and `benchmarks/niederer2011.json` is not
changed by them.

**Setup, pre-registered in omniD before either run was read.**
- Both solvers: dx 0.5 mm, time step 0.01 ms, 200 ms.
  - openCARP: `niedererNVersion`, `dx 500` µm, `nversion.par:dt 10` µs,
    `nversion.par:tend 200` ms, native `03E_study_resolution`.
  - cardiacFOAM: `niederer2011` (hex, cells (40 6 14)), `dx 0.0005` m,
    `system/controlDict:deltaT 1e-05` s (native), `endTime 0.2` s. This is
    the native `cartesianConvergence` study's own `endTime` for dx 0.5 mm.
    Native tree of 2026-09-26, after `omnid/54b-eikonalECG` merged.
- Orientation, from native files only:
  - cardiacFOAM's `constant/electroProperties` stimulus box runs from
    (0, 0, 5.5) mm to (1.5, 1.5, 7) mm, so the stimulus corner is
    (0, 0, 7) mm. With `system/blockMeshDict`'s 20 x 3 x 7 mm slab and
    fibres along x (the conductivity tensor), the reference frame is
    x = a, y = c, z = 7 mm - b. So probe k of `system/Niedererpoints` is
    P(k+1).
  - openCARP's `nversion.par` stimulus box starts at the origin, and its
    slab is the reference frame in µm (`opencarp.md` F3).
- Request:
  - tolerance: absolute, 5 ms;
  - `both_not_reached`: `fail`;
  - `max_sampling_offset`: 1 µm for openCARP (given as 0.001 mm) and
    0.0004331 m for cardiacFOAM (half a cell diagonal).
  - Digest in this run: `sha256:2ecfc1ec03116ab008aaa59e426418d6f4957560e7f43aea2f29c09c8446da42`.
    The request carries absolute run paths, so each run's digest differs.
- The two native cases describe the same tissue in their own terms:
  - both use TNNP epicardial cells;
  - conductivity: cardiacFOAM's monodomain (0.1334, 0.0176, 0.0176) S/m is
    the harmonic mean of openCARP's intra/extracellular `g_il 0.17`,
    `g_el 0.62`, `g_it 0.019`, `g_et 0.24`;
  - surface-to-volume ratio: `chi 140000` 1/m against `cellSurfVolRatio 0.14`
    1/µm;
  - both detect activation at a 0 mV upward crossing:
    `lats[0].threshold 0` for openCARP, `activationThreshold` default 0.0
    (Q2) for cardiacFOAM.
  - Stimulus strength and the time integrators are each solver's own.

**Runtimes (`workflow_state.json`).**

| run | time |
|---|---|
| openCARP `solve` | 9.6 s |
| cardiacFOAM `solve` | 399.8 s |
| the whole test (both sweeps, compare, the debug-cell check) | 416 s |

**Result.** The report's `status` is **`failed`**:
- 3 pairs are `within_tolerance` (P1, P3, P7);
- 6 are `outside_tolerance`;
- none are `not_reached` or `sampled_off_point`.

Both experiments associate the report as `run_verified`.

**What each side reports.**
- openCARP: every side has `declared_unit`/`unit` `ms`, rule `node`,
  `sampled_at_unit` `um` and offset 0, because every point is a slab node.
- cardiacFOAM: every side has `declared_unit` `s`, `unit` `ms`, rule
  `cell-containing` and `sampled_at_unit` `m`. Its `sampled_at` equals the
  solver's own containing-cell centre (the `-debug-switch probes=1` cell's
  `C`, as in Q3).

| pair | openCARP (ms) | openCARP sampled_at (µm) | offset (µm) | cardiacFOAM probe | cardiacFOAM (ms) | cardiacFOAM sampled_at (m) | expected (m) | offset (m) | difference (ms) | status |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | 1.253986 | (0, 0, 0) | 0 | 0 | 1.19496 | (0.00025, 0.00025, 0.00675) | (0, 0, 0.007) | 0.000433013 | 0.059 | within_tolerance |
| P2 | 113.347596 | (0, 7000, 0) | 0 | 1 | 132.315 | (0.00025, 0.00025, 0.00025) | (0, 0, 0) | 0.000433013 | 18.967 | outside_tolerance |
| P3 | 49.530603 | (20000, 0, 0) | 0 | 2 | 46.5183 | (0.01975, 0.00025, 0.00675) | (0.019999, 0, 0.007) | 0.000432436 | 3.012 | within_tolerance |
| P4 | 125.926870 | (20000, 7000, 0) | 0 | 3 | 142.155 | (0.01975, 0.00025, 0.00025) | (0.019999, 0, 0) | 0.000432436 | 16.228 | outside_tolerance |
| P5 | 26.765282 | (0, 0, 3000) | 0 | 4 | 35.9346 | (0.00025, 0.00275, 0.00675) | (0, 0.003, 0.007) | 0.000433013 | 9.169 | outside_tolerance |
| P6 | 114.232568 | (0, 7000, 3000) | 0 | 5 | 133.633 | (0.00025, 0.00275, 0.00025) | (0, 0.003, 0) | 0.000433013 | 19.400 | outside_tolerance |
| P7 | 55.807756 | (20000, 0, 3000) | 0 | 6 | 55.9661 | (0.01975, 0.00275, 0.00675) | (0.019999, 0.003, 0.007) | 0.000432436 | 0.158 | within_tolerance |
| P8 | 126.268283 | (20000, 7000, 3000) | 0 | 7 | 143.067 | (0.01975, 0.00275, 0.00025) | (0.019999, 0.003, 0) | 0.000432436 | 16.799 | outside_tolerance |
| P9 | 55.556030 | (10000, 3500, 1500) | 0 | 8 | 70.7206 | (0.00975, 0.00125, 0.00325) | (0.01, 0.0015, 0.0035) | 0.000433013 | 15.165 | outside_tolerance |

**What the numbers show, and what they do not.**
- **Where they agree.** The points reached from P1 along the fibres, or
  along the 3 mm edge and then the fibres, agree within 5 ms: P1, P3, P7.
- **Where they differ.** Every point that needs conduction across the 7 mm
  edge (P2, P4, P6, P8, P9) is 15 to 19 ms later in cardiacFOAM. P5, across
  the 3 mm edge, is 9 ms later.
- **The sampling offset does not explain the gap.** cardiacFOAM's cell
  centres sit 0.25 mm inside the slab on each axis, which moves the far
  corners *towards* the stimulus. That offset would make cardiacFOAM
  earlier there, not later.
- **What this does not settle.** This run cannot say which discretisation is
  closer to converged. The paper's P8 range at dx 0.1 mm (37.8–48.7 ms) is
  far below both values, as expected at dx 0.5 mm (`opencarp.md` G8: P8
  halves between dx 500 and dx 250 µm).
- **Reproducibility.** cardiacFOAM's nine values equal Q7's manual dx 0.5 mm
  run to every written digit.
- **The time step moves openCARP only a little.** openCARP's P8 at dt 10 µs
  (126.27 ms) is within 0.2 ms of G4's dt 50 µs value (126.45 ms).

## T. TNNP integration cost (owner question, 2026-09-26: why is cardiacFOAM slower than openCARP?)

Two `git archive` copies of the native `NiedererEtAl2011verification` (branch `omnid/tutorials-are-pointers`), each meshed with its own `blockMeshDict` `(100 15 35)` (Δx 0.2 mm, 52,500 cells). `endTime 0.01`, `deltaT 1e-05` (1,000 steps), serial, on the owner's workstation while other agents were running (load average ~7 on 14 cores).

| # | configuration | observed | conclusion |
|---|---|---|---|
| T1 | native: `ionicModel TNNP; solver RKF45; maxSteps 1000000000;`, `solutionAlgorithm implicit` | `ExecutionTime = 526.65 s` (bash-timed wall 530 s) | the native integrator is an adaptive RKF45 in every cell at every step |
| T2 | the same, with `ionicModel TNNPcompactBatched; batchedIntegrator rushLarsen;` | `ExecutionTime = 93.21 s` (wall 94 s); the log says `Ionic Model : TNNPcompactBatched` | **5.6x faster** |
| T3 | `Vm` at t = 0.01 s, T1 against T2, all 52,500 cells | the ranges match (−85.23 to 21.84 mV); max abs difference 5.9e-5 V (0.059 mV), mean 6.4e-7 V; 4,021 cells above 0 mV in both | the wavefront is identical at 10 ms. Most of cardiacFOAM's speed gap to openCARP (Task 8: 400 s against 9.6 s, both serial) is the cell-model integrator, not the finite-volume discretisation. openCARP's `tenTusscherPanfilov` uses Rush–Larsen with lookup tables |
| T4 | `/usr/bin/time cardiacFoam` | `dyld: Library not loaded: @rpath/libOpenFOAM.dylib` (rc 134) | a pitfall: `/usr/bin/time` is a system binary, and macOS strips `DYLD_*` for it. Time with the shell or with OpenFOAM's own `ExecutionTime` |
| T5 | `otool -L openCARP`; `openCARP +Help pstrat` / `parab_solve` / `ode_fac` | links PETSc, MPI, ParMETIS and METIS; no OpenMP or TBB runtime; `pstrat` 2 = KD-tree (default), 1 = ParMETIS, 0 = linear; `parab_solve` 1 = Crank–Nicolson (default); `ode_fac` = ODE solves per dt | openCARP parallelism is MPI only, with partitioning internal (no decomposition file); one rank is one core. For a fair performance comparison, use equal MPI ranks and one thread per rank |

## P. niederer2011 in parallel (PAR, owner Q6)

The record unchanged, driven through omniD's new parallel form (`openfoam
.parallel_execution.parallel_steps_for_record`), against the clean native tree
(`omnid-tutorials-are-pointers` worktree, native of 2026-09-26), OpenFOAM v2412
sourced, `mpirun` = Homebrew Open MPI 5.0.9, which OpenFOAM is built against
(`WM_MPLIB=SYSTEMOPENMPI`, `MPI_ARCH_PATH=/opt/homebrew/Cellar/open-mpi/5.0.9`).
Runs staged in the session scratchpad and pytest's `tmp_path`.

| # | command | observed | conclusion |
|---|---|---|---|
| P1 | `describe --plugin cardiacfoam --entry niederer2011 --parallel` with `--config` setting `system/decomposeParDict:numberOfSubdomains: 2` (native: 6) | `record_preview.workflow_commands`: `mesh` `blockMesh`; `solve.decompose` `decomposePar -force`; `solve` `mpirun -np 2 cardiacFoam -parallel`; `solve.reconstruct` `reconstructPar`; then `samplePoints`, `writeCellCentres`, `samplePointCentres`, `sampleLines` unchanged. The patch is reported `validated: false` (OpenFOAM keys are written as asked, uncatalogued) | the preview reads N from the study's uncommitted value, not the native 6 |
| P2 | `sweep-run` of the record, dx 0.5 mm, `endTime 0.015`, `parallel: true`, `numberOfSubdomains: 2` | completed, every declared artifact matched, 46 s wall. `solve` log: `Exec : cardiacFoam -parallel`, `nProcs : 2`; the decompose log: `Processor 0`, `Processor 1`, 84 processor faces. The case holds `processor0/`, `processor1/` (each with `0.005 0.01 0.015 constant`), the reconstructed `0.005 0.01 0.015` at the root, and `constant/electroProperties.withDefaultValues` **at the root** (not in `processor*/constant`); `samplePoints`' row `0.015 0.00119496 -1 ...`, N3's serial value | a real two-rank run. `.withDefaultValues` stays where the serial record declares it, so the solve step's `produces` needs no parallel variant; the `postProcess -latestTime` steps read the reconstructed case |
| P3 | `test_parallel_native.py`: two sweeps started together, dx 0.5 mm, `endTime 0.15` (so all nine probes activate, Q7), one serial, one `parallel: true` with `numberOfSubdomains: 2` | both completed, 348 s for the pair. Serial solve `ExecutionTime = 340.48 s`, parallel `181.95 s`. Final `Niedererpoints` rows **identical as written** (`writePrecision 6`): `0.00119496 0.132315 0.0465183 0.142155 0.0359346 0.133633 0.0559661 0.143067 0.0707206`; `Niedererlines/0/activationTime` byte-identical (`cmp`); the reconstructed `0.15/Vm` and `0.15/activationTime` equal the serial ones in all 3360 cells | serial and parallel agree to the precision the case writes. The test's tolerance, 1e-9 s, was fixed before the first comparison and is below that precision, so it requires the written values to be equal. A 1.9x speed-up on two ranks at this size |


## Y. The Niederer campaign's 0.5 mm proof (2026-09-27)

`benchmarks/niederer2011/campaign/`, run with `campaign.sh proof` exactly
as its README says: serial `level` runs of both solvers at dx 0.5 mm, then
`perf` runs at dx 0.5 mm and dt 0.05 ms on 1 and 2 ranks, then the seven
0.5 mm requests pre-registered in omniD. Native tree
`omnid-tutorials-are-pointers` of 2026-09-26, clean before and after.
OpenFOAM v2412; openCARP v18.1 with its bundled MPICH first on PATH and
`HYDRA_IFACE=lo0`. Whole proof 473 s wall, while another agent's native
suite was running. **These numbers are evidence, not a reference.**

**Configuration.**
- cardiacFOAM: the native case and its native `cartesianConvergence`
  rows at dx 0.0005 m, unchanged: `TNNPcompactBatched` with `rushLarsen`,
  `implicit`, `endTime 0.2`.
- openCARP: `niedererNVersion` with `nversion.par:mass_lumping 0`, the full
  mass matrix of openCARP's own `run.py` (`opencarp.md` G10), dx 500 µm,
  tend 200 ms.

| # | request | status | largest difference |
|---|---|---|---|
| Y1 | `cross_dx0.5_dt0.05` | `failed`: P1 within 5 ms, eight pairs outside | P6 86.70 ms |
| Y2 | `cross_dx0.5_dt0.01` | `failed`: the same pattern | P6 85.94 ms |
| Y3 | `cross_dx0.5_dt0.005` | `failed`: the same pattern | P6 85.83 ms |
| Y4 | `temporal_cardiacfoam_dx0.5_dt0.05_vs_dt0.01` | `passed` (1 ms) | P8 0.869 ms |
| Y5 | `temporal_cardiacfoam_dx0.5_dt0.01_vs_dt0.005` | `passed` | P8 0.129 ms |
| Y6 | `temporal_opencarp_dx0.5_dt0.05_vs_dt0.01` | `passed` | P4 0.693 ms |
| Y7 | `temporal_opencarp_dx0.5_dt0.01_vs_dt0.005` | `passed` | P4 0.094 ms |

Every report is associated `run_verified` with both of its cases.

**Activation times at dt 0.005 ms (ms; Y3):**

| point | openCARP | cardiacFOAM | difference |
|---|---|---|---|
| P1 | 1.241 | 1.192 | 0.049 |
| P2 | 47.354 | 132.193 | 84.839 |
| P3 | 32.884 | 46.543 | 13.659 |
| P4 | 57.960 | 142.004 | 84.044 |
| P5 | 11.506 | 35.900 | 24.394 |
| P6 | 47.678 | 133.508 | 85.830 |
| P7 | 33.801 | 55.912 | 22.111 |
| P8 | 58.051 | 142.914 | 84.863 |
| P9 | 24.848 | 70.637 | 45.789 |

**What they show.**
- **The time step barely matters at dx 0.5 mm, for both solvers**, as the
  owner expected. The largest move between successive steps is under
  0.9 ms, and under 0.13 ms from 0.01 to 0.005 ms. cardiacFOAM's
  0.05-to-0.01 ms move, 0.87 ms at P8, is the closest to the 1 ms bar.
- **The solvers disagree by far more than Task 8 showed.** Task 8 saw
  15-19 ms at the far points (section X), but its openCARP was lumped
  (`opencarp.md` G10). With the full mass matrix, openCARP's P8 at dx
  0.5 mm is 58 ms, against cardiacFOAM's 143 ms.
- **cardiacFOAM's values are unchanged from Task 8** at dt 0.01 ms
  (P8 143.043 against X's 143.067, with the batched integrator in place of
  RKF45). The difference comes from openCARP's mass matrix, not from
  cardiacFOAM.
- **Neither is converged at dx 0.5 mm.** The paper's P8 is 37.8-48.7 ms at
  dx 0.1 mm. The finer levels are the cluster's job.

**Serial against parallel (dx 0.5 mm, dt 0.05 ms, 4,000 steps; wall
seconds from `workflow_state.json`):**

| solver | ranks | solve | decompose + reconstruct | values against serial |
|---|---|---|---|---|
| cardiacFOAM | 1 | 22.4 | — | — |
| cardiacFOAM | 2 | 13.3 | 2.8 | final `Niedererpoints` row identical as written |
| openCARP | 1 | 3.5 | — | — |
| openCARP | 2 | 3.1 | — | LAT file differs by at most 1e-6 ms (the last printed digit, as PAR's I7) |

cardiacFOAM's solve is 1.7x faster on 2 ranks (1.4x counting the
decomposition). openCARP's is too small to scale here. The parallel run
documents carry `resolvedEntry.parallel` (`{"requested": true}` for
cardiacFOAM, `{"requested": 2}` for openCARP, `allocation` null outside a
scheduler), and the solve steps read `mpirun -np 2 ...`. The cardiacFOAM
log reads `nProcs : 2`.

## BB. manufacturedBathBidomain (`manufacturedSolutions/bathBidomain`, plan 5.4a)

Every run used a `git archive HEAD tutorials/manufacturedSolutions/bathBidomain`
copy of native `omnid/bath` (based on the branch of 2026-09-26), OpenFOAM v2412 sourced, gmsh
`/opt/homebrew/bin/gmsh`. Each step's outputs were listed by hashing every
file before and after the step.

| # | command | observed | conclusion |
|---|---|---|---|
| BB1 | the native hex route, serially, on the case as committed: `blockMesh -dict system/blockMeshDict.1D`, `topoSet`, `setTorsoOrganConductivityField`, `cardiacFoam` | all rc 0. blockMesh: `constant/polyMesh/{boundary,faces,neighbour,owner,points}`. topoSet: `constant/polyMesh/cellZones` and `sets/{bath,bathCells,myocardium,myocardiumCells}`. setTorsoOrganConductivityField: creates `0/` (the case has none) holding only `0/bodyAndOrgansConductivity` ("Assigned cells: 240 / 240"). cardiacFoam (1.2 s, 357 steps): `constant/electroProperties.withDefaultValues`, `postProcessing/1D_80_cells.dat`, and the time directories. It accepts the case's `writeControl adjustableRunTime` | each hex step's `produces`. `0` itself must be declared beside the field, or a restage carries the empty directory (C11 said so on the first run: "carried ... ['0']"). The summary is `<dim>_<N>_cells.dat`, with no `bathBidomain_` prefix (native, 2026-09-09) |
| BB2 | the tet route on a copy with `dimension "3D"`, `endTime 0.02`: `gmsh -3 setup/studies/tetConvergence/three_domain_box.geo.template -o three_domain_box.msh -format msh2 -setnumber lc 0.1`, `gmshToFoam three_domain_box.msh`, `checkMesh`, `setTorsoOrganConductivityField`, `cardiacFoam`, `bathBidomainInterfaceMetrics -latestTime` | all rc 0. gmsh: `three_domain_box.msh` only. gmshToFoam: `constant/polyMesh/{boundary,cellZones,faceZones,faces,neighbour,owner,pointZones,points}` and `sets/{bath,myocardium}`. checkMesh: nothing. setTorsoOrganConductivityField: `0/bodyAndOrgansConductivity`. cardiacFoam (2.7 s): `.withDefaultValues` and `postProcessing/3D_17_cells.dat`. bathBidomainInterfaceMetrics: `postProcessing/bathBidomainInterfaceMetrics.csv` (a second run changed no file) | each tet step's `produces`. No `topoSet` on this route: the template's two Physical Volumes are the two cellZones |
| BB3 | the native `phiERefPoint (-0.9 0.05 0.05)` under the native `electrodePair`, one step of cardiacFoam at 1D N=10 and 80, 2D N=10/20/40/80 and 3D N=10/20/40 (each blockMeshDict's three blocks set to that N, keeping a direction at 1 at 1) | rc 0 and no `FATAL` at every one; each wrote its `<dim>_<N>_cells.dat` | the native point works serially at every hex resolution the electrodePair studies use, except 3D N=80 (1.5 M cells, not run). It is not in a cell interior: x = -0.9 is a cell face at every N that is a multiple of 10, and in 2D z = 0.05 is the domain's top face. `findCell` still returns one cell serially; a parallel run is where two partitions can both claim it (the old module's reason for its half-cell shift, owner Q5) |
| BB4 | `update_foam_entry` on a copy of the real `constant/electroProperties`: `surfaceCurrentPatches = {"xMax": 0.01}`, `groundPatches = {"xMin": 0}` (scope `bidomainSolverCoeffs.bathPotentialDomain`) | `surfaceCurrentPatches` now holds `xMax 0.01` only (the native `xMin -0.01` is gone), and `groundPatches` holds `xMin 0`. The rewritten block headers gain extra indentation, which OpenFOAM ignores | the writer **replaces** a sub-dictionary rather than merging (owner Q4's condition), so no removal kind is needed |
| BB5 | the same `groundElectrode` keys through the record: `sweep-plan` of `coupling/sweep_coupling_study.json`, then a real `sweep-run` of `{"dimension": "2D", "numberCells": 10, "system/controlDict:endTime": 0.02}` plus the three keys | the staged file is BB4's; the run completes, every declared artifact `matched`, and `2D_10_cells.dat` reports `# fdaBathVariant groundElectrode` | the whole-map study key works end to end. `record_key_validation` checks each member against `bathPotentialDomain.groundPatches.<patch>` / `surfaceCurrentPatches.<patch>` (a scalar) |
| BB6 | `strict_plan` of the old factory on any bath case | refused: `'adjustableRunTime' is not one of ['runTime', 'timeStep', 'clockTime', 'cpuTime']` (field `writeControl`) | the catalogue listed four of OpenFOAM's seven `Foam::Time::writeControlNames` (v2412 `src/OpenFOAM/db/Time/Time.C`: `none`, `timeStep`, `runTime`, `adjustable`, `adjustableRunTime`, `clockTime`, `cpuTime`). Corrected in `common_dict_entries`; BB1's real run accepts the value |
| BB7 | parity: `sweep-plan` of all 14 old studies through the old factory (on a copy with the template from before the `DefineConstant` change and the byte-identical overlay restored), and of the 14 rewritten studies through the record; every case compared document by document (parsed with foamlib, `yes`/`true` and numbers normalised) | 70 cases, identical case ids. `electroProperties`, `controlDict`, `fvSchemes`, `fvSolution` and the selected `blockMeshDict.<dim>` agree in every case; gmsh's `lc` equals the old rendered `lc` in all 26 tet cases. Differences: `phiERefPoint` in 16 cases (the electrodePair 2D, 3D and tet cases, old half-cell shift vs the native point), and the two unselected `blockMeshDict.<dim>` files, which `numberCells` also writes | no case value is lost. `phiERefPoint` does not enter the error norms: the verifier compares zero-mean potentials under `electrodePair` (`manufacturedFDABathBidomainVerifier.C`) |
| BB8 | one real tet run through the record (`test_manufactured_bath_bidomain_tet_native.py`): `{"mesh": "tet", "dimension": "3D", "system/controlDict:endTime": 0.02, "tetNumberCells": 10}` | completes; every declared artifact is found; `3D_*_cells.dat` and `bathBidomainInterfaceMetrics.csv` written | the tet route is proved through the record, not only declared |

## S. Is it the same problem? Niederer parameters and the single cell (2026-09-27)

Owner question: before the full grid is read, do openCARP and cardiacFOAM
solve the same Niederer 2011 problem, and is the 0.5 mm gap at P8 (58.14 ms
against 143.04 ms, section Y) the model or the mesh? cardiacFOAM read from
native `omnid/tutorials-are-pointers` (`git show` / `git archive`); openCARP
from `/usr/local/lib/opencarp/share/tutorials`. Its probes are in
[`opencarp.md`](opencarp.md) J. Runs: the controller's scratch
`niederer-singlecell/` (`oc/`, `cf/`, `cable/`, `slab/`).

**Verdict.** Every tissue parameter matches the paper, within 0.01 %. The cell
model does not: cardiacFOAM runs TNNP **2004**, openCARP the **2006** model the
paper specifies. That costs about 1 ms at a converged P8. The 85 ms gap at
0.5 mm is the discretisation: coarse finite volumes behave like openCARP with
a lumped mass matrix.

| quantity | paper | openCARP (where) | cardiacFOAM (where) | status |
|---|---|---|---|---|
| ionic model | ten Tusscher–Panfilov 2006, epi | `imp_region[0].im tenTusscherPanfilov` (`nversion.par`); `limpet/models/tenTusscherPanfilov.model` has the 2006 structure and constants | `ionicModel TNNPcompactBatched`, which is TNNP 2004 (`src/ionicModels/TNNPBatched/TNNP_2004Batch.H`, `TNNP/TNNP_2004.H`): 17 states, g_Kr 0.096, g_Ks 0.245, g_CaL 1.75e-4 | **mismatch**. Neither solver offers the other's version |
| cell type | epi | `im_param "flags=EPI"` | `tissue epicardialCells` → flag 1 (`ionicSelector::tissueFlag`) | match, within each model |
| initial state | — | `-imp_region[0].im_sv_init singlecell.sv` (Vm −85.23 mV) | Vm −84.0 mV everywhere: the `myocardiumDomain` constructor's default (`-0.084` V), since the case has no `0/Vm`; it overrides the model's −86.2 mV for every ionic model | **mismatch** (S5) |
| cell integration | — | Rush–Larsen gates, forward Euler concentrations, lookup tables | `rushLarsen` on 10 gates, forward Euler on the rest, one ODE solve per step | same family |
| PDE time scheme | — | `parab_solve 1`, Crank–Nicolson | `backward` (BDF2), `implicit`, `godunov` | differ; both Δt-converged (Y) |
| Cm | 1 µF/cm² | fixed `Cm = 1.0` (`electrics.cc`) | `cm 0.01` F/m² | match |
| χ | 140 mm⁻¹ | `cellSurfVolRatio 0.14` µm⁻¹, `volFrac 1` | `chi 140000` m⁻¹ | match |
| σ (monodomain) | harmonic mean of σi (0.17, 0.019) and σe (0.62, 0.24) S/m | `g_il/g_it/g_el/g_et`; `bidm_eqv_mono` 1 takes the harmonic mean per direction (`electric_integrators.cc`) | `conductivity` given as (0.1334177215, 0.01760617761, 0.01760617761) S/m | match (1e-10) |
| fibres, frame | long axis, 20×7×3 mm | along x; x, y, z = 20, 7, 3 mm | along x; x, y, z = 20, 3, 7 mm (exact, since σt = σn) | match |
| stimulus strength | 50,000 µA/cm³ | `35.71` µA/cm² × 1400 cm⁻¹ = 49,994 µA/cm³ | `stimulusIntensity 50000` A/m³ | match (0.01 %) |
| stimulus duration | 2 ms | 2 ms | `updateExternalStimulusCurrent` includes the end time: one extra step (2.01 ms at Δt 0.01 ms) | minor |
| stimulus volume | 1.5 mm cube | the 64 nodes in the closed box, reaching 1.75 mm | the 27 cells whose centres are inside, exactly (1.5 mm)³ | minor; moves P1 only (1.25 vs 1.19 ms, X) |
| activation | 0 mV, upward | `lats threshold 0` | `activationThreshold 0` | match |

| # | probe | observed | conclusion |
|---|---|---|---|
| S1 | read `TNNP_2004Batch.H`, `TNNP_2004.H` | 17 states, 2004 constants (`TNNPinitConsts`) | `TNNPcompactBatched` is TNNP 2004, not the benchmark's 2006 model |
| S2 | the Niederer case for 3 steps with `debug (Vm)` | log `Vm=-84`; `0.0001/Vm` −0.0840222 V | the tissue starts at −84 mV, the domain default |
| S3 | native `singleCell` copy: `TNNPcompactBatched`, `rushLarsen`, `epicardialCells`, `stim_start 10; stim_duration 2; stim_amplitude 35.7142857; nstim1 1`, `endTime 0.51`, `deltaT 5e-06`; `blockMesh; cardiacFoam` | Vrest −85.58 mV (drifting from −86.2), peak 53.1 mV, max dV/dt 351 mV/ms, 0 mV at 1.244 ms after onset, APD90 274.5 ms | against openCARP 2006 (J1): the upstroke agrees within 0.02 ms (shared I_Na and I_K1); repolarisation differs (max trace gap 32 mV at 287.6 ms, APD90 15 ms shorter) |
| S4 | 15 mm cables, Δt 0.01 ms, dx 10, 50, 500 µm | along fibres 0.5972, 0.5935, 0.4105 m/s; across 0.2169, 0.2068, blocked | at 10 µm, 1.7 % (along) and 2.2 % (across) slower than openCARP full mass (J3): the model's effect, about +1 ms at a converged P8. At 500 µm, along −29 % and across blocked, like openCARP lumped (J3) |
| S5 | dx 0.5 mm slab, native and with `0/Vm` −0.08523 V | P8 143.043 and 143.651 ms | the initial state moves P8 by 0.6 ms |

Owner decisions, 2026-09-28: TNNP 2004 is intended for this benchmark, and the
−84 mV domain default stays for now. A single-cell initialization will come
later as its own native implementation.

## SC. singleCell (`electrophysiologyProtocols/singleCell`, plan 5.1)

Every run used a `git archive HEAD tutorials/electrophysiologyProtocols
/singleCell` copy of native `omnid/single-cell` (based on the branch of 2026-09-27),
OpenFOAM v2412 sourced. Each step's outputs were listed by hashing every
file before and after the step.

| # | command | observed | conclusion |
|---|---|---|---|
| SC1 | the native route, serially, on the case as committed: `blockMesh`, `cardiacFoam` (native default `endTime 2`, `deltaT 1e-6` -- 2,000,000 steps) | both rc 0. blockMesh: the standard `constant/polyMesh/{boundary,faces,neighbour,owner,points}` (and the directory itself). cardiacFoam (~24-26 s wall clock): `postProcessing/TWorld_endocardialCells_S1_1000.txt` and `..._S1_1000_Ta.txt` (the native case's own `activeTensionModel LandNiedererTWorld` also writes a second trace). No `constant/electroProperties.withDefaultValues`, no `0/` directory | each step's `produces`/`consumes`; `singleCellSolver::end` overrides `electroModel::end` without calling it, the same as `restitutionCurves` (R4) |
| SC2 | the record's `ionicModel` axis, swept `{"ionicModel": ["TNNP", "BuenoOrovio"]}` at a shortened `endTime 0.05`, native `tissue`/`activeTensionModel` otherwise untouched | `TNNP` completes (rc 0). `BuenoOrovio` aborts: `FOAM FATAL ERROR: Active tension model requires signal 'Cai' but provider does not supply it` (`activeTensionModel::validateProvider`), a 1-byte trace file | a native-case quirk, not a record defect: the case's own `activeTensionModel LandNiedererTWorld` is a fixed global default the `ionicModel` axis (unchanged from `restitutionCurves`, whose own case sets no `activeTensionModel` at all) was never asked to touch, and BuenoOrovio's ionic model does not export a `Cai` signal that model needs. `TWorld` (the native default) and `TNNP` both supply it and were used for C7 instead. A study that wants to sweep an ionic model incompatible with the native `activeTensionModel` must also clear or replace it directly (a direct `singleCellSolverCoeffs.activeTensionModel` key removal is untested here) |
| SC3 | the two committed native studies (`setup/sweep_ionic_model_tissue.json`, `setup/studies/tworldVsGaur/sweep_tworld_vs_gaur.json`), read against the ionic model catalog | all 24 distinct `ionic_model` values in the full sweep carry a catalogued `single_cell_stimulus_amplitude` (the `ionicModel` axis's own requirement); the old Python-vocabulary base keys `stim_start_ms`/`n_s1`/`end_time_buffer_s`/`write_after_time_s` in `sweep_tworld_vs_gaur.json`'s `base` matched no keyword of the deleted factory's own `make_spec` either -- already dead before this rewrite | both studies rewrite cleanly onto `ionicModel` plus direct `document:key` literals (`tissue`, `stim_period_S1`, `outputVariables.ionic.export`); the four dead base keys are dropped, not carried forward |
| SC4 | `setup/driver_config.json` (`{"ionic_models": ["Stewart"]}`) | named no key any current path reads (the same fate `restitutionCurves`'s own `driver_config.json` already met) | deleted natively, not migrated |

## PE. manufacturedMonodomainPseudoECG (`manufacturedSolutions/monodomainPseudoECG`, plan 5.4b-P)

Every run used a `git archive HEAD tutorials/manufacturedSolutions/monodomainPseudoECG`
copy of native `omnid/pseudo-ecg` (based on the branch of 2026-09-26), OpenFOAM v2412 sourced,
gmsh `/opt/homebrew/bin/gmsh`.

| # | command | observed | conclusion |
|---|---|---|---|
| PE1 | the native hex route on a copy resized to `(5 5 5)` and `endTime` cut to 4 steps: `blockMesh -dict system/blockMeshDict.3D`, then `cardiacFoam` | both rc 0, ~4 s total. `find -newer Allrun`: `constant/electroProperties.withDefaultValues`, `constant/polyMesh/{boundary,faces,neighbour,owner,points}`, `postProcessing/3D_5_cells.dat`, `postProcessing/pseudoECG.dat`, `postProcessing/manufacturedPseudoECG_ECG.dat`, `postProcessing/manufacturedPseudoECGSummary_ECG.dat`. No `0/` at all | this solve step does call `electroModel::end()` (`.withDefaultValues` is written, R4 does not apply here). The five outputs match the brief's prediction from the C++, confirmed rather than assumed. No `0/` dependency, the same shape bidomain's own record already established |
| PE2 | the tet route on a fresh copy, same `endTime` cut: `gmsh -3 setup/studies/tetConvergence/box.geo.template -o box.msh -format msh2 -setnumber lc 0.3` (706 elements), `gmshToFoam box.msh`, `checkMesh`, `cardiacFoam` -- **with no `fvSchemes` overlay swap**, `system/fvSchemes` used as-is | gmsh: `box.msh` only. gmshToFoam: `constant/polyMesh/{boundary,cellZones,faceZones,faces,neighbour,owner,pointZones,points}` and `sets/internal`. checkMesh: nothing. cardiacFoam: rc 0, same five names as PE1 (`postProcessing/3D_7_cells.dat` at this mesh's own resolution), and a manufactured-solution error table at the expected order of magnitude for the coarser mesh | `setup/studies/tetConvergence/fvSchemes` is not needed: every entry it sets (`ddtSchemes.default none`/`ddt(Vm) backward`, `gradSchemes.default leastSquares`, `divSchemes.default none`, `laplacianSchemes.default Gauss linear corrected`, `interpolationSchemes.default linear`, `snGradSchemes.default corrected`) already equals `system/fvSchemes`'s own value (confirmed by inspecting both files: the only differences are the header/comments, not a scheme). The tet route reads `system/fvSchemes` directly, like bidomain's and eikonalECG's tet routes (neither has an overlay file at all) |
| PE3 | `plan --strict --config '{"dimension":"1D","numberCells":5}'` against a real staged copy | staged `constant/electroProperties` shows both `monodomainSolverCoeffs.dimension "1D"` and `monodomainSolverCoeffs.ecgDomains.ECG.verificationModel.dimension "1D"` -- `ecgDomains.ECG.verificationModel.anisotropic` stays `yes` (the native default, untouched by this study) | the `dimension` axis's two-key patch (`ecg_verification_scope`) works end to end. **A real gap, not fixed here**: this combination (`dimension=1D`, `anisotropic=yes`) is exactly the one the catalogue's own `anisotropic` entry says is a native `FatalError` ("3D-only") -- but `cardiacfoam.validation._evaluate_ecg_anisotropic_consistency` only checks `anisotropic` against `verificationModel.type`, never against `dimension`. Nothing in omniD refuses this by name; every rewritten study that varies `dimension` away from `"3D"` also states `verificationModel.type`/`anisotropic` explicitly to avoid it (the record's own docstring table), but a study that forgets to would only find out from the real solver. Flagged as a concern, not built: the owner did not ask for a third key relation here, and inventing one was not asked either |
| PE4 | `describe` with no study values, and `plan --strict` of each rewritten study's cases (a preview per case, not a full solve) | `describe`: zero `record_preview.patches`, default variant `hex`, default command `blockMesh -dict system/blockMeshDict.3D` (C2). Every study's cases resolve with no refusal | proof (a) of the record's own recipe; the studies' `document:key`/axis vocabulary matches what the catalogue and the record's axes actually declare |
| PE5 | `cmp` of `setup/studies/tetConvergence/fvSolution` (checked for existence) | absent -- already deleted from the native tree before this task (README's own "Corrected 2026-09-26 (plan §5g Q10)" note) | Q10's fvSolution deletion for this tutorial predates 5.4b-P; nothing further to do there |
| PE6 | a real `sweep-plan` of all four rewritten studies (52 cases total), first with `conductivity` as the old module's bracket-literal string | every case that varies conductivity (`cartesianConvergence`, `tetConvergence`, `tetTemporalControl`) refused: `"...does not fit catalogued value_kind 'dimensioned_tensor': must be a mapping with value and dimensions"` | `monodomainSolverCoeffs.conductivity` is catalogued `dimensioned_tensor`; a study's direct key needs `{"value": [...], "dimensions": [...]}` (the shape `parse_dimensioned_literal`/`validate_value_shape` require), not the bracket-literal string form -- the same shape eikonalECG's own rewritten studies already use for the same catalogued key. Fixed (native, 2026-09-27); all 52 cases across the four studies now plan `ok` |

**The old defaults' 1D/2D/3D electrode tables, and why R1-R156 is dropped
everywhere.** `ECG_ELECTRODES_BY_DIMENSION["3D"]` (161 points: `E1`-`E5` plus
the `R1`-`R156` random scatter) was confirmed byte-identical to the native
file's own `electrodePositions` block before the module was deleted (a
direct diff, not a recollection). The old `_plan_case` wrote the whole
per-dimension table unconditionally through `resolve_electro_property_ensure`
(an upsert): for a 3D case this rewrote `R1`-`R156` to values they already
had (a no-op), and for a 1D/2D case it never touched `R1`-`R156` at all
(ensure only writes the keys it is given, so any `R`-point already on disk
from the native file's initial state is left alone, not removed). Byte-for-
byte, writing `R1`-`R156` or not therefore produces identical case content
either way, at every dimension -- so no rewritten study restates it, only
`E1`-`E5` (which the old code genuinely varied per dimension) become direct
study keys, in the two studies that vary `dimension` (`cartesianConvergence`,
`temporalConvergence`).

Native commit for this task: rewrites the four committed studies to
`document:key`/axis vocabulary and corrects the native README's stale
`__LC__`/`run_mono_tet.sh`/`summarize_tet.py` references and output-file
names (§5g Q2/Q3/Q8, tutorials-are-pointers 5.4b-P). Q11's `anisotropic yes`
and the `DefineConstant` gmsh template were already on `omnid/tutorials-are-
pointers` before this task started (confirmed, not redone).

**Every other old-factory write, accounted for** (moved here 2026-09-27 from
the record's own docstring, owner audit: evidence belongs in this log, not
in code). `monodomainSolverCoeffs.verificationModel.type` becomes a direct
study key: the native default is `manufacturedAnisotropicMonodomainVerifier`;
the old Python module-level default, `manufacturedFDAMonodomainVerifier`
(FDA), is deleted, so a study that wants FDA now states it explicitly
(`temporalConvergence` does, for parity with its own prior behaviour, since
its JSON never overrode this key and the old code's module-level default
applied). `ecgDomains.ECG.ecgSolver`/`verificationModel.enabled` are dropped
entirely: never varied by any of the four committed studies, and the native
case already holds `pseudoECG`/`yes`. `verificationModel.referenceQuadrature
Order`/`checkQuadratureOrders` are dropped the same way: never varied,
native already holds `96`/`(6 12 24 48)`. `ecgDomains.ECG.electrodePositions
.<E1-E5>` become direct study keys, in the two studies that vary `dimension`
(`cartesianConvergence`, `temporalConvergence`) -- `R1`-`R156` stays dropped
everywhere, reasoning above. `grad_scheme` becomes a direct
`system/fvSchemes:gradSchemes.default` key (the literal OpenFOAM token, not
the old kwarg's enum). `end_time` becomes a direct
`system/controlDict:endTime` key. `numerics_profile` is dropped: its one
profile's overlay is the no-op already established above (the tet
`fvSchemes` overlay). `phi_tolerance` is dropped: it never appears in any of
the four committed studies (it is a bidomain-only key; `monodomainSolver
Coeffs` has no equivalent). `ecg_enabled`/`piecewise_sweep`/`mesh_family`/
`dimensions`/`solver_types`/`run_in_parallel` are dropped: the sweep JSON's
own zip/variant-selector vocabulary and Q6 (serial only) replace them.
Block-mesh resolution (hex) and gmsh `__LC__`/`render_tet_geo` (tet) become
the `numberCells`/`tetNumberCells` axes respectively -- the template takes
`lc` via CLI now, so there is nothing left to render.

## MD1D3D. manufacturedMonodomain1D3D (`manufacturedSolutions/monodomain1D3D`)

Replaces two old factory tutorials that both pointed at this one native
case: `manufactured_monodomain_1d3d` (the coupled solve) and
`manufactured_purkinje_graph` (the graph-only diagnostic, now this record's
`graphOnly` variant). The record's `default_variant` is `coupled`, not
`graphOnly` (owner Q2: "blockMesh is always the default") -- the native
`Allrun` itself runs the coupled solve, not the diagnostic, so this matches
what the case actually ships as its own default.

**MD1: the `Allrun` sed is dead.** `system/blockMeshDict.3D` has held a
literal `hex (0 1 2 3 4 5 6 7) (20 20 20) simpleGrading (1 1 1)` since
native, 2026-08-18 ("one explicit blockMeshDict convention, .3D = 20^3");
`sed "s/NCELLS/${N_CELLS}/g" system/blockMeshDict.3D > .../.active` finds no
`NCELLS` token and copies the file unchanged, so `N_CELLS` (default 80 in
`Allrun`) has silently done nothing since that commit. Verified: two
archived copies of the case, one running the unmodified `Allrun`
(sed/`.active`/`rm`) and one running `blockMesh -dict
system/blockMeshDict.3D` directly, both at the native default, produce
byte-identical `constant/polyMesh`, `constant/electroProperties
.withDefaultValues`, every time directory, `postProcessing/`,
`verification/` and identical manufactured-solution error summaries
(`diff -rq`, zero differences). This case ships no
`regression/regressionTest.sh` (confirmed: no `regression/` directory under
this case, unlike bidomain/eikonalECG/pseudoECG), so the Allrun fix is
verified this way rather than against a regression reference.

**MD2: `graphFile` is a plain, unquoted native word**, read directly as an
`IOdictionary` object name (`conductionSystemDomain::readGraphFile`,
`conductionSystemDomain.C:152-170`): `graphFile purkinjeGraph;` opens
`constant/purkinjeGraph`. No copy, no rename -- naming
`purkinjeGraph.nodes041` directly opens that file. Already catalogued
(`dict_entries_catalog.py`, `purkinjeGraphModelCoeffs.graphFile`,
`source_refs` citing this same file).

**MD3: `cardiacFoam` (coupled) at N=5 is too coarse for the default PVJ
coupling.** A real run at `(5 5 5)` (dx = 0.2) fails:
```
--> FOAM FATAL ERROR: (openfoam-2412)
pvjRadius is smaller than the local myocardium cell size for PVJ terminal 0.
  terminalLocation        = (0 0.166667 0.333333)
  pvjRadius               = 0.11
  nearestCellDistance     = 0.124722
  nearestCellVolume       = 0.008
  equivalentCellLength    = 0.2
```
`(10 10 10)` (dx = 0.1) succeeds in well under a second. Matches the old
Python module's own coarsest `number_cells` value (10) and the native
`coupledConvergence` studies' own coarsest point -- neither the old code
nor the native studies ever tried N=5. `pvjRadius` (0.11, native default)
is unaffected by `rPvj` (the coupling-strength override the `decoupled`
study sets to `1e6`), so this floor applies to all three `coupledConvergence`
studies alike, not only `sweep_active`.

**MD4: what a real coupled run writes**, `blockMesh -dict
system/blockMeshDict.3D` then `cardiacFoam`, N=10, `graphFile` left at the
native default (`purkinjeGraph`, 41 nodes):
- `constant/polyMesh`'s standard five files (one zone-free `hex (` block --
  `POLY_MESH_OUTPUTS`, matching every other record's own mesh step);
- `constant/electroProperties.withDefaultValues` (`electroModel::end`, P4's
  R4 -- every non-`singleCellSolver` solve writes it);
- `postProcessing/3D_10_cells.dat`: the myocardium verifier's manufactured-
  solution error summary, named `<dim>_<N>_cells.dat` (the same convention
  bidomain/eikonalECG/niederer2011 use);
- `postProcessing/graph_1D_41_nodes.dat`: the GRAPH verifier's own error
  summary, named `graph_<dim>_<n>_nodes.dat` where `<n>` is the number of
  nodes in whichever graph `graphFile` selected (41 for the plain default;
  varies per `constant/purkinjeGraph.nodes*` file) -- a new naming
  convention this record is the first to observe;
- `postProcessing/purkinjeNetwork.dat`: one row per written instance, one
  `Vm`/PVJ-current column pair per graph node;
- `postProcessing/purkinjeNetworkVTK/purkinjeNetwork_NNNNNN.vtk` (one per
  written instance, sequentially numbered, not named by time value) plus
  `purkinjeNetworkVTK/purkinjeNetwork.vtk.series`;
- `verification/coupled1D3DMonodomain_diagnostics.csv`: the coupling
  verifier's own diagnostics (`domainCouplings.couplingA`'s
  `coupled1D3DMonodomainVerifier`), written to a TOP-LEVEL `verification/`
  directory -- not under `postProcessing/`, and not a directory any
  existing staging convention drops, so it must be declared as a `produces`
  path or a restage would carry it forward as if authored (C11). Present
  regardless of `couplingMode`/`rPvj`: all three `coupledConvergence`
  studies use the same `couplingA` entry, so its verifier always runs.

**MD5: `runPurkinjeGraph` (graphOnly) writes strictly less.** Same
`blockMesh` step, then `runPurkinjeGraph` in place of `cardiacFoam` (a real,
separately-built utility,
`applications/utilities/runPurkinjeGraph/runPurkinjeGraph.C`) at the same
N=10, default graph: writes only the `graph_1D_41_nodes.dat`/
`purkinjeNetwork.dat`/`purkinjeNetworkVTK/*` triad from MD4 above -- no
`electroProperties.withDefaultValues` (it calls
`conductionSystemDomain::end()` directly, never `electroModel::end`,
matching `restitutionCurves`'s own `singleCellSolver` precedent), no
`*_cells.dat` (no myocardium verifier: nothing constructs one), no
`verification/` (the coupling verifier is never constructed either -- there
is no myocardium domain to couple). `grep` over both `runPurkinjeGraph.C`
and `conductionSystemDomain.C` finds no reference to `physicsProperties`,
`fvSchemes` or `fvSolution` at all, and the log confirms it: no "Selecting
physicsModel electroModel" line (`cardiacFoam`'s own first line), only
"Selecting ODE solver RKF45".

Native commit for this task: removes `Allrun`'s dead
`sed`/`.active`/`rm`; rewrites the three `coupledConvergence` studies onto
`graphFile`/`numberCells`/direct-key vocabulary (same graphs, cell counts
and time steps as the old Python defaults); adds
`setup/studies/graphConvergence/sweep_graph_only.json`, the old
`manufactured_purkinje_graph` tutorial's entire reason to exist, as a real
committed study of the `graphOnly` route, sweeping all six committed
`constant/purkinjeGraph.nodes*` files. `setup/select_purkinje_graph.sh`
(a human convenience script that copies a numbered graph onto the plain
`constant/purkinjeGraph`) is untouched -- the axis makes it unnecessary for
an automated run, but it still works for a human running `./Allrun` by
hand. `setup/post_processing_coupled_1D3D.py`/
`post_processing_purkinje_graph.py` (the old sweep's own aggregation
scripts, keyed on an old-shape output-directory-per-case layout) are not
touched or exercised by this migration; see the report's concerns.

## K. The C++ scans as production gates (truth layer, 2026-09-28)

Native tree: `git archive omnid/tutorials-are-pointers` (of 2026-09-27) `tutorials src`, supplied as `OMNIDRIVER_NATIVE_TUTORIALS=<extract>/tutorials`; the profile's `cxx_mapping.source_root` makes the source `<that>/../src`.

| # | command | observed | conclusion |
|---|---|---|---|
| K1 | `plan --strict --entry niederer2011` with the variable unset | one `info` `plugin_cxx_source_not_supplied`, plan `ok` | before this, `source_roots: ../../../../../../src` resolved to `~/src` and every plan warned `plugin_cxx_source_unavailable` and scanned nothing |
| K2 | the same with the variable set | `catalog_coverage_errors: []`; the dictionary-key scan 0.66 s, the runtime-selection scan 0.10 s | the scan is cheap enough for every plan |
| K3 | `test_rtst_enum_contract.py` logic against the tree, first run ever (it was `skip_without_monorepo`) | 4 unclassified enums: `ecgDomains.<name>.verificationModel.{type,dimension}`, `ecgDomains.<name>.personalizedTemplates.ionicModelConfig.{tissue,solver}` | `type` is the `ecgVerificationModel` table (`ecgVerificationModel.C` reads `verificationModel.type`), values equal; `dimension` is a plain `cfg.lookup` word; `tissue`/`solver` reach `ionicModel::New` through `eikonalTemplateGenerator.C` like the top-level ones. Classified in `dict_key_allowlist.json`'s `runtime_selection` |
| K4 | the same check over the whole `get_dict_entries()` (the test read only the physics and electro catalogues) | 4 more: `startFrom`, `stopAt`, `writeControl`, `writeFormat` | upstream OpenFOAM `controlDict` words read by `Foam::Time`, not tables; classified the same way |
| K5 | stale waivers the new `unused_selector_mapping` list reports | `ecgDomains.<name>.manufactured.dimension` (no longer catalogued); internal `ecgVerificationModel`, `couplingVerificationModel`, `graphVerificationModel` (all mapped) | removed |
| K6 | `scripts/regenerate-ionic-catalog.py --check` against the same source | exit 0 | the committed ionic catalogue matches the `*_Names.H` headers |

## S. The scan as data (pass 2, 2026-10-01)

Native tree: `git archive omnid/tutorials-are-pointers` (of 2026-09-28) `tutorials src`. Scanner: `omnidriver.openfoam.dict_keys_scanner`.

| # | probe | observed | conclusion |
|---|---|---|---|
| S1 | `scan_source(<tree>/src)` | 285 files, 539 reads (440 key reads, 99 sub-dictionary reads) in 0.86 s; digest 0.09 s; a cached scan loads in 0.12 s | cheap enough to recompute the digest every plan |
| S2 | resolution over the 440 key reads | scope resolved 80.2 % (literal keys 80.6 %); type resolved for 92.7 % of the 259 value reads; 40 % read inside a class a selection table registers | the unresolved 20 % are receivers the scan cannot show to be a dictionary: `dict.parent()`, helper-returned pointers (`singleCellStimulusDict(dict)`), `auto` locals |
| S3 | every literal read the regex scanner found, against the new scan | all found but five: `Vm`/`Iion` (`debugVars_`, a `wordHashSet` member), `endocardialCells`/`mCells`/`epicardialCells` (`const wordList tissues`) | not dictionary reads; they were allowlist waivers |
| S4 | the catalogue against the scan | `$ELECTRO_MODEL_COEFFS.ecgDomains.<name>.reportElectrodeLookup` and `...purkinjeGraphModelCoeffs.outputVariables.probeNodes`: no read | native removed both on 2026-08-16 ("remove unused/unwired debug toggles"); the old check skipped every path with a `<name>` segment, so it never saw them. Removed from the catalogue |
| S5 | catalogued keys with no literal read | the seven `controlDict` keys (`Foam::Time`), `solver`/`absTol`/`relTol`/`maxSteps` at three scopes (upstream `ODESolver`, handed the dictionary by `ionicModel`), `conductivity{,Intracellular,Extracellular}` (`conductivityFieldSpec::dictionaryEntry`) | reviewed as `unseen_reads` in `dict_key_allowlist.json`, each group with why |
| S6 | `required` against the C++ | 22 catalogue-optional keys are read with `get`/`lookup` (inside optional sub-dictionaries or selected classes); `graphFile` and `conductivitySource` are catalogue-required and read under a `found` guard with no default | a contradiction only when the C++ gives a required key a default; control flow decides the rest |
| S7 | reads the catalogue lacks | 14: `ODESolver` (sub-dictionary), `electroMechanicalModel`, `TaScale`, `Tmax`, `V0`, `gamma`, `amplitude`, `initializeFields` (`electroMechanicalProperties`), `conductionEdges`, `pvjResistances` (the generated graph file), `torsoSurface` (`ecgModelIO::loadSurface`) | each a `plugin_catalog_uncatalogued` note; none needs a waiver |
| S8 | a read of `omnidriverProbe` added to a scratch copy of `ionicModel::New`, the key set in `singleCell`'s `electroProperties`, `plan --strict` with `singleCellSolverCoeffs.omnidriverProbe: 2.5` | plan `ok`; one uncatalogued note naming it (`scalar`, default `1.0`, `ionicModels/ionicModel/ionicModel.C`); staged case holds `2.5`; the value `"high"` is refused by the scanned type; without the C++ read the study is refused | decision B end to end: `test_cxx_scan_native.py` |
| S9 | wave-1 review probes: a new `get<label>("export")` in an unrelated new file | both catalogued `outputVariables.*.export` entries failed the plan (type contradiction) | a read rooted at a function parameter matched any same-named catalogue key. A read now counts against an entry only when it agrees beyond the final name or is in a file the entry cites |
| S10 | the same S8 study with the key absent from the case; `get<label>`, `lookupOrDefault`, a key in a new sub-dictionary, a key read through a helper | each raised `KeyError: Key ... not found` from the renderer | record studies wrote with `set`. A validated key is now written with `ensure`, which creates missing sub-dictionaries and top-level keys |
| S11 | `omniStim.duration` read at that path; `outputVariables.omniParam` where the C++ reads `omniParam` directly in the coeffs block | the first refused ("no such key"), the second accepted | acceptance compared only overlapping path ends. `locate` now places each root in the document from its anchored catalogued reads and the dictionaries calls pass it; a key is accepted only where a placed read spells its path exactly. `ionicModel::New`'s dictionary is placed at `$ELECTRO_MODEL_COEFFS`, Purkinje's coeffs and the eikonal ionic config; `electroMechanicalProperties` roots stay unplaced in `electroProperties` |
| S12 | a copy of `AlievPanfilov` as `OmniProbe`, selected by `ionicModel` | the scan listed it uncatalogued, then the plan failed `unknown_ionic_model` | the menu checks now accept a name the scanned table behind the enum registers (`registered_menu`) |
| S13 | a cache file with one read removed; a truncated cache file | the first gave a false contradiction, the second a `JSONDecodeError` on every plan | the digest now covers the scanner modules, the file carries a checksum of its payload and is written by `os.replace`; an unreadable or altered file is rescanned |

## V. The declared shell (`omnidriver env`, 2026-09-28)

| # | command | observed | conclusion |
|---|---|---|---|
| V1 | `bash -c 'source /Volumes/OpenFOAM-v2412/etc/bashrc; ...'` | `WM_MPLIB=SYSTEMOPENMPI`, `FOAM_MPI=sys-openmpi`, `MPI_ARCH_PATH=/opt/homebrew/Cellar/open-mpi/5.0.9`; `mpirun` is `/opt/homebrew/bin/mpirun`, `mpirun (Open MPI) 5.0.9` | the bashrc does not put an MPI bin on `PATH` for a system Open MPI; `mpirun` is whatever `PATH` finds first. `WM_MPLIB` names the family it must be |
| V2 | `omnidriver env --plugin cardiacfoam` with `OPENFOAM_BASHRC`, `DYLD_LIBRARY_PATH`, `OMNIDRIVER_NATIVE_TUTORIALS` set | `status: ok`, preflight `[]`, `cardiacFoam` from `$FOAM_USER_APPBIN` | the declared recipe checks clean |
| V3 | the same with `/usr/local/lib/opencarp/lib/petsc/bin` first on `PATH` | `openfoam_mpi_launcher_mismatch`: "mpirun on PATH (.../petsc/bin/mpirun, 'HYDRA build details:') is not the SYSTEMOPENMPI MPI OpenFOAM was sourced with" | the 2026-09-28 mixing mistake (two parallel tests failed) is now refused by name, by a parallel `plan --strict` too |

## Z. cardiacFOAM on tetrahedral meshes (2026-10-09)

The Niederer N-version case (native tree `omnid/tutorials-are-pointers` of 2026-10-08, exported, untouched) on
three tetrahedral meshes at dx 0.5 mm, to separate the mesh from the method
behind the hex-versus-FE gap of section Y and `torchcor.md` section H. Every
native value is kept; only the mesh changes, and `system/controlDict` takes
the `cartesianConvergence` dx 0.5 row's `deltaT 5e-06`, `endTime 0.2`
(staged `constant/` and `system/` diffed against native: only those two
lines). Runs, scripts and logs under
`~/omnid-runs/2026-10-09/tetfoam/`. OpenFOAM v2412, serial,
the shell `omnidriver env --plugin cardiacfoam` prints; the three runs ran
concurrently while another agent's cardiacFOAM jobs ran.

Meshes: (A) openCARP `mesher` at 500 µm (`transverse/mesh_mesher`, 5 tets per
cube) and (B) TorchCor's runner gmsh mesh (`transverse/mesh_gmsh`, the mesh of
`torchcor.md` G1/H3/H5), converted by `carp2msh.py` (CARP µm → metres,
x_f = x_c, y_f = z_c, z_f = 7 mm − y_c, det +1); (C) cardiacFOAM's own tet
route (`niederer2011`, `mesh: tet`, `tetDx 0.0005`).

Probes read from `postProcessing/Niedererpoints/0/activationTime`
(`interpolationScheme cellPoint`: cell-centred values interpolated to the
point). Probe order maps to the labels of `benchmarks/niederer2011.json` one to
one under the frame map: probe 0 (0,0,7) mm → P1 (0,0,0); 1 (0,0,0) → P2
(0,7,0); 2 (20,0,7) → P3; 3 (20,0,0) → P4 (20,7,0); 4 (0,3,7) → P5 (0,0,3);
5 (0,3,0) → P6; 6 (20,3,7) → P7; 7 (20,3,0) → P8; 8 (10,1.5,3.5) → P9
(10,3.5,1.5).

| # | command | observed | conclusion |
|---|---|---|---|
| Z1 | `carp2msh.py ../transverse/mesh_{mesher,gmsh} slab_{mesher,gmsh}.msh` | mesher 4305 nodes, 16 800 tets, 3536 boundary triangles; gmsh 3675 nodes, 16 062 tets, 4114 triangles. Both: bounding box (0,0,0)-(0.02,0.003,0.007) m, total volume 4.2e-7 m³, no tet changes sign, a node at all eight corners (P1 at (0,0,0.007) m), the stimulus box holds the same nodes in both frames (64 and 42) | the frame map is right; one physical surface `walls`, the native blockMeshDict's only patch |
| Z2 | `gmshToFoam` + `checkMesh` on each | `Mesh OK` for both. mesher: 16 800 cells, non-orthogonality max 1.2e-6, skewness 0.25, aspect 2.08. gmsh: 16 062 cells, non-orthogonality max 64.8 (average 21.1), skewness 0.79, aspect 8.2. One patch `walls` (`type patch`); the written `Vm` has `walls { type zeroGradient; }` | no warnings. The 5-tet split of a cube is orthogonal for a two-point flux; the gmsh mesh is not, so `Gauss linear corrected` carries a non-orthogonal correction there. The solver applies zeroGradient whatever the patch is called |
| Z3 | `omnidriver run --case <dir> --plugin cardiacfoam --scratch-dir <tetfoam>/scratch` | `action=run requires --strict or --run-document` | `--case` runs only as `run --strict`, as `AGENT_GUIDE.md` shows |
| Z4 | the same with `--strict`, the case folder directly in `tetfoam/` | `scratch root .../tetfoam/scratch is inside cases root .../tetfoam` | the case folder's parent counts as the cases root; moved the cases to `tetfoam/cases/` |
| Z5 | the same, the case's `constant/polyMesh` made beforehand and `blockMesh` removed from `Allrun` | `failed`, diagnostic `solver_fatal_error`: `Cannot find file "points" in directory "polyMesh"`; the staged case has no `constant/polyMesh` and no `slab.msh` | **omniD finding:** staging drops `polyMesh` and every `*.msh` (`openfoam_case_runtime_conventions`: `generated_directory_names`, `generated_file_suffixes`), so a `--case` folder cannot carry an authored mesh, the same defect as ROADMAP §5's cond2cardiacFOAM item. The failure is reported by the solver, not refused before the run |
| Z6 | the mesh renamed `slab.gmsh2`, `Allrun` running `gmshToFoam slab.gmsh2` and `checkMesh` in place of `blockMesh`; `run --strict --case` for (A) and (B) | `ok` for both; wall 1135 s and 1150 s (solver ClockTime 1131 s, 1146 s); every cell activated (max 50.4 ms, 50.6 ms) | omniD drives the tet cases end to end once the mesh source has a name staging keeps |
| Z7 | (C): `level_study.py --study .../tetConvergence/sweep_tet_generic.json --where tetDx=0.0005 --where system/controlDict:deltaT=5e-06`, then `omnidriver sweep-run --plugin cardiacfoam --spec <it> --output-dir native_tet/out --scratch-dir <tetfoam>/scratch` | `ok`, wall 1196 s (ClockTime 1186 s); gmsh 3739 nodes, 16 442 tets; checkMesh `Mesh OK`, non-orthogonality max 69.3 (average 21.0), skewness 0.74, aspect 8.5; every cell activated (max 50.5 ms) | the native tet route runs through omniD unchanged |
| Z8 | after the staging fix (branch `fix/case-supplied-mesh`): `run --strict --case <dir> --plugin cardiacfoam --scratch-dir <case-mesh>/scratch` on two copies of (A) with `endTime 0.01`, one holding `constant/polyMesh` made by `gmshToFoam` beforehand (`Allrun` without it), one holding `slab.msh` that `Allrun` converts | both `ok`, wall 59 s and 58 s; each staged case keeps its mesh (`constant/polyMesh`, `slab.msh`), `checkMesh` 16 800 cells, `cardiacFoam` reaches `Time = 0.01` and `End`; time, `processor*` and `log.*` paths are still dropped | Z5 fixed: staging drops a mesh only where a record's step declares it produced, and a `--case` record declares nothing. Runs and logs under `~/omnid-runs/2026-10-09/case-mesh/` |
| Z9 | the same for cond2cardiacFOAM's native `cases/idealizedHeart` (a `git archive` of `origin/main` of 2026-10-04, committed `constant/polyMesh`): `run --strict --repo <archive> --case <archive>/cases/idealizedHeart --plugin cond2cardiac` | `ok`, 5 s; the staged case keeps all eight `polyMesh` files and the four utilities write their fields | ROADMAP §5's cond2cardiacFOAM `--case` item, resolved by the same rule; the idealized records no longer need a `mesh` input to opt their committed mesh back in |
| Z10 | `plan --strict --entry idealizedHeart` on that archive with `constant/polyMesh/points` deleted | `failed` before anything runs: `step 'conductivity' consumes ['constant/polyMesh/points']`, which the staged case lacks and no earlier step produces | a staged case missing a declared input is refused by name, not left for the solver to find |

**Activation times (ms).** cardiacFOAM hex from Y3. openCARP and TorchCor from
`torchcor.md`: mesher H2 (TorchCor θ 1) and G4/H4 (openCARP θ 0.5); gmsh H3
(TorchCor θ 1) and H5 (openCARP). Their P9 is read here from the saved
activation files at the nearest node: openCARP's `init_acts_vm_act-thresh.dat`
(a node on mesher; 0.27 mm off on gmsh) and TorchCor's G1
`activation_times.dat` (gmsh, 0.27 mm off); TorchCor's mesher P9 was not saved.

| point | cF hex | cF (A) mesher | cF (B) gmsh | cF (C) native gmsh | openCARP mesher | TorchCor mesher | openCARP gmsh | TorchCor gmsh |
|---|---|---|---|---|---|---|---|---|
| P1 | 1.192 | 1.191 | 1.191 | 1.191 | 1.241 | 0.955 | 1.245 | 0.955 |
| P2 | 132.193 | 28.529 | 28.090 | 28.579 | 47.354 | 46.100 | 21.900 | 21.375 |
| P3 | 46.543 | 37.736 | 37.617 | 37.506 | 32.884 | 32.385 | 33.558 | 33.075 |
| P4 | 142.004 | 49.449 | 48.371 | 48.482 | 57.960 | 56.750 | 38.633 | 38.050 |
| P5 | 35.900 | 8.338 | 7.830 | 8.065 | 11.506 | 10.650 | 6.962 | 6.425 |
| P6 | 133.508 | 30.381 | 29.954 | 30.522 | 47.678 | 46.395 | 22.916 | 22.180 |
| P7 | 55.912 | 39.368 | 38.877 | 38.666 | 33.801 | 33.275 | 34.062 | 33.640 |
| P8 | 142.914 | 50.424 | 50.441 | 50.301 | 58.051 | 56.830 | 40.908 | 40.325 |
| P9 | 70.637 | 23.744 | 24.214 | 23.921 | 24.848 | — | 19.723 | 19.220 |

**What they show.**
- **cardiacFOAM barely sees which tet mesh it is on.** (A), (B) and (C) agree
  within 1.1 ms at every point, where the two FE solvers move by 17-26 ms
  at P2, P4, P6 and P8 between the same two meshes (H2, H5). The mesh
  sensitivity of section H belongs to node-based FE at 0.5 mm, not to the
  meshes alone.
- **Hex and tet FV differ far more than any tet result from another.** On tets
  P8 is 50.4 ms against the hex's 142.9 ms; P2 28.5 against 132.2. The slow
  transverse conduction of Y is a property of the 0.5 mm hex mesh (six cells
  across 3 mm, a two-point flux along the axes), not of cardiacFOAM's FV as
  such.
- **Against FE on the same mesh,** cardiacFOAM is 4-5 ms slower along the fibre
  (P3, P7), faster across it on mesher tets (P2 28.5 against 46-47) and slower
  across it on gmsh tets (P2 28.1 against 21.4-21.9). Its P8 (50.4 ms) falls
  between FE's two meshes (40.3-40.9 and 56.8-58.1).
- **Not like for like in unknowns:** FV stores one value per tet (16-17k), FE one
  per node (3.7-4.3k), so on one mesh FV has about four times the unknowns. The
  probe value is cell-centred data interpolated to the point (`cellPoint`), and
  at a corner it comes from the adjacent cells through the zeroGradient wall.
- **The stimulus** covers 135 cells on (A) (27 cubes × 5) and 141 on (B) and (C);
  P1 is 1.191 ms on all three, against FE's 0.955 (TorchCor at its 50 µA/cm²,
  H7) and 1.24 (openCARP).
- None of this is converged; the paper's P8 is 37.8-48.7 ms at dx 0.1 mm.

## AA. The native obliqueWall study against openCARP and TorchCor (2026-10-09)

Native tree `omnid/tutorials-are-pointers` of 2026-10-08 (exported, untouched), OpenFOAM v2412, serial, Δt
0.01 ms, each row sliced from a native study by `level_study.py` and run with
`omnidriver sweep-run --plugin cardiacfoam`. Runs under
`<runs>/2026-10-09/oblique/runs/`; read by
`omnidriver compare` (`<runs>/2026-10-09/oblique/reports/`). The FE side is in
`opencarp.md` M and `torchcor.md` I.

| # | command | observed | conclusion |
|---|---|---|---|
| AA1 | read `myocardiumDomain.C`, the native `electroProperties` and `fvSchemes` | `timeCouplingScheme` defaults to `godunov`, absent from the case; the case's `ddtSchemes default backward`. `godunov_0` sets `godunov` + `Euler`, `sbdf2_0` `sbdf2` + `backward` | no oblique file is the native case. `godunov_0` keeps the C++ default coupling and the native walls, and changes only the time derivative: chosen |
| AA2 | `cartesianConvergence` at dx 0.5 mm, native and with `--set system/fvSchemes:ddtSchemes.default="Euler"` | P1-P9 move by at most 0.48 ms (P8) | the one departure of `godunov_0` is small next to anything below |
| AA3 | `godunov_0` at dx 0.5 and 0.2 mm; its `activationTime` field at the last time | P3 = P7 and P4 = P8 to every printed digit at both levels; at dx 0.2 every cell of the columns x = 10 and 19.9 mm activates at one time across y (23.274, 48.141 ms) | **with `zeroGradient` walls the front becomes uniform across the 3 mm** (n·∇V = 0 admits V(x − ct) whatever σxy), where openCARP and TorchCor, whose wall is no flux n·σ∇V = 0, keep P7 3.6-5.2 ms ahead of P3 |
| AA4 | `godunov_A` at dx 0.5; `godunov_AB` at dx 0.5 and 0.2 | A 0.5: P3 76.18, P7 70.94. AB 0.5: P3 80.60, P7 75.12; AB 0.2: P3 59.75, P7 54.53 | the sealed walls restore the FE ordering (P7 before P3, by 5.2-5.5 ms as openCARP's 3.6-4.9). `AB` (`conormal`) is cardiacFOAM's counterpart of the FE wall |
| AA5 | `godunov_0` at dx 0.5 with σxy negated (a probe, not a native file); `probes/s1_sign/sign.py` on the top cell layer against openCARP's ±90 runs | +σxy: 12.70 → 12.45 ms from z_c 0.25 to 2.75 mm at x 4.25; −σxy: 15.58 → 18.09, as openCARP's +90/−90 | the native tensor is openCARP's `fibers.imbrication 90`, by the P3/P7 ordering: openCARP +90 has P7 49.51 < P3 53.07, −90 has P7 56.55 > P3 52.97, and `godunov_AB` with +σxy (AA4) has P7 < P3. The z-profile alone does not settle it: `godunov_0`'s +σxy column rises at x = 2.25 mm (4.91 → 6.68 ms) where openCARP's +90 falls, its `zeroGradient` walls being another problem (AA3) |
| AA6 | the native tet route (`tetConvergence`, `tetDx 0.0005`), aligned and with `godunov_0`'s five patches added by `--set` | `ok`; solve 564 s each (two running at once); oblique P3 49.34, P7 49.38 | the tet mesh with `zeroGradient` also loses the P3/P7 ordering |

**P1-P9 (ms).** Hex `0` is the native study's file; aligned 0.2 is the
threeway run of the same day (same tree and native study).

| pt | hex 0.5 aligned | hex 0.5 `0` | hex 0.5 `AB` | hex 0.2 aligned | hex 0.2 `0` | hex 0.2 `AB` | tet 0.5 aligned | tet 0.5 `0` |
|---|---|---|---|---|---|---|---|---|
| P1 | 1.195 | 1.187 | 1.185 | 1.193 | 1.186 | 1.186 | 1.194 | 1.186 |
| P2 | 132.290 | 128.444 | 128.906 | 40.496 | 40.236 | 40.532 | 28.595 | 26.921 |
| P3 | 46.517 | 73.877 | 80.596 | 35.133 | 48.140 | 59.746 | 37.566 | 49.340 |
| P4 | 142.131 | 144.663 | 152.800 | 53.625 | 59.875 | 68.751 | 48.537 | 58.366 |
| P5 | 35.929 | 6.446 | 8.702 | 11.229 | 4.831 | 6.492 | 8.072 | 4.768 |
| P6 | 133.607 | 128.444 | 128.475 | 42.268 | 40.404 | 41.067 | 30.541 | 28.332 |
| P7 | 55.961 | 73.877 | 75.118 | 36.568 | 48.140 | 54.534 | 38.726 | 49.377 |
| P8 | 143.043 | 144.663 | 149.651 | 54.595 | 59.875 | 64.729 | 50.353 | 58.495 |
| P9 | 65.784 | 65.470 | 68.305 | 24.095 | 27.295 | 30.672 | 23.943 | 27.721 |

Solve times: hex 0.5 112-132 s, hex 0.2 787 s (`0`) and 838 s (`AB`). At dx
0.2 the `0` corners P3, P4, P7, P8 sit within 0.1-4.6 ms of openCARP's
(51.84, 59.75, 46.90, 55.33): closer than `AB` (7.6-9.4 ms), because the
uniform front of AA3 runs faster along x. Agreement at the corners is not
evidence of the same problem here.

## AB. The FDA manufactured monodomain, hex verification (2026-10-10)

The first run of the shared verifier (`omnidriver-verify compare`) on
cardiacFOAM's `manufacturedSolutions/monodomainPseudoECG` hex ladder, against
openCARP on a structured finite-element mesh. Runs under
`<runs>/2026-10-10/fda-compare/` (`compare/table.json`); openCARP's side is
`opencarp.md` N.

| # | command | observed | conclusion |
|---|---|---|---|
| AB1 | gate 3: the shared norm on cardiacFOAM's own Vm, u1 and u2 at cell centres and volumes at steps*dt, against `postProcessing/<d>D_<N>_cells.dat` (`compare/gate3.json`) | status `passed`; largest relative difference 4.3e-6, against a print of six significant digits (5e-6) | the shared norm and the native verifier compute the same error on the finite-volume path |
| AB2 | `compare` over the hex ladder, N = 10, 20, 40, 80: L2 of V, observed orders, least-squares order | 1D: 2.176e-4, 5.439e-5, 1.356e-5, 3.386e-6, orders 2.0, 2.0, 2.0 (2.002). 2D: 2.289e-3, 5.947e-4, 1.500e-4, 3.753e-5, orders 1.94, 1.99, 2.0 (1.978). 3D: 3.907e-3, 1.022e-3, 2.580e-4, 6.459e-5, orders 1.94, 1.99, 2.0 (1.974) | cardiacFOAM converges at second order to the manufactured solution in 1D, 2D and 3D |
| AB3 | the same on openCARP, `Hx` strip 1D, `Qd` 2D, `Hx` 3D | 1D 2.341e-4 to 3.736e-6 (orders 1.97, 2.0, 2.0); 2D 4.787e-3 to 7.812e-5; 3D 1.796e-2 to 3.082e-4 | both solvers solve the same continuous problem, to second order; the finite-element error is larger in 2D and 3D by 2.1 and 4.8 at N = 80, as the lumped Q1 against 7-point finite-volume eigenvalue error predicts (about 1.9 and 4.4) |
| AB4 | the sweep the tutorial exports, `tutorials/manufacturedSolutions/monodomainPseudoECG/setup/studies/cartesianConvergence/sweep_hex_convergence.json`, against the same file at native main (PR #54) | the native file has `dt_values` per level (0.00892857 down to 0.000140174); the agent-written commit in omniD's tutorial migration, on `omnid/tutorials-are-pointers` ("rewrite to record vocabulary", 2026-09-27), dropped them, and its message lists other dropped keys but not this. The base `controlDict` has `deltaT 0.000140174`, so every level of the exported sweep runs at the finest dt. The verifier run supplies `system/controlDict:deltaT` on each row, so AB2 is not affected | **F2, originating in omniD's tutorial migration**: a convergence sweep exported from the record runs time-step-limited at every level. The fix is to restore `dt_values` on the omniD native branch; the native branch is the owner's to push |

## AC. The time order, FDA manufactured monodomain (2026-10-10)

The temporal ladder of `fda_monodomain` (`refinement.temporal`: N = 640
fixed in 1D and 2D, dt 0.025 halved to 0.0015625), crossing `timeCouplingScheme`
with `ddtSchemes ddt(Vm)`. Every case runs through
`omnidriver sweep-run`, one case at a time, from the exported tree
`<runs>/2026-10-09/cardiacfoam-tree`. Runs, studies and scripts are under
`<runs>/2026-10-10/fda-temporal/cardiacfoam/` (`table_cf.json`,
`gate3_*.json`). openCARP's side is `opencarp.md` O.

| # | command | observed | conclusion |
|---|---|---|---|
| AC1 | the exported `temporalConvergence` study, 1D and 2D rows as shipped (godunov, `ddt(Vm) backward`, dt 0.001121075 halved three times) | L2(V) 1D 1.111e-3 to 1.155e-3, 2D 7.604e-3 to 7.675e-3: no convergence (orders −0.02, −0.00). sbdf2 on the same 1D rows: 1.157e-3 to 1.161e-3 | the study on the omniD native branch pairs `manufacturedFDAMonodomainVerifier` with the case's own anisotropic `conductivity` (0.106875 −0.0084931 …). The FDA verifier and ionic model assume the diagonal σ (Beta = −1.1 against −π²·0.106875 = −1.055), so the case solves another problem. The plateau, about 0.045·0.2·0.77/6 = 1.2e-3 in 1D, is that difference |
| AC2 | where the pairing comes from: the study at native main (PR #54), the agent-written commit in omniD's tutorial migration (on `omnid/*`, 2026-09-27), and omniD's old factory (`defaults/manufactured_monodomain_pseudo_ecg.py` before that migration) | at PR #54 the study file stated neither a verifier nor a conductivity, and the native base case pairs the anisotropic verifier with the anisotropic σ (consistent). The old factory set `VERIFICATION_MODEL_TYPE = "manufacturedFDAMonodomainVerifier"` and overrode σ only when a study gave one; that commit wrote that default into the native study file deliberately (its message: "for parity") and added no conductivity. | **F3 originates in omniD's old factory** and was carried into the native study by that commit, as F2 was: the native study at PR #54 was consistent. A consistent row is the FDA verifier with σ = diag(0.111453302, 0.121585420, 0.030396355), as `cartesianConvergence` pairs them, or the anisotropic verifier with the rotated σ. The fix is to add the diagonal FDA σ to the study rows, in the owner's native repository (nothing is prepared there). omniD's plan does not flag the pairing |
| AC3 | the same rows with the FDA σ, godunov and sbdf2 (`ddt(Vm) backward`) | godunov: 1D 5.061e-5 to 6.282e-6, order 1.00; 2D 8.184e-5 to 9.616e-6, 1.03. sbdf2 against the exact: 1D 6.48e-7, 1.24e-7, 2.12e-8, 4.65e-8; 2D rising from 2.5e-7 to 7.3e-7. sbdf2 against its own finest dt: 1D 2.00, 2.00; 2D 2.00, 2.02 | at N = 640 the spatial error (the hex ladder's N = 80 error over 64: 5.3e-8 in 1D, 5.9e-7 in 2D) sits above sbdf2's temporal error at these dt, so only the finest-dt reference shows its order: 2 |
| AC4 | the temporal matrix, godunov/sbdf2 × Euler/backward, 1D and 2D, N = 640, the FDA verifier and σ, five dt each (40 cases) | L2(V) 1D, dt 0.025 to 0.0015625, least-squares order against the exact (against the finest dt): godunov×Euler 1.472e-3 to 9.382e-5, 0.99 (0.99); godunov×backward 1.182e-3 to 7.077e-5, 1.02 (1.03); sbdf2×Euler 5.663e-4 to 2.568e-5, 1.11 (1.18), successive 1.22, 1.13, 1.07, 1.04; sbdf2×backward 3.276e-4 to 1.307e-6, 1.99 (1.97). 2D: 0.99 (0.98), 1.00 (1.00), 1.22 (1.31), successive 1.39 to 1.11, and 2.15 (1.98), its last exact order 2.58 where the spatial floor enters | **settled:** godunov is order 1 with either ddt (the Lie splitting limits); sbdf2 with `backward` is order 2, in 1D and 2D, which settles the order the catalogue records as inferred (`omnidriver.cardiacfoam.numerics`, sbdf2) for that composition; sbdf2 with `Euler` tends to 1 (successive orders falling towards it), the ddt scheme bounding the step as the catalogue's `composes` states |
| AC6 | gate 3 on every case of AC1, AC3 and AC4 (68) | all `passed`, largest relative difference 4.9e-6 | the shared norm computes the native verifier's errors on this ladder too |

Run times, serial on this machine: a 1D case about 8 s; a 2D N = 640 case
about 40 s on the temporal ladder (128 steps at most); the four 2D cases of the
native study's ladder (178 to 1427 steps) about 15 min together.

## AD. The anisotropic manufactured monodomain: hex, tets and time order (2026-10-10)

The next problem after AB and AC in simple-to-complex order: the Cartesian
exact-field ladder repeated with a rotated conductivity tensor on the same mesh. Native main has three
monodomain verifiers: the FDA one (cosines, diagonal sigma: AB, AC),
`manufacturedAnisotropicMonodomainVerifier` and
`manufacturedConormalMonodomainVerifier`. The second adds one thing to FDA, a
fully populated sigma, and keeps the boundary trivial: F = sin^2(pi x) sin^2(pi y)
sin^2(pi z) has zero gradient on every face, so the flux condition holds for
any constant tensor, and since F is no longer an eigenfunction the source
sqrt(1+t)(Beta F - div(sigma grad F)) is not zero. The conormal one adds a
periodic complex profile and a conormal wall on top of that. The problem is data,
`omnidriver.verifier.problems/anisotropic_monodomain.toml` (3D only; sigma as the
`symmetric` tensor kind; the FDA ionic model's Beta = -8.6 as a plain parameter,
because the source absorbs it). Runs, generators, probes and the decision log
are under `<runs>/2026-10-10/mms2/` (`LOG.md`). cardiacFOAM is a `git archive`
of native main at PR #54, plus omniD's `omnidriver.toml`, plus one changed
file (AD6). OpenFOAM v2412, serial, the shell `omnidriver env --plugin
cardiacfoam` prints. openCARP's side is `opencarp.md` P.

| # | command | observed | conclusion |
|---|---|---|---|
| AD1 | gate 1: `omnidriver-verify residual anisotropic_monodomain` | `passed`: the PDE and the three state residuals simplify to "0", the six faces' normal derivatives to "0", and the declared source (written from the C++'s analytic Hessian) equals the one the PDE implies. Tests with one edit each fail it: a mixed Hessian term without its factor 2, a swapped tensor entry, a source without the Beta term; a different Beta passes | the transcription is self-consistent and Beta is free, as the verifier's comment says |
| AD2 | gate 2: `tests/test_native_drift_anisotropic.py` against verbatim snippets of the reference, the verifier, `electroProperties`, the hex and tet sweeps (`tests/fixtures/cardiacfoam_anisotropic/`) | 26 tests: the data equals the C++ at PR #54, and each of 22 one-edit mutations of a snippet is reported once and by name | the problem data follows the code; the shared parts (cell model, PDE, units, wall, norm) are read through the FDA gate's own checks |
| AD3 | gate 3: the shared norm on cardiacFOAM's own Vm, u1, u2 against `postProcessing/3D_N_cells.dat`, every case run here (4 hex, 4 hex Gauss linear, 6 tet, 20 temporal) | all `passed`, largest relative difference 4.6e-6 against a print of six digits (5e-6) | the shared norm computes the native verifier's error on this problem too |
| AD5 | `omnidriver sweep-run` of the hex ladder N = 10, 20, 40, 80 (dt per level from the problem file; rotated tensor and anisotropic verifier named in the spec, the pairing F3 showed must be explicit), base-case schemes (`gradSchemes leastSquares`, `ddt backward`, `Gauss linear corrected`), then `omnidriver-verify compare` | L2(V) 1.328e-3, 3.503e-4, 8.887e-5, 2.228e-5; successive orders 1.923, 1.979, 1.996, least squares 1.967 (u1 1.952, u2 1.953; Linf 1.967). The same with `gradSchemes Gauss linear`: 1.247e-3, 3.260e-4, 8.233e-5, 2.061e-5; 1.935, 1.986, 1.998 (1.974). Linf identical in both to five digits | **cardiacFOAM converges at second order on the hex ladder with the rotated tensor**, whichever gradient reconstruction. The owner's expectation holds on hex: a fine enough mesh, the rotated sigma and the rotated solution work. The solution error has the stated order (space 2, time 1 with dt ~ h^2 gives 2) |
| AD6 | the tet route on native main: `omnidriver sweep-run` with `mesh: tet` | the `gmsh` step runs `gmsh -3 setup/studies/tetConvergence/box.geo.template ... -setnumber lc <1/N>`; native main's template has `lc = __LC__` (its own driver's placeholder), so gmsh prints "1602 errors" ("Wrong mesh element size lc = 0"), writes a 14-node box, exits 0, omniD records the step as completed, and `gmshToFoam` fails. The template at the omniD native branch (the one the FDA tet run used) is `DefineConstant[lc]`; the two files differ only in that line and the comment. The copy used here takes the branch's template. The mismatch covers every omniD tet route: all 8 tet templates on native main (`git ls-tree` at PR #54, `*.geo.template`) use `lc = __LC__;` and none uses `DefineConstant`, and five omniD records pass `-setnumber lc` (`manufactured_monodomain_pseudo_ecg`, `manufactured_bidomain`, `manufactured_eikonal_ecg`, `manufactured_bath_bidomain`, `niederer_2011`). The native commit of 2026-09-26 ("take lc via DefineConstant") was on the `omnid/*` branches only, not an ancestor of native main, when this was probed (2026-10-10); omniD switched the same day (2026-09-26). Native main's template comment names `render_tet_geo`, which exists on neither side | **finding, proven by run and by reading the trees:** omniD's tet routes and native main's templates do not meet. Owner's decision: the templates live in the native repository with `DefineConstant` (the native commit of 2026-09-26, being prepared on a native branch for the owner to merge) and native's `manufacturedSolutions` README will say how to generate the tet meshes; omniD's `-setnumber lc` records stay as they are, and omniD's tet routes fail against native main until that merge. The `gmsh` step passing on gmsh errors was an omniD gap; omniD's strict plan now refuses a `-setnumber` name the template does not declare |
| AD7 | the tet ladder N = 10, 20, 40 (4874, 37040, 289388 tets; N = 80 not run), both gradient reconstructions on byte-identical meshes | L2(V) Gauss linear 6.014e-3, 3.422e-3, 2.582e-3: orders 0.813, 0.406 (least squares 0.610; Linf 0.518, 0.488). leastSquares 2.800e-3, 7.069e-4, 1.746e-4: orders 1.986, 2.017 (2.002; Linf 1.365, 1.821) | leastSquares converges at second order on tets; Gauss linear does not converge to the manufactured solution. It did not for the FDA problem either (the FDA tet run, `<runs>/2026-10-10/fda-tet/`: L2(V) 2.265e-2, 1.320e-2, 1.119e-2 on the same meshes), so the cause is not the rotated tensor |
| AD8 | read OpenFOAM v2412 `gaussLaplacianScheme::fvmLaplacian` for a tensor gamma | Sf.gamma is split into its normal part (SfGammaSn, in the matrix) and SfGammaCorr = Sf.gamma - SfGammaSn Sn, which becomes the explicit face flux `fvc::dotInterpolate(SfGammaCorr, fvc::grad(vf))`; `fvc::grad` takes `gradSchemes`. On the orthogonal hex mesh every off-diagonal entry of sigma goes through this correction | the rotation has no key of its own: the off-diagonal entries of `conductivity` are the rotation, and the gradient scheme the correction uses is `gradSchemes` |
| AD9 | OpenFOAM's own `postProcess -func grad(Fex)` on each run mesh, Fex = the problem's F at the cell centres (zeroGradient), against the symbolic gradient of the problem's F (`probes/gradient/gradient_probe.py`), relative L2 over all cells | hex Gauss linear 6.5e-2, 1.6e-2, 4.1e-3 (order 2); hex leastSquares 9.7e-2, 2.9e-2, 9.3e-3 (interior order 2, near a wall about 1); tet Gauss linear 0.459, 0.443, 0.445 (no convergence; Linf 1.4 to 1.7); tet leastSquares 0.124, 0.059, 0.029 (order 1) | the Gauss linear gradient is not consistent on gmsh Delaunay tets, which the catalogue's own condition on `linear` ("second order where the face centre lies on the line joining the two cell centres") predicts; the explicit correction carries that error into V. **Not settled:** why leastSquares' first-order gradient leaves V at second order; the probe measures the gradient, not its effect on V |
| AD10 | the temporal matrix on the 3D problem as a cross-solver comparison with openCARP (`opencarp.md` P8, P9): godunov/sbdf2 x `ddt(Vm)` Euler/backward, N = 40, dt 0.025 halved to 0.0015625; `compare --temporal` against the exact solution, against each configuration's own finest dt, and against its dt -> 0 limit (the error fields interpolated in 1, dt, dt^2 through the three finest dt, point by point; a second interpolation through the three before them is the independent estimate) | Against the exact solution the errors reach a floor: L2(V) 1.074e-3 to 8.47e-5 (godunov x Euler), 9.59e-4 to 8.34e-5 (godunov x backward), 2.50e-4 to 9.44e-5 (sbdf2 x Euler), 2.10e-4 to 9.88e-5 (sbdf2 x backward), the last two flat from the second or third dt. The dt -> 0 limit of all four configurations is one field, L2(V) 9.93e-5 (9.930e-5 to 9.931e-5; the two estimates agree to 0.2 % in V; a wrong assumed order disagrees by half), which is the spatial error of the discretisation at N = 40; the 8.9e-5 once read as the floor was the godunov x Euler error at the finest dt, 10 % under it because the temporal error partly cancels the spatial. Against that limit, the temporal error L2(V) and its order: godunov x Euler 1.125e-3 to 7.23e-5, successive 0.98, 0.99, 0.99, 1.00 (least squares 0.991); godunov x backward 1.011e-3 to 6.36e-5, 0.99, 1.00, 1.00, 1.00 (0.998); sbdf2 x Euler 2.89e-4 to 9.3e-6, 1.42, 1.28, 1.16, 1.09 (1.233); sbdf2 x backward 2.44e-4 to 1.0e-6, 1.96, 1.98, 1.98, 1.97 (1.976). Against the finest dt (floor cancels in the difference): 0.984, 0.996, 1.349, 1.977 | **settled as a cross-solver comparison on this 3D problem:** the temporal part at N = 40 is first order for godunov with either ddt, tends to first order for sbdf2 x Euler (the Euler term dominates), and is second order for sbdf2 x backward, as the FDA 1D and 2D ladders at N = 640 (AC) found, and as the least-squares and finest-dt orders say. The reference of each order, its reference dt and the floor are in `compare/table_temporal.json` (`reference`, `reference_dt`, `spatial_floor_removed`, `converges_to_reference`, `verdict_from`): exact (floor present), finest dt 0.0015625 (floor cancelled, verdict from the extrapolated row, True), extrapolated (floor removed, True). The finest successive order of sbdf2 x backward moves from 1.97 to 1.81 when the limit is taken from the three coarser dt instead, because its temporal error at the finest dt (1e-6) is a hundredth of the limit: the first three orders are not sensitive to that. Whether the explicit tangential correction degrades the time order is answered by the sbdf2 x backward rows: it does not, over this window |

Stated against observed (the ladder has dt ~ h^2):

| configuration | stated | observed |
|---|---|---|
| hex, `Gauss linear corrected`, leastSquares or Gauss linear gradient, backward, godunov | space 2 (catalogue: `Gauss`, `linear`, `corrected`, `leastSquares` each 2); time min(backward 2, godunov 1) = 1; so 2 in h | 1.967 or 1.974 |
| tet, leastSquares | the same | 2.002 |
| tet, Gauss linear | the same, with the stated condition on `linear` | 0.610: the condition is not met |
| godunov x Euler, x backward | time 1 | 0.984, 0.996 against the finest dt; 0.991, 0.998 against the limit |
| sbdf2 x backward | time 2 (inferred, AC) | 1.977 against the finest dt, 1.976 against the dt -> 0 limit; the exact-solution error sits on the spatial floor |
| sbdf2 x Euler | time 1 (bounded by Euler) | 1.349 against the finest dt, 1.233 against the limit, successive 1.42 falling to 1.09 |

Run times, serial, while another job used the machine: hex N = 10 about 4 s, N = 80 971 s; the
tet ladder 575 s; a temporal case about 15 s. The `gmsh` template mismatch (AD6) closes when the owner merges the native `DefineConstant` templates; until then omniD's tet routes fail against native main. The
undeclared-`-setnumber` check, and the verifier's own performance fixes (`nodal_control_volumes` was
quadratic in the number of elements; `exact_values` evaluated every field of the problem per point),
are omniD's, on `feat/verifier-anisotropic`.

## AE. The FDA manufactured monodomain, tet verification (2026-10-10)

The second step after AB: the same problem on the tetrahedral ladder
(`refinement.tet`: 3D, gmsh `lc = 1/N`, N = 10, 20, 40, dt and steps as hex),
cardiacFOAM's native tet route against openCARP on the same meshes
(`opencarp.md` Q). Runs under `<runs>/2026-10-10/fda-tet/`
(`compare/table.json`). OpenFOAM v2412, serial.

| # | command | observed | conclusion |
|---|---|---|---|
| AE1 | the native `tetConvergence/sweep_tet_generic.json` (exported tree, and native main at PR #54 via `git show`) | 16 rows: {Gauss linear, leastSquares} × {FDA verifier with diagonal σ (the problem's), anisotropic verifier with rotated σ} × N 10-80; 3D only; per-level `deltaT` kept (the hex study's F2 loss, AB4, did not reach the tet studies); the base case's `fvSchemes` already sets `gradSchemes leastSquares` and the study's overlay equals it; `fvSolution` `nNonOrthogonalCorrectors 1` | the first eight rows are the FDA problem; `make_specs.py` slices them unchanged, no study of our own needed |
| AE2 | `omnidriver sweep-run` over those rows, N = 10, 20, 40 | `ok`, 272 s for six cases; solve 4, 7, 89 s (Gauss linear) and 4, 7, 96 s (leastSquares); 4874, 37 040, 289 388 cells; checkMesh non-orthogonality max 62-69° (average 21°), skewness max 0.71-0.90, `Mesh OK` | gmsh 4.15.2 gives the template's stated counts; the mesh is identical for both schemes (same sha) |
| AE3 | N = 80 (2 278 889 cells) | about 11 GB per case. Two at once swapped; leastSquares alone ran at 2.6 s per step and was stopped at t = 0.1155 of 0.2 by the owner's decision (N = 40 is enough) | not run to the end. Expect about 65 min serial per scheme on this machine |
| AE4 | gate 3 on tets: the shared norm on Vm, u1, u2 at cell centres and `writeCellVolumes` volumes at steps*dt, against `postProcessing/3D_<n>_cells.dat` (`cardiacfoam/gate3_small.json`) | `passed` on all six; largest relative difference 3.8e-6 (< 5e-6 print) | the shared norm reproduces the native verifier on unstructured cells too. The native file is named by its own N = round(cells^(1/3)) = 17, 33, 66 and prints dx = 1/that, not the ladder's lc |
| AE5 | `compare`, L2 of V | Gauss linear: 2.265e-2, 1.320e-2, 1.119e-2, orders 0.78, 0.24. leastSquares: 1.084e-2, 2.838e-3, 6.816e-4, orders 1.93, 2.06 (least squares 2.00); Linf orders 1.60, 1.41 | **with `Gauss linear` the error stagnates on tets**; with `leastSquares` (the native default) it converges at second order in L2, lower in Linf |

**Stated against observed.** The catalogue states 2 for every spatial entry,
with conditions: `linear` only where the face centre lies on the line
joining the cell centres, `corrected` the order the non-orthogonal correction
restores. Neither holds on these tets (skewness to 0.90).

**Isolating the term** (`<runs>/2026-10-10/fda-tet-review/`: the Gauss linear
cases' `system` and `constant` copied and one entry changed, run serial at
N = 10 and 20, FDA verifier; the baseline reproduces the table to every digit,
so the stagnation is not an evaluation artefact). L2 of V, N = 10 to 20:

| variant | L2 N=10 | L2 N=20 | order |
|---|---|---|---|
| baseline: `gradSchemes default Gauss linear`, `snGradSchemes corrected`, `nNonOrthogonalCorrectors 1` | 2.265e-2 | 1.320e-2 | 0.78 |
| `nNonOrthogonalCorrectors 0` | 2.263e-2 | 1.321e-2 | 0.78 |
| `nNonOrthogonalCorrectors 3` | 2.265e-2 | 1.320e-2 | 0.78 |
| `uncorrected` snGrad and laplacian | 3.70e-2 | 2.04e-2 | 0.86 |
| `Gauss skewCorrected linear` | 1.391e-2 | 4.46e-3 | 1.64 |
| `Gauss pointLinear` | 1.657e-2 | 5.29e-3 | 1.65 |
| `iterativeGauss linear 5` | 1.342e-2 | 4.22e-3 | 1.67 |
| default `Gauss linear` with `grad(Vm) leastSquares` only | 1.084e-2 | 2.84e-3 | 1.93 (identical to `leastSquares`) |
| default `bogusScheme` with `grad(Vm) Gauss linear` | runs, identical to the baseline | | 0.78 |
| `leastSquares` default | 1.084e-2 | 2.84e-3 | 1.93 |

The corrector count does nothing, and dropping the correction makes it worse.
The cause is the cell gradient. The Gauss linear gradient is inconsistent on
skewed tets (it is not first-order consistent there), and it feeds both
uses of a gradient in this solver: the non-orthogonal correction of `snGrad`,
and the cross-diffusion term of the anisotropic conductivity.
`gaussLaplacianScheme<scalar,tensor>::fvmLaplacian`, which a `surfaceTensorField`
conductivity selects, adds `gammaSnGradCorr` of the tangential flux
whatever `snGradSchemes` says, so `uncorrected` does not remove it; with
sigma = (0.111, 0.122, 0.030) it is non-zero everywhere. `grad(Vm)` is the only
gradient requested (the bogus default runs unused; `grad(Vm.component(0))` of a
scalar is the same field), so changing that one entry changes the answer
completely. The skew-corrected gradients recover order about 1.65, shown only
at N = 10 to 20. `leastSquares` is exact for a linear field on an interior
stencil, not in boundary cells, whose stencil is one-sided: second order there
is observed, not guaranteed. None of this is against the owner's default: the
base case and the `tetConvergence` overlay use `leastSquares`; `Gauss linear` is
a deliberate variant of the sweep.

**The mesh size.** `lc` is the ladder's label and the order fit in the table
above uses 1/N. The mean edge of the gmsh meshes is 1.27/N, 1.31/N, 1.34/N
(it grows with N), so the verifier's fit on an unstructured mesh takes a
measured size when supplied (`comparison_table`, a `mesh_size` on every level).
Against the mean edge, orders N = 10 to 20 and 20 to 40: Gauss linear
0.82, 0.25 (0.78, 0.24 under lc); leastSquares 2.05, 2.12 (1.93, 2.06);
openCARP P1 1.66, 2.01 (1.57, 1.95). No conclusion changes; part of
openCARP's 1.57 is the definition of `lc`. The mean edge at N = 80 was not
measured.

**Provenance of the tet study.** The runs executed native
`omnid/tutorials-are-pointers` of 2026-10-08 (a template with
`DefineConstant[ lc ]`, mesh size set by `gmsh -setnumber lc <1/N>`; the
template change is the commit of 2026-09-26). The problem's `native.cardiacfoam.commit`
(native main at PR #54) holds a template with an `__LC__` placeholder rendered by a
`render_tet_geo` helper that exists in no native main, and a sweep file of
another layout. The drift gate therefore reads the tet template and sweep at
`tet_study_commit`, a field of the problem data, set to that tree: one place
names the tree that ran, and the gate follows it. The rest of the problem is
read at `commit`. The gate checks the template's code (`lc` is a
`DefineConstant` that `MeshSizeMin` and `MeshSizeMax` take), not its comment;
that lc = 1/N is the study README's stated rule, supplied by the runner, and
the meshes' cell counts (4874 and 37 040 at N = 10 and 20) are what the
template states for it.

Time: `godunov` is first order, and dt ~ h² keeps that O(h²). Against openCARP
on the same mesh there are two readings. Per mesh, cardiacFOAM with leastSquares
has a lower error at every level: 2.6 times lower at N = 40, with about 5.6
times the unknowns (289 388 cells against 51 853 nodes). Per unknown, openCARP
is about 1.2 times better (its N = 40 error scaled to cardiacFOAM's unknowns by
unknowns^(-2/3) is about 5.6e-4 against 6.8e-4). The discrete L2 norms differ
near the boundary (finite-volume centroids against finite-element nodes with
lumped volumes, where boundary nodes carry about 32 % of the weight at
N = 10), so the coarse-level ratios are rough.

## AF. Where a record run is not the native default run

The records follow
#59's Allruns: N, the time step, `writeInterval` and the 1D-3D graph are
derived as `Allrun -N`/`-endTime` derive them. Measured byte-identical to
the native run: pseudo-ECG 3D, bidomain 3D and bathBidomain 3D at N = 10,
and monodomain1D3D at N = 10. They differ here:
- eikonalECG 3D reports all 161 electrodes unless a study names the
  `electrodes five` axis, where the Allrun's default `-electrodes five`
  keeps 5 (the activation time is identical); `-errorField` is only the
  `tet-errorLocalisation` route, while the Allrun also takes it on hex;
- gmsh's `seed` (bath and eikonalECG `-seed`) is no axis; a tet study at
  1D or 2D, or naming `numberCells`, is not refused, though the Allrun
  refuses `-mesh tet` below 3D;
- the four pseudo-ECG studies restate the conductivity, the verifier and
  `anisotropic` as keys where the `field` axis says it in one word; moving
  them to the axis is a native edit;
- `niederer2011Eikonal` cannot write the tissue tensor's template: the
  `Allrun` writes `0/Conductivity` (zero-gradient walls) before
  `setExprFields` fills it, and no record step writes a file. Run on cardiacFOAM
  main it stops at `setConductivity` with "Field 'Conductivity' seems to be
  missing. Use 'create'" (`create` would give `calculated` walls, not the
  template's). `omnidriver check` on main: C6, C7, C8 and C11 fail; on a copy
  with the template added and the step also consuming it, 12 pass and C13 and
  C14 are `not_applicable`. The step produces the file, so staging drops a
  template the case commits; once cardiacFOAM commits it, `setConductivity`
  must consume it as well;
- the electromechanical cases
  (`monodomainTotalLagrangianEM`, `springSupportedSlab`, `electroMechHeart`),
  `idealizedHeart/pathos/conductionBlock` and `idealizedTorso bath` have no
  record. EM needs per-region documents: `solve_step` reads
  `constant/electroProperties`;
- the four `sphericalShell` records (`manufacturedBidomainShell`, `manufacturedMonodomainShell`,
  `manufacturedBathBidomainShell`, `manufacturedEikonalShell`) name the `Allrun`'s options as axes, the one-key
  options too (`dt`, `endTime`, `phiTolerance`, `interface`, ...). Measured byte-identical to the `Allrun`
  (summary file and every field of the final time, serial): each case on hex at N = 8 and on tet at N = 6; the
  bidomain with `-wallGradient stock -endTime 0.1 -phiTolerance 1e-6` and with `-dt`; the monodomain with `-ecg`;
  the bath with `-outer grounded -parameterSet alternate -trace global -predictorCorrector no -outerCorrectors 2`;
  the eikonal with `-iterations -exactStart -c0 -relaxation -pinnedRadius`, `-eigenvalues -fibreAngles` and `-ecg`
  with either template. A parallel run differs from the
  `Allrun`'s by at most 7e-14 relative, as the bidomain `Allrun` differs from its own rerun by 9e-15. The eikonal
  with `-formulation explicit -relaxation none -c0 2 -wallGradient stock -exactStart` stops in a floating-point trap
  in the `Allrun` and in the record alike. `-electrodes file` is no axis: it only adds ECG output sites, and a study
  names each extra electrode as a key `ecgDomains.ECG.electrodePositions.<name>`. They differ here:
  - the `Allrun` writes `-N` twice, to `local/mesh` and to `local/verification`, whose `N` the verifier names
    `postProcessing/3D_<hex|tet>_<N>_cells.dat` after. The records derive the verifier's `N` from the one `N` a
    study states, so a tet study that names `numberCells` is not refused: gmsh meshes at the default `N = 12`, while
    the verifier's `N` and the time step follow `numberCells`;
  - `monodomain/sphericalShell/system/controlDict` holds `deltaT 0.00620079`, not the `0.2/33` the `Allrun` writes
    to `local/time` for its default `N = 12`: its 32 steps end at 0.198425, not at `endTime`. A monodomain shell
    study that names neither N nor endTime takes the case's own step; naming `numberCells 12` gives the `Allrun`'s;
  - `-ecg` makes the case variable `_ecgDomains` the block `ecgDomains` through `local/ecg`. The key validator has
    no entry for that block, so the `ecg` axis writes each entry of the variable as a key under `ecgDomains`;
  - a boolean a record writes is `yes` or `no`, where the `Allrun` writes `true` or `false`: the eikonal summary
    header echoes `eikonalAdvectionDiffusionApproach` as written, and under
    `-formulation explicit -wallGradient stock` that line is the only difference between the two runs;
  - `-outer grounded` writes the parameter set's `c0` (0.1 or -0.05) as the ground value, which the verifier does not
    check and the record restates from the `Allrun`;
  - the `Allrun` stops when `log.gmsh` holds `Error` or `log.checkMesh` holds `Failed n mesh checks`; the steps stop
    only on a non-zero exit.
- `monodomain/coupled1D3DShell` and `eikonal/coupled1D3DSphere` write
  `constant/purkinjeGraph` with an `awk` or a heredoc in the `Allrun`, from
  `-N`, `-graphY` and `-graphY2` (the shell) and from `-PeL` (the sphere's one
  edge, `Tk` times 3.33). No record step or patch can create it: `awk` is no
  authorised command, and a patch edits a document the case holds. The records
  have no `graphY` or `graphY2` axis, and a run reads the graph the case folder
  holds, so a clean tree stops in `cardiacFoam`; a sphere study with
  `seedProfile exact`, or `axes` other than 1 1 1, needs no graph. A study
  that sets `numberCells` or `PeL` does not move the graph's edge length.
- the sphere's `-relaxation` has no axis: `relaxationFactors` is a block the
  `Allrun` adds to `system/fvSolution`, which the OpenFOAM layer does not
  catalogue, and the case writer only sets keys a document holds. A sphere run
  has no equation relaxation, where the `Allrun` runs 0.7.
- both dictionaries lack what their `Allrun` writes into `local/` whatever its
  options: the shell's `reference continuum` (its verifier refuses the default
  on a shell field), the sphere's whole verifier problem and the junction of
  its default `seedProfile front`. The records derive them, so `describe`
  proposes changes to the untouched case (check C2 reports it); the sphere's
  defaults are the `Allrun`'s (`PeL` 46, `ballRatio` 0.25, `front`), where the
  shell's other values stay the case's own: `numberCells` 12 (`Allrun`: 10),
  `endTime` 0.2 (0.1), `coupling` unidirectional (bidirectional).
- neither record restates the `Allrun`'s refusal of a failed `checkMesh` (nor,
  for the shell, of a gmsh error): the steps run, and a failure is theirs;
- the idealized-heart records (`electroHeart{Monodomain,Eikonal,Hybrid}`,
  `ionicPathology{Ischemia,Brugada}`) never run `prepareHeartMesh`: the
  `heartMesh` input takes the mesh and fields it wrote under
  `idealizedHeart/mesh`, so a clean checkout is refused by name until a native
  `prepareHeartMesh` (or any heart `Allrun`) has run, or `--input
  heartMesh=<dir>` supplies them. Nothing checks that the prepared mesh is
  current with `heartTorso` (the script's `.heartMesh.stamp`);
- `purkinjeTree pig` stages both graphs under their own names and sets
  `graphFile purkinjeGraphPig`, where the `Allrun` copies the pig graph onto
  `constant/purkinjeGraph`; the graph read is the same;
- `idealizedTorso` writes `gradSchemes` and `laplacianSchemes` of
  `system/fvSchemes` whole (the case's entries and the option's) where the
  `Allrun` fills them through `#include "<case>/local/..."`; the comments in
  those two blocks go. Its `postProcess` leaves
  `postProcessing/myocardiumVmMin/<time>/volFieldValue.dat` where the
  `Allrun` moves it to `postProcessing/myocardiumVmMin.dat`, the path the
  regression reference reads.

## AG. Native run mechanics an omniD plan cannot see

- The manufactured `Allrun`s write `local/` (mesh size, time step, field,
  verifier) from their options when they run, and the case dictionaries
  include it. A `document:key` patch to a key the `Allrun` rewrites from an
  option has no effect, and a bad option value is refused by the `Allrun`
  itself (exit 2 with its usage), not by the plan. The plan carries the info
  note `entrypoint_options_unplanned`.
- Whether an `Allrun` runs in parallel is its own option, `parallel`, passed
  after `--`: `--parallel 6 -- parallel ...` runs on six ranks, and
  `--parallel 6` without `parallel` records six ranks for an `Allrun` that runs
  serial. The gradient scheme is also an `Allrun` option (`-gradient`), written
  into `local/`, so a patch of `gradSchemes` has no effect.
- OpenFOAM's `runApplication` skips any application whose
  `log.<application>` exists. A rerun inside an already-run staged case
  repeats nothing until that log is deleted; rerun `--case`, which restages.
- The per-ODE stability limit on `deltaT` is the anchor for numerical
  control: around `1e-6` s for biophysical (Hodgkin-Huxley-style) ionic models
  and around `2e-5` s for phenomenological ones.

### Making a build omniD uses

The same holds for cond2cardiacFOAM. One build folder per source state, each
with the environment file that selects it:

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
`matchesRepository: true`. Building every branch into one shared folder
overwrites one build with another, library by library; a folder per source
state keeps each build whole and its record true.

## AH. The checks against cardiacFOAM `development` after #134 (2026-12-21)

Each probe planned `--strict` against a `git archive` of cardiacFOAM
`development` at `7c6e50c39`, with OpenFOAM v2412 sourced so that `FOAM_SRC`
is supplied; the broken cases are copies of `singleCell` run as `--case`.

| # | probe | observed | conclusion |
|---|---|---|---|
| AH1 | every record, before the change | 7 `ok`, 5 wait on the heart mesh, 20 refused for a flat `solver` | #134 moved every cell model's integration into one `ODESolver` block |
| AH2 | the selection-table scan | `myocardiumModel` and `electroModel` absent | both are registered with `addNamedToRunTimeSelectionTable`, whose last argument is the name |
| AH3 | `catalog --unread` | `batchedIntegrator` read | its only reads are `found()` tests that raise an error; the scan now marks such a read as a refusal |
| AH4 | `ODESolver { solver RL1; }` on a batched model | refused as not in OpenFOAM's `ODESolver` table | the table check now also accepts the values the solver adds to a table (`euler`, `RL1`, `RL2`) |
| AH5 | `batchedIntegrator rushLarsen;` in `ionicProperties` | a warning that OpenFOAM ignores unknown keys | `cellIntegrationPlan::settings` stops the run on it; a case key the C++ names only to refuse is now an error |
| AH6 | `tissue endocardialCells` with `Stewart` (two cable conformance studies) | planned `ok` | `ionicSelector::selectTissue` accepts only `supportedTissueTypes()`, `myocyte` for eight of the twelve models, on v0.1 too; the tissue check now uses those |
| AH7 | `maxSteps` with `RL1`; `RKF46`; a flat `solver` | each refused, naming the key and the rule | — |
| AH8 | every record, after the change | 27 `ok`, 5 wait on the heart mesh; `uncatalogued`, `unread` and `disagreement` are 0 | — |
| AH9 | every one of the 46 case folders as `--case` | 36 `ok`; the 6 `configurationChecks/base` folders have no `Allrun` of their own; the three `idealizedTorso` cases refused for a missing `<case>/local/` include, first spelled `system/<case>/local` | one include reader ignored `<case>`; and the torso cases `#include` what their `Allrun` writes into `local/`, which the plugin declares generated, so such a file is now absent until the run, as an `#includeIfPresent` one is. `coupled1D3DSphere` keeps keys its `Allrun` writes, and is planned through its record |
| AH10 | `VmGlobal` sampled in `torsoDefibrillation` | warned as a field the model does not expose | `extracellularPotentialDomain` registers it on the whole mesh |

Not judged by a plan: a fixed-step method on a scalar model (the C++ stops at
set-up, "Fixed-step methods require a batched model"), and an `ODESolver`
block inside one `ionicModels` block, which `compositeIonicModel` reads.
