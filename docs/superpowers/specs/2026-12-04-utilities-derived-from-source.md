# Utilities derived from source

Owner decision, 2026-12-04: "derive and shrink".

## Problem

A solver utility is described in two places, and they have drifted:

- `utility.manifest.toml` files copied into `omnidriver-cardiacfoam` (16) and `omnidriver-cond2cardiac` (6);
- the solver repository's own manifests (17 in cardiacFOAM, 3 in cond2cardiacFOAM).

The solver's manifests use a schema omniD dropped, so reading them from the supplied repository (the held commit `dbe16f0d`) refuses all of them.

Most manifest fields restate the C++:

- the name is in `Make/files`;
- flags, defaults and positional arguments are in `argList`.

`artifact_id` and `format` are omniD's vocabulary, not the solver's. Records already declare the outputs they rely on.

## Design

### Where each fact lives

| fact | single home |
|---|---|
| a utility exists, and its name | the supplied repository's `Make/files` `EXE` rule (`utility_scanner.utility_sources`) |
| its command line: options, defaults, positional arguments, standard options | its C++ (`utility_scanner.read_command_line`) |
| description, purpose, the files it writes | the solver's `utility.manifest.toml` beside `Make/` (optional; written by a person) |
| `artifact_id`, `format`, `optional`, and how an output is read | omniD: the record step that runs the utility (`produces`) |

### Reading the solver's manifest

**One shared reader in `omnidriver-openfoam`, used by both OpenFOAM stacks.** It reads only the solver's own fields:

| field | type | required |
|---|---|---|
| `name` | must equal the `EXE` name | yes |
| `description` | one line | yes |
| `purpose` | text | no |
| `example` | text | no |
| `outputs` | list of path patterns relative to the case | no |

- **A `{time}` segment** in an output marks it as written per time directory.
- **Other keys are the solver's business.** omniD neither reads nor refuses them; they are not reported.
- **A malformed field omniD reads is that utility's problem alone:**
  - a wrong type;
  - an output path that is absolute or escapes the case;
  - a `name` that differs from the `EXE` rule.

  `describe` lists the utility with its derived command line and a `manifest_problem` naming the field, and leaves it out of `allowed_commands.utilities`. A step that runs it is refused (`utility_manifest_malformed`). Every other command of the repository proceeds, and a manifest is read only when the repository's utilities are consulted.
- **Location:** the manifest is the `utility.manifest.toml` in the utility's folder, the one that holds its `Make/`. Nothing is searched for beyond `utility_sources`.

### Consumers

- **Authorization.**
  - Allowed: any utility the supplied repository builds, any installed OpenFOAM application, and the stack's declared commands.
  - Gone: `utility_without_produces` and the rule that a manifest without `produces` refuses a program.
- **Artifact prediction.**
  - A record step's own `produces` is the truth.
  - A utility's manifest `outputs` that no step declares is predicted with no format, which means no value reader.
- **`describe`.** It lists every utility the repository builds:
  - its derived command line;
  - the manifest prose when present.

  A utility with no manifest still appears.
- **Drift scan.** Comparing the manifest with the C++ goes away: there are no declared flags left to compare.
- **cond2cardiac.** `records/anatomy` and `get_generated_output_globs` take their outputs from the records, not from manifests.
- **Without a repository** (`--plugin` alone), there are no repository utilities, by name.

### Core

- **`core/utility_catalog.py` keeps only what core needs:** a solver-neutral utility description with
  - name;
  - description;
  - command line;
  - outputs.
- **Contract member:** `get_utility_manifests` becomes whatever the stack needs to hand that over from the supplied repository. Its absent answer stays empty.
- **Removed from core:** categories, flags-as-declared, `produces` on utilities and their parsers.

### Deleted from omniD

- The copied manifests in both plugins.
- Their tests.
- The manifest-versus-C++ comparison.
- Any helper left without a caller.

### Upstream (owner submits)

**cardiacFOAM and cond2cardiacFOAM:** each manifest keeps `name`, `description`, `purpose`, `example` and `outputs`. It drops:

- `flags`, `positional_args`, `produces`;
- `inputs`, `requires_mesh`, `category`.

**cond2cardiacFOAM** also gains:

- the text of the six manifests omniD shipped;
- `plugin = "cond2cardiac"` in `omnidriver.toml`.

omniD works against both solvers' current main before these land, because it ignores keys it does not read.

## Risk

Prose and output paths in a manifest can go stale without a test noticing.

The output paths that matter are the ones records declare. Those are checked when a record runs (C12, artifact prediction).
