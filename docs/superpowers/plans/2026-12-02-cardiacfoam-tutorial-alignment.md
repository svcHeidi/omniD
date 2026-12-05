# cardiacFOAM tutorial alignment: what omniD has to do

**Status:** a gap list and four decisions, for the owner to discuss first.

What omniD does not cover of cardiacFOAM `main`, and what only the owner can decide: every sweep spec's `entry` against the records, and every tutorial that has an `Allrun` against the records.

## 1. Sweep specs that name an entry omniD does not define

| entry | sweeps | where in cardiacFOAM |
|---|---|---|
| `niederer2011Bidomain` | 1 | `benchmarks/NiedererEtAl2011verification/bidomain/setup/studies/benchmarkLadder/sweep_hex_ladder.json` |
| `manufacturedLeadFieldECG` | 8 | `manufacturedSolutions/leadFieldECG/setup/studies/` |
| `manufacturedLeadFieldECGShell` | 3 | `manufacturedSolutions/leadFieldECG/sphericalShell/setup/studies/` |

The other 10 entries the sweeps name are defined.

## 2. Tutorials with an `Allrun` and no record

18 tutorials tracked on cardiacFOAM `main`:

- `benchmarks/NiedererEtAl2011verification/{bidomain,eikonal}`
- `configurationChecks`, `electromechanicsProtocols/springSupportedSlab`
- `idealizedHeart/{electroHeart,electroMechHeart,idealizedTorso}` and `idealizedHeart/pathos/{conductionBlock,ionicPathology}`
- `manufacturedSolutions/bathBidomain/sphericalShell`, `bidomain/sphericalShell`, `eikonal/sphericalShell`, `eikonal/coupled1D3DSphere`, `monodomain/sphericalShell`, `monodomain/coupled1D3DShell`
- `manufacturedSolutions/leadFieldECG`, `leadFieldECG/sphericalShell`, `electromechanics/totalLagrangianEM`

The P3 case family `tutorials/anatomicalEP/` is not on `main` yet and is not counted.

## 3. Decisions for the owner

1. **The bidomain record.** The tutorial's `Allrun` takes `parallel`, `-dx`, `-dt`, `-endTime` and `-conductivity equal|published`, and its `system/blockMeshDict` reads the cell counts `_nx`, `_ny`, `_nz` from `local/mesh`. The `niederer2011` record's `dx` axis rewrites literal counts in `system/blockMeshDict` (`block_mesh_resolution_axis`, one block); whether it handles `$_nx $_ny $_nz` is untested. Either a record whose axes are the `Allrun` options, as the manufactured records do, or a literal-count mesh dictionary in cardiacFOAM.
2. **An eikonal record.** The eikonal tutorial takes `parallel`, `-dx`, `-fibres aligned|rotated`, `-wall default|sealedFlux|sealedWall`, `-c0`, `-tolerance`, `-relaxation` and `-iterations`. The wall treatment and the solver numbers are plain dictionary keys a sweep can override (`sealedHeartBoundary`, the gradient scheme in `fvSchemes`, `c0`). The rotated fibres are a generated field (`setExprFields` with `system/setExprFieldsDict.rotated`), so they need a step or an option.
3. **Which of the 18 deserve a record.** omniD aims at normal use of the solver, not at the manufactured cases, and electromechanics is parked; an `electroHeart` record is an idea.
4. **A guard.** A check in `scripts/` that fails when a record's native case path is missing in a supplied cardiacFOAM checkout, or a sweep spec names an undefined entry, would catch what sections 1 and 2 list. It needs the checkout as an optional input, like `--repo`.

## 4. Redoing the comparison by hand

```bash
# 1. record path -> exists in the checkout?   grep native_case_relpath in the records, test <checkout>/tutorials/<path>/Allrun
# 2. sweep entry -> defined?                  every setup/studies/**/*.json: base.entry, then grep the name in records/
# 3. tutorial -> covered?                     every tutorials/**/Allrun not named by a record's native_case_relpath
```

