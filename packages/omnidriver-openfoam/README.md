# omnidriver-openfoam

The OpenFOAM layer for `omnidriver`, shared by every OpenFOAM-based solver
plugin: the solver's shell and MPI, case reading and writing, the
`controlDict` and `fvSchemes` catalogue, the case rules, parallel
decomposition, and the scanners that compare a plugin's catalogue and utility
manifests with its C++. Depends on `omnidriver`; names no solver and no
physics.

## Dictionary capability boundary

`dictionary_reader.read_foam_entry` is **lexical inspection**: it returns raw
source text, preserves quoted strings, ignores comments, and never follows
includes, expands substitutions, or evaluates directives.

`effective_dictionary.inspect_effective_foam_configuration(...)` reads the
files a dictionary depends on without running anything: it follows quoted
local `#include` and `#includeIfPresent` (a missing optional include is
recorded as absent), and `#includeEtc` through `find_etc_file` as the native
runtime searches for it, recording each environment variable that search
reads. An executable directive (`#calc`, `#codeStream`, `#eval`), an unset
variable or any other include form returns an explicit unresolved status.
