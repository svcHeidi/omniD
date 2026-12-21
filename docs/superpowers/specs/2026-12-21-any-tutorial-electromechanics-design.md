# Any tutorial runs through omniD: electromechanics

**Status:** approved by the owner; checked by a second reviewer and applied on `feat/any-tutorial-electromechanics`.

## The principle

A tutorial with an entrypoint (`Allrun`) gets every general omniD tool:
`describe`, `catalog`, `plan`, `run` and sweeps. A tutorial record adds
knowledge the folder cannot state. **A missing record never stops a tutorial
from being described, checked, run or swept.**

## The budget

The work is catalogue entries and where a tutorial keeps its files. **Python
logic must shrink.** The branch, on svcHeidi/omniD#20 (`aa44fe46`), measures:

| | added | removed | net |
|---|---|---|---|
| Python logic | 107 | 167 | **-60** |
| catalogue, profile and reviewed-list data | 32 | 10 | +22 |
| tests | 26 | 23 | +3 |

No new module, plugin-contract member, contract signature or test file. An
implementation that needs one of these stops and comes back here.

## What stops electromechanics today

- `record_key_validation._refuse_region_split` refuses any case that keeps its
  electro files in `constant/<region>/`. That blocks `describe`, `catalog` and
  every sweep over a dictionary key, `system/caseParameters:kEnds` included.
- `electroMechanicalProperties` is catalogued, but no check reads it.
- The unknown-key check looks for the electro files in `constant/` only.

## Goals

- The five electromechanics tutorials are described, checked and swept as
  folders, with no record.
- A tutorial cardiacFOAM adds later needs no omniD code to do the same.

## Non-goals

- solids4foam's settings: a study may set them, unchecked.
- Records for the electromechanics tutorials, or removing existing records.

## Approaches

| approach | trade-off | verdict |
|---|---|---|
| A. One record per electromechanics tutorial | each new tutorial waits for omniD | rejected: the failure the principle names |
| B. Pass the case to every plugin's key validator, add a contract member for shared axes, add coupling rules in Python | works, but touches every solver plugin and adds code | rejected: over the budget |
| **C. One table of where files sit; everything else is catalogue data** | the region is read from the path the study writes, so no contract changes | **recommended** |

## The design

### Tutorial structure

- **One table replaces three special cases.** `record_key_validation.documents(region)`
  gives the path of every catalogued file. The validator, the key catalogue and
  the key tiers loop over it, so the region refusal and the separate handling
  of `physicsProperties` and `prePacingProperties` are deleted.
- **A study names the file as it is on disk**:
  `constant/electro/ionicProperties:ionicModel`. The folder in the path is the
  region. A path the case does not hold is refused by the case writer.
- **A region the case does not hold is refused**, where it used to skip every
  electro check and plan `ok`. A case that names no region takes the C++ default.
- **`plugin.yaml` paths match both layouts**: `constant/**/ionicProperties`. The
  one reader that took them literally (`effective_dictionary`) expands them.
- **An uncatalogued file in `constant/<region>/`** is written as asked and marked
  `validated: false`, as `system/` files are. This is how solid settings are swept.

### Catalogue entries

- `electroRegion` and `solidRegion`, with the C++ defaults. The C++ builds both
  names at run time, so they join the reviewed list of reads the scan cannot see.
- `stim_period_S2` in the single-cell templates, which
  `electroMechHeart/eikonal` sets and the catalogue lacks.
- `activeTensionSignal` gets a menu by myocardium model: `eikonalIonic` takes
  `electro` only.
- `electroMechanicalProperties` becomes an owned document, judged by the loop
  that judges `prePacingProperties`. Its existing entries then already require
  the template block when `activeTensionSignal` is `templates`. Templates given
  as `ionicModels` blocks require no shared key, as the C++ merges them.

### Removed

- The solid region's field list in `case_introspection`. No plan resolves it,
  and its empty form causes the false warning about `D`.

## What the branch shows

Planning only; no solver was run.

- All five tutorials plan with no error or warning.
- `describe` and `catalog` work on `springSupportedSlab`.
- The stiffness sweep plans with `kEnds`, `deltaT` and `parallel`. So do sweeps
  over `TaScale` and a solid setting.
- Refused by name: a misspelled `electroMechanicalModel`, a wrong
  `activeTensionSignal` or `activeTensionModel`, `templates` with no block,
  `templates` with `eikonalIonic`, an unknown coupling key in a study, a wrong
  folder.
- Warned about: an unknown key in a coupling, electro or active-tension file.

## Tests

No new test. `test_every_other_tutorial_plans_clean_as_a_case_folder` already
runs in CI over cardiacFOAM's own tutorials; its electromechanics exclusion is
deleted, and it sets one key in each `constant/` file, so it guards planning and
the sweep's key route for every tutorial added later. Assertions about the
deleted field list go with it.

A real solver run belongs to cardiacFOAM's regression pipeline, not to omniD.

## In cardiacFOAM (its own pull request)

`springSupportedSlab/setup/sweep_springStiffness.json` names its folder and
writes its keys in full. The path is read against the repository:

```json
{
  "base":  {"case": "tutorials/electromechanicsProtocols/springSupportedSlab", "args": ["parallel"]},
  "sweep": {"mode": "zip", "independent": {
    "caseId": ["k1e10", "k1e8", "k1e7", "k1e6", "k1e5", "k1e7_dt1e-6"],
    "system/caseParameters:kEnds":  [1e10, 1e8, 1e7, 1e6, 1e5, 1e7],
    "system/caseParameters:deltaT": [1e-5, 1e-5, 1e-5, 1e-5, 1e-5, 1e-6]}}
}
```

`postprocess_springStiffness.py` reads `<input-dir>/<id>/system/caseParameters`,
while omniD stages a case at `cases/<id>/tutorials/...`. That pull request has to
settle where the script looks.

## Left out by the review

- **Shared named axes** (`ionicModel` with its matching stimulus amplitude, on
  any folder). It needs a new contract member. On a folder a study sets both
  keys itself.
- **Scalar with batched model pairs, and `troponinFeedback` support.** The solver
  stops on both at set-up. cardiacFOAM #174 is changing the feedback list; a
  pairing rule is a catalogue menu once it settles.
- **A plan note that solid files are unchecked.** One sentence in `guidance.md`,
  which agents already read, says it without code.
- **Expected result files of a folder run.** It concerns every case, so it is
  its own design.

## Order

One pull request, from svcHeidi/omniD#20 or from `development` once it merges,
with the electromechanics lines in `ROADMAP.md` and `agent-handbook/builder.md`
corrected. Then the cardiacFOAM pull request.
