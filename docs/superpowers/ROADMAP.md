# omnidriver: where it stands

What is true now and what is open. Evidence about a solver is in
`docs/solver-learning/`; designs are in `specs/`, work in progress in `plans/`.

## State

| repository | follows | open |
|---|---|---|
| omniD (`svcHeidi/omniD`) | `main` plans the solvers' releases; `development` follows cardiacFOAM `development` and merges into `main` when cardiacFOAM releases | — |
| cardiacFOAM (`solids4foam/cardiacFoam`) | `main` (v0.1): 27 of 32 records plan `ok`, the 5 heart records wait on its generated mesh. `development`: per-topic dictionaries (#117), on which every record is refused by its signature | `plans/2026-12-16-cardiacfoam-per-topic-dictionaries.md` |
| cond2cardiacFOAM (`svcHeidi/cond2cardiacFOAM`) | `main` (v0.9.0); 9 utilities, all 3 records plan `ok` | — |
| fiberFOAM (`svcHeidi/fiberFoam`) | v1.0 | no `omnidriver.toml` and no plugin |
| openCARP | v18.1 | — |
| TorchCor | 1.0.6, run through its repository's `scripts/run_case.py` | — |
| cardiac-mms (`svcHeidi/cardiac-mms`) | `v1`, the verifier's mathematics | — |

## For the owner to decide

1. **Native changes some records need.** Five tutorials have no record and
   eight records cannot run from a clean checkout (the heart mesh is
   generated, two Purkinje graphs and a field template are written by the
   `Allrun`): each is a small cardiacFOAM change, listed in
   `plans/2026-12-02-cardiacfoam-tutorial-alignment.md`.
2. **Electromechanics** is parked: it needs per-region documents
   (`constant/<region>/`), which validation does not address.
3. **Units across solvers.** Each axis takes its solver's unit. Open: SI
   across solvers, and the electrode seam (cardiacFOAM reads metres,
   cond2cardiacFOAM's `electrode_positions.py` converts nothing).
4. **Native findings** wait on the owner, each with its evidence:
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
5. **The licence.** There is no `LICENSE`.
6. **Fixtures or a supplied checkout.** cardiacFOAM's test fixtures are
   copies of its dictionaries and go stale with each layout change; tests could
   instead read a supplied checkout, as the verifier reads cardiac-mms.
7. **The first isolated agent batch**
   (`specs/2026-12-22-agent-trial-isolation.md`) waits on: the trials folder's
   own changes ("Outside this repository"), the owner's review of the tree
   patch, and a first `omnidriver-agents probe` run on the trial machine.

## omniD work, unblocked

- **cardiacFOAM's per-topic dictionaries**, on omniD `development`:
  `plans/2026-12-16-cardiacfoam-per-topic-dictionaries.md`.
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
- **The ionic catalogue's `states`/`algebraic`/`constants` lists** restate
  the C++ `io*Names()` accessors (drift-gated, not derived).
- **Agent harness limits:** the agent interpreter's readability in the sandbox
  is not checked before a trial; the probe's trial also runs the task's oracle;
  shown directories are not searched for omniD; other processes' arguments are
  readable in the sandbox, so an agent can see the harness's command line; a
  solver omniD starts is logged only when the environment omniD loads keeps
  the shims first on `PATH`, so `launches` neither counts all of omniD's
  launches nor only the agent's own.

## Measured before it is built

The agent harness (`packages/omnidriver-agents`) measures agents with and
without omniD. A field an agent would read is added only where agents measurably
fail without it.
