# omnidriver: where it stands

What is true now and what is open. Evidence about a solver is in
`docs/solver-learning/`; designs are in `specs/`, work in progress in `plans/`.

## State

| repository | follows | open |
|---|---|---|
| omniD (`svcHeidi/omniD`) | `main`, the only long-lived branch | — |
| cardiacFOAM (`solids4foam/cardiacFoam`) | `main`; all 18 records plan `ok` | v0.1 not tagged |
| cond2cardiacFOAM (`svcHeidi/cond2cardiacFOAM`) | `main`; 9 utilities, all 3 records plan `ok` | — |
| openCARP | v18.1 | — |
| TorchCor | 1.0.6, run through its repository's `scripts/run_case.py` | — |
| cardiac-mms (`svcHeidi/cardiac-mms`) | `v1`, the verifier's mathematics | — |

## For the owner to decide

1. **Tag cardiacFOAM v0.1**, so omniD can name a release.
2. **Which cardiacFOAM tutorials get a record.** 16 of the 31 cases with an
   `Allrun` have none, and one sweep entry names a record omniD lacks
   (`niederer2011Bidomain`). The decisions are in
   `plans/2026-12-02-cardiacfoam-tutorial-alignment.md` §3.
3. **Electromechanics** is parked: it needs per-region documents
   (`constant/<region>/`), which validation does not address.
4. **Units across solvers.** Each axis takes its solver's unit. Open: SI
   across solvers, and the electrode seam (cardiacFOAM reads metres,
   cond2cardiacFOAM's `electrode_positions.py` converts nothing).
5. **`omnidriver build`** writes settings no native case states, and only
   cardiacFOAM has a builder: build from the closest native case, or retire it.
6. **Native findings** wait on the owner, each with its evidence:
   - the conduction graph's unchecked `pvjResistances` length and
     `rootStimulus.node` range (`cardiacfoam-conduction-graph.md`, "Needs owner
     confirmation");
   - the PVJ coupling's open items: parallel restart, `pvjRadius`, the
     stimulus window, iterated bidirectional coupling
     (`cardiacfoam-pvj-coupling.md`);
   - batched ionic models overrunning their support buffer
     (`cardiacfoam-batched-hot-path.md`);
   - `gradSchemes Gauss linear` not converging on gmsh tets, and openCARP's
     Line-element and RK4 defects (`cardiacfoam.md` AB, `opencarp.md` N);
   - PIMPLE running every iteration before the stimulus fires
     (`cardiacfoam.md`);
   - TorchCor's F2-F4 and F6-F8 (`torchcor.md`).
7. **The licence.** There is no `LICENSE`.

## omniD work, unblocked

- **Records against the native `Allrun`.** A record restates its native
  script's commands, and nothing compares them. The known differences are in
  `cardiacfoam.md` AF.
- **Active-tension constants** that the selected model lacks are ignored by the
  solver and not refused by the plan.
- **Study values on a single `plan`/`run`**: today one change needs a sweep
  spec.
- **`build-record` after an incremental build** leaves a relinked product at
  its old digest, so plans warn `stale_build`.
- **The scanner** misses a `found()`-guarded one-of (`stimulusIO.C`), and the
  merged fvSchemes interpolation tables pass `Gauss upwind` in `gradSchemes`.
- **The lead-field records** do not restate the box Allrun's `-snGrad`,
  `-dt`, `-endTime` and `-solveTolerance` (a study sets those keys), nor the
  shell's `-solution` and `-interface`; a parallel run ends with
  `reconstructPar`, which the Allrun does not run.
- **The case writer adds no key the case lacks**, so an axis that needs one
  (the layered verifier's `layerInterfaces`) writes its block whole.
- **Refusals that name no code** still report `unclassified`.
- **A step whose binary cannot load its libraries** fails with no named reason.
- **Small defects, fixed when met:** a study's dimensioned `chi` is refused as
  "must be a number" though the C++ reads a `dimensionedScalar`; the
  `configurationChecks` variant `monodomainVerificationNone` is refused when
  checked without the C++ mapping; openCARP's conformance offset unit resolves
  only with `--benchmarks`.
- **Native post-processing helpers** (`postprocessing.style`,
  `plotting_common`, `table_writer`) serve only cardiacFOAM's native scripts:
  they belong in its `applications/scripts`.
- **Output that says one thing twice:** a plan serves `plugin_diagnostics`
  again inside `run_document.validation.diagnostics`; cardiacFOAM's
  prePacing `regions.<region_name>.*` and `activeTensionTemplates.*` entries
  copy the root and `personalizedTemplates.*` entries instead of being derived
  from them; the ionic catalogue's `states`/`algebraic`/`constants` lists
  restate the C++ `io*Names()` accessors (drift-gated, not derived).
- **The native README in `describe --entry`** (`case_documentation`) is served
  verbatim, up to 12 kB a record; an agent that also opens it reads it twice.

## Measured before it is built

The agent harness (`packages/omnidriver-agents`) measures agents with and
without omniD. A field an agent would read is added only where agents measurably
fail without it.
