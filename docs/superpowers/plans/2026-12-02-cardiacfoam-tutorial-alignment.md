# cardiacFOAM tutorial alignment: what is left

**Status:** every sweep entry on cardiacFOAM `main` names a record. 26 of the 31 tutorials with an `Allrun` have one
or more (32 records). What remains needs a native change or an owner decision.

## 1. Tutorials with no record

| tutorial | why |
|---|---|
| `configurationChecks` | the solver's own regression harness (`regressionTest.sh` over its variants), not one case |
| `electromechanicsProtocols/springSupportedSlab`, `idealizedHeart/electroMechHeart`, `manufacturedSolutions/electromechanics/totalLagrangianEM` | electromechanics is parked: per-region documents (`constant/<region>/`) |
| `idealizedHeart/pathos/conductionBlock` | its `Allrun` severs a bundle branch with inline `awk` over the 3.8 MB graph; no step can run it |

## 2. Records that need a native change to run from a clean checkout

Each is a small change in cardiacFOAM; `docs/solver-learning/cardiacfoam.md` AF holds the evidence.

1. **`electroHeart*`, `ionicPathology*`**: the heart mesh is written by `idealizedHeart/prepareHeartMesh` into
   `idealizedHeart/mesh`, which a clean checkout lacks, so the `heartMesh` input is refused by name until it has run.
   `prepareHeartMesh <case>` writing into a given case would let a record step run it.
2. **`niederer2011Eikonal`**: the `Allrun` writes the template `0/Conductivity` before `setExprFields` fills it.
   Committing those 11 lines as `0/Conductivity` (and the record's `setConductivity` then consuming it) makes
   `omnidriver check` pass (12 passed, 2 not applicable, measured on a copy).
3. **`manufacturedMonodomain1D3DShell`, `manufacturedEikonal1D3DSphere`**: the `Allrun`s write
   `constant/purkinjeGraph` with `awk` or a heredoc; a script under `setup/` would let a step write it. Their
   dictionaries also lack what the `Allrun` always writes into `local/` (the shell's `reference continuum`, the
   sphere's verifier problem), so check C2 reports changes to an untouched case.
4. **`pathos/conductionBlock`**: the same `awk` moved into a script under `setup/`.
5. **`manufacturedMonodomainShell`**: `system/controlDict` holds `deltaT 0.00620079`, not the `Allrun`'s `0.2/33`.

## 3. omniD changes these would need instead

- **`idealizedTorso bath`**: a route that drops `buildLeadFields` and patches the coupling; an axis named like the
  record's `variant_selector` receiving its value would allow it.
- **The sphere's `-relaxation`**: `system/fvSolution` is not catalogued, so the case writer cannot add
  `relaxationFactors`.
