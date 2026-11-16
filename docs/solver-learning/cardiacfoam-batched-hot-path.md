# cardiacFOAM's batched ionic models: the per-cell hot path overruns its support buffer

**Method:** [`method.md`](method.md). **Build:** the `cardiacfoam-main-v2412`
build that `docs/superpowers/ROADMAP.md` records. **Source read:** native `main`
at PR #71 (2026-11-07); the defect is the same there as in the build.
**Machine:** macOS arm64, the owner's workstation. **Date:** 2026-11-16.

## How it was found

The native study `singleCell/setup/sweep_ionic_model_tissue.json` has some rows
that pass omniD's plan and still crash the solver. Those rows run
`CourtemanchecompactBatched` and `PerisYaguecompactBatched`, with the case's
export cut to `(Vm)`. `cardiacFoam` exits with signal 6 and no message, right
after `Selecting ODE solver RKF45`. The same rows with the non-batched models
run to completion.

## Probes

| # | probe | observed | conclusion |
|---|---|---|---|
| H1 | the failing case, run directly | `Abort trap: 6`; the log ends at `Selecting ODE solver RKF45`, and its stack trace is empty | reproducible outside omniD |
| H2 | `lldb` backtrace at the abort | `abort` ← `malloc_zone_error` / `free_list_checksum_botch` ← `operator new` ← `LandNiedererTWorld::derivatives` | heap corruption. An earlier call wrote out of bounds, and `malloc` noticed later |
| H3 | the batched model with the active-tension model removed, and with NashPanfilov, LandNiedererTWorldBatched and LandNiederer | aborts in every case | the active-tension model is not the cause |
| H4 | the batched models with no active tension, each with a tissue it supports | TNNP, TWorld, AlievPanfilov and BuenoOrovio run. Courtemanche, PerisYague, Gaur and Grandi abort | the failure belongs to some batched ionic models only |
| H5 | H3's case under `DYLD_INSERT_LIBRARIES=/usr/lib/libgmalloc.dylib` | `EXC_BAD_ACCESS` in `CourtemanchecomputeVariables`, called from `BatchedKernelExecutor` ← `batchedIonicModel::solveODEImpl<CourtemanchecompactBatched>` | caught at the first bad write |
| H6 | a breakpoint on `CourtemanchecomputeVariables`: `malloc_size` of each pointer argument, then continue to the fault | CONSTANTS 400 B, RATES 176 B, STATES 176 B, **ALGEBRAIC 256 B**. The fault address is 0x130 = 304 B past the ALGEBRAIC pointer | it writes `ALGEBRAIC[38]` into a 31-double buffer (248 B, rounded to 256). Courtemanche has `NUM_ALGEBRAIC` = 42 and `NUM_COURTEMANCHE_BATCH_SUPPORT` = 31 |
| H7 | plain vs batched AlievPanfilov, myocyte, no active tension; TNNP epicardial as a reference | max \|Vm diff\| 0.15 for AlievPanfilov and 0.07 for TNNP over 1999 samples | no visible effect for AlievPanfilov in this single-cell trace. That does not show it is correct (see below) |

## Cause

The batched executor evaluates each cell through
`batchedIonicModel::evaluateHotPathStateForCell`, which calls the per-cell
virtual `evaluateHotPathState(cellI, modelTime, stateValues, rateValues,
supportValues)`. The base class's default for that per-cell overload, in
`src/ionicModels/ionicModel/batchedIonicModel.H`, is:

```cpp
evaluateState(cellI, modelTime, stateValues, rateValues, supportValues);
```

It passes the compact support buffer, which holds `nHotPathSupport_` entries,
in the place of the algebraic array. The model's `computeVariables` then
writes all `NUM_ALGEBRAIC` entries into it.

Each model's own 4-argument `evaluateHotPathState` does this correctly. It
allocates `scalarField algebraics(NUM_ALGEBRAIC)`, calls `evaluateState` with
that array, and projects the result into the support buffer. But only a model
that also overrides the per-cell overload reaches its own version:

| batched model | overrides the per-cell overload | `NUM_ALGEBRAIC` vs support | result |
|---|---|---|---|
| TNNP, TWorld, BuenoOrovio | yes | — | correct |
| Courtemanche, PerisYague, Gaur, Grandi | no | larger | heap overrun; abort |
| AlievPanfilov | no | smaller | no overrun. The support slots hold algebraic values instead of the model's projections, so its Rush-Larsen and current reads from support are not what its hot path defines |

The default breaks the pattern its siblings follow. In the same class,
`rushLarsenParametersFromHotPathSupport(cellI, …)` and
`ionicCurrentFromHotPathSupport(cellI, …)` both ignore `cellI` and delegate to
the model's non-cell hot-path overload.

## The fix (drafted, not built)

Make the per-cell default delegate the same way. The patch applies cleanly to
native `main` (`git apply --check`):

```diff
--- a/src/ionicModels/ionicModel/batchedIonicModel.H
+++ b/src/ionicModels/ionicModel/batchedIonicModel.H
@@ -832,9 +832,9 @@
             scalarUList& supportValues
         ) const
         {
-            evaluateState
+            (void)cellI;
+            evaluateHotPathState
             (
-                cellI,
                 modelTime,
                 stateValues,
                 rateValues,
```

**Not verified yet:**
- The patch has not been compiled or run. Doing either means rebuilding into
  `~/OpenFOAM`, which waits for the owner.
- After a rebuild, H4's eight runs and H6's guard-malloc run should be
  repeated: the four aborting models should run, and guard malloc should report
  nothing.
- The batched and plain traces should then agree as closely as TNNP's do (H7),
  for Courtemanche, PerisYague, Gaur, Grandi and AlievPanfilov.

## What omniD can and cannot do here

- **Not a configuration error.** The case is valid, so omniD's plan correctly
  passes these rows. No catalogue relation can describe a memory overrun.
- **Rows of `sweep_ionic_model_tissue.json` it affects:**
  - `CourtemanchecompactBatched` myocyte and `PerisYaguecompactBatched`
    myocyte. These also export the misspelled `cai` (it should be
    `calcium_Cai`), which the plan now refuses.
  - `GaurcompactBatched` myocyte and `GrandicompactBatched` myocyte. These pass
    the plan and abort in the solver.
- The study's other failing rows are configuration errors, and the plan now
  refuses them before the run:
  - 8 calcium-less rows (AlievPanfilov, BuenoOrovio, plain and batched) export
    `cai` under `LandNiedererTWorld`, which needs Cai;
  - 2 plain rows (Courtemanche, PerisYague) export `cai` instead of
    `calcium_Cai`.
