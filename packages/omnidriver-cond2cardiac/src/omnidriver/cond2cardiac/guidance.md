# cond2cardiacFOAM: what omniD does that a reader would not guess

- **Coordinates are case inputs.** Each case declares `uvc` or `fiberfoam`
  in `system/coordinatesConventionDict`; both are first-class. Never infer the
  system from field names or convert one into the other's spelling. Read the
  declaration with the repository's `coordinates_convention.py`, which fills in
  the default field names a `coordinates` block omits.
- **Orientation is declared, not ordered.** Endocardium may be the larger
  transmural value, LV/RV values are not always -1/+1 (classify a chamber by
  the nearest declared value), and apex-to-base direction is not guaranteed.
- **A helper script's output is an observation**, never an acceptance or
  permission to change a case.
