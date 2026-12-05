# cardiacFOAM tutorial alignment: what omniD has to do

**Status:** nothing is done; the owner discusses it first. One record is broken today. The rest is a gap list and four decisions.

cardiacFOAM PR #88 turned `tutorials/benchmarks/NiedererEtAl2011verification/` into three sibling tutorials: `monodomain/` (the former root, moved unchanged), `bidomain/` (unchanged) and `eikonal/` (new). This plan lists what that breaks in omniD, what omniD never covered, and what only the owner can decide. It compares three things: every record's native case path against cardiacFOAM `main`, every sweep spec's `entry` against the records, and every tutorial that has an `Allrun` against the records.

## 1. The one break: `niederer2011`

`plan --strict --entry niederer2011` fails on cardiacFOAM `main`: the record points at `benchmarks/NiedererEtAl2011verification`, which no longer holds a case. All 12 other record paths exist.

| where | change |
|---|---|
| `packages/omnidriver-cardiacfoam/src/omnidriver/cardiacfoam/records/niederer_2011.py` | `native_case_relpath` and the first docstring line: `benchmarks/NiedererEtAl2011verification` becomes `benchmarks/NiedererEtAl2011verification/monodomain` |
| `AGENT_GUIDE.md`, the `niederer2011` passage | the native case path, the sweep spec path under `setup/studies/cartesianConvergence/`, and the `sweep-plan --spec` and `catalog` commands: insert `/monodomain` |
| tests that name the old path | `packages/omnidriver-cardiacfoam/tests/test_reference_experiment_manifests.py`, `tests/test_all_packages_wheel_install.py`, `tests/fixtures/reference_experiments/niederer_tissue.json` (its `source_case_root` is the layout before cardiacFOAM PR #77, `tutorials/NiedererEtAl2011verification`) and `packages/omnidriver-openfoam/tests/core/test_probes.py`. Check each: a fixture of its own, or a read of the solver checkout |

The record's steps, axes and `setup/studies/tetConvergence/slab.geo.template` are relative to the native case and moved with it, so the path is the only change. Evidence: with the monodomain tutorial placed at the old path in a scratch repository, the plan returns `ok`.

Check, from a shell that has the OpenFOAM environment (without `foamDictionary` the plan reports `blocked`, not `ok`):

```bash
omnidriver --plugin cardiacfoam --repo <cardiacFoam checkout> plan --strict \
    --entry niederer2011 --scratch-dir <scratch>
```

## 2. Sweep specs that name an entry omniD does not define

| entry | sweeps | where in cardiacFOAM |
|---|---|---|
| `niederer2011Bidomain` | 1 | `benchmarks/NiedererEtAl2011verification/bidomain/setup/studies/benchmarkLadder/sweep_hex_ladder.json` |
| `manufacturedLeadFieldECG` | 8 | `manufacturedSolutions/leadFieldECG/setup/studies/` |
| `manufacturedLeadFieldECGShell` | 3 | `manufacturedSolutions/leadFieldECG/sphericalShell/setup/studies/` |

The two lead-field entries do not come from PR #88. ROADMAP §1 describes a lead-field follow-up waiting on its own branch; these may be its records. The other 10 entries the sweeps name are defined.

## 3. Tutorials with an `Allrun` and no record

19 tutorials tracked on cardiacFOAM `main`:

- `benchmarks/NiedererEtAl2011verification/{monodomain,bidomain,eikonal}` (`monodomain` is covered again once section 1 is done)
- `configurationChecks`, `electromechanicsProtocols/springSupportedSlab`
- `idealizedHeart/{electroHeart,electroMechHeart,idealizedTorso}` and `idealizedHeart/pathos/{conductionBlock,ionicPathology}`
- `manufacturedSolutions/bathBidomain/sphericalShell`, `bidomain/sphericalShell`, `eikonal/sphericalShell`, `eikonal/coupled1D3DSphere`, `monodomain/sphericalShell`, `monodomain/coupled1D3DShell`
- `manufacturedSolutions/leadFieldECG`, `leadFieldECG/sphericalShell`, `electromechanics/totalLagrangianEM`

The P3 case family `tutorials/anatomicalEP/` is not on `main` yet and is not counted.

## 4. Decisions for the owner

1. **The bidomain record.** The tutorial's `Allrun` takes `parallel`, `-dx`, `-dt`, `-endTime` and `-conductivity equal|published`, and its `system/blockMeshDict` reads the cell counts `_nx`, `_ny`, `_nz` from `local/mesh`. The `niederer2011` record's `dx` axis rewrites literal counts in `system/blockMeshDict` (`block_mesh_resolution_axis`, one block); whether it handles `$_nx $_ny $_nz` is untested. Either a record whose axes are the `Allrun` options, as the manufactured records do, or a literal-count mesh dictionary in cardiacFOAM.
2. **An eikonal record.** The eikonal tutorial takes `parallel`, `-dx`, `-fibres aligned|rotated`, `-wall default|sealedFlux|sealedWall`, `-c0`, `-tolerance`, `-relaxation` and `-iterations`. The wall treatment and the solver numbers are plain dictionary keys a sweep can override (`sealedHeartBoundary`, the gradient scheme in `fvSchemes`, `c0`). The rotated fibres are a generated field (`setExprFields` with `system/setExprFieldsDict.rotated`), so they need a step or an option. The P1 paper kit runs this slab through its own matrix, so a record is only for sweeping it from omniD.
3. **Which of the 19 deserve a record.** ROADMAP §5 item 1 says omniD aims at normal use of the solver, not at the manufactured cases, and parks electromechanics; §6 item 5 lists an `electroHeart` record as an idea.
4. **A guard.** A check in `scripts/` that fails when a record's native case path is missing in a supplied cardiacFOAM checkout, or a sweep spec names an undefined entry, would have caught sections 1 and 2. It needs the checkout as an optional input, like `--repo`.

## 5. Redoing the comparison by hand

```bash
# 1. record path -> exists in the checkout?   grep native_case_relpath in the records, test <checkout>/tutorials/<path>/Allrun
# 2. sweep entry -> defined?                  every setup/studies/**/*.json: base.entry, then grep the name in records/
# 3. tutorial -> covered?                     every tutorials/**/Allrun not named by a record's native_case_relpath
```

Relate to cardiacFOAM by version and PR, never by commit: this plan names PR #88 and PR #77 only.
