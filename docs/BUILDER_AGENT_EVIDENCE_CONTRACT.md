# Solver-onboarding builder: evidence contract

The builder turns one native workflow into a bounded omniD plugin, written and
tested from evidence. It infers no scientific meaning beyond the user's stated
purpose, and never claims that every option in a codebase is safe to vary.

## The objects a plugin publishes

| object | what it holds | how an agent reads it |
|---|---|---|
| **Record** | a pointer at one native case: its steps, routes, axes, derived values, supplied inputs and conformance study, and nothing that restates a native value | `describe`, `describe --entry` |
| **Dictionary catalogue** | each key a solver reads: `value_kind`, unit, bounds, menu, `default`, relations, `source_refs` | `catalog`, `catalog --group`, `describe --entry`'s `record_surface.keys` |
| **Utility** | a program the solver repository builds: its command line, read from its C++, and its own `utility.manifest.toml` | `describe --repo`'s `capability_manifest.utilities` |
| **Scan notes** | where the catalogue and the solver's source disagree: `uncatalogued`, `unread`, `disagreement` | `catalog --uncatalogued`, `catalog --unread`, a strict plan's `plugin_diagnostics` |
| **Reader** | how a declared output format becomes a quantity, with its unit and sampling rule | `describe --entry`'s `record_surface.readers` |
| **Guidance** | the why: the solver's rules an agent cannot read from the fields above | `describe --entry`'s `record_surface.guidance` |

A fact an agent acts on goes in a field of one of these. Prose is for the why.

## Evidence

Each fact keeps its source (`source_refs`, a record's native case path). Never
treat a weaker source as equal to a stronger one:

| evidence | establishes | does not establish |
|---|---|---|
| a native case, its `Allrun` and dictionaries | one workflow and the values it was authored with | that another value is supported |
| documentation, command help (`+Help`, `--describe`) | option names, formats, stated outputs | the installed build's behaviour |
| source code, through the scanners | keys read, their types, defaults, scopes and registered models | runtime branches, loaded libraries |
| a controlled run | one runtime path and its observed artifacts | general compatibility or scientific validity |

What no evidence settles stays empty (`unit`, `default`); a familiar convention
is not evidence. When the code cannot name what a branch means, ask the owner
once and write the answer as a relation on the entry, not as agent reasoning.

## Building an OpenFOAM-based plugin

Reuse the OpenFOAM layer; write no solver-specific parser. Start from the scan
(`catalog --uncatalogued`, `--unread`), an inventory, not an accepted
catalogue. Cover instance-named blocks with `DictEntry.dynamic_path`; record in
`dict_key_allowlist.json` only what the scan cannot see; read values through the
effective dictionary; write a study's patches only through the case writer
(`commit_case_write`).

## Building a plugin with no source

Generate the catalogue from the binary's own description (openCARP's `+Help`,
TorchCor's runner `--describe`); missing detail stays unknown.

## Case assets

An asset not in Git (a mesh, initial fields, an anatomy) is a `RecordInput`,
supplied with `--input NAME=PATH` when it has no `native_relpath`. A local run
does not turn an untracked asset into a default.

## Before a slice is done

1. Each step's command, `consumes` and `produces` are declared.
2. `plan --strict` passes in the solver's shell (`omnidriver env`).
3. The staged case runs, and its declared artifacts reconcile.
4. `omnidriver check` runs the record's conformance study.
5. Each corrected contract has a focused test on real fixtures.

This validates orchestration and declared artifacts, not numerical
convergence or physiological validity.
