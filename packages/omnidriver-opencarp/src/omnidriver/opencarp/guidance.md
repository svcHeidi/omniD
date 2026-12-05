# openCARP: what the binary and omniD do that a reader would not guess

- **Two stimuli by default.** `num_stim` defaults to 2, so a case that omits it
  gets two (F7); `stim[1].*` needs `num_stim >= 2`, or openCARP exits (F2).
- **Flags read loosely.** openCARP reads `no`, `off`, `yes` and `2` all as ON
  (F1); a study writes `true`/`false`.
- **Bounds that name other parameters** (`spacedt <= tend`) are evaluated at
  the case's values; any other symbolic bound is left to openCARP
  (`opencarp_bound_not_checked`).
- **A string cannot contain `#`**: openCARP starts a comment there even inside
  quotes (F12). `""` is the empty string, not an absent value (F11).
- **Relative paths** resolve against the case directory (F5).
- **Slow defaults**: mesher resolution 100 µm, `tend` 100 ms, `dt` 5 µs (G7).
  Pin `dx`, `nversion.par:tend` and `nversion.par:dt` for quick studies.
- **Activation times**: `out/init_acts_vm_act-thresh.dat` holds one per mesh
  point in point order, `-1` if never activated (F6), and exists only with
  `lats[0].all` `0` (F17). A sampled point whose tetrahedron has a node that
  never activated is `not_reached`.
- **The slab frame**: 0–20000 × 0–7000 × 0–3000 µm, stimulus cube at the
  origin, fibres along x (F3), the frame of `benchmarks/niederer2011.json`.
  `fibers.imbrication` tilts the fibre towards +z by atan(sin(value)): 90 gives
  (1, 0, 1)/√2 (M2).
- **A parallel run** keeps the serial output names and node order; the LAT
  file differs only in its last printed digit (I7).
