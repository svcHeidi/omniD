# Contributing to OmniDriver

Thank you for considering contributing to **OmniDriver**!

This project is a typed planning, validation, provenance, and workflow orchestration layer for reproducible OpenFOAM, openCARP and TorchCor simulation studies.

## How Can I Contribute?

### 1. Reporting Bugs

If you encounter a bug, please open a GitHub issue and include the following:

- A concise and descriptive title.
- Steps to reproduce the issue, along with explaining the expected behavior.
- Relevant details, such as error logs, stack traces, and an environment description:

  ```plaintext
  - OS version:
  - Python version:
  - OmniDriver version: 0.1.0
  - OpenFOAM version:
  ```

### 2. Suggesting Features

To suggest a feature:

- Open a GitHub issue with the title: **Feature request: [feature title]**.
- Provide a detailed description of the proposed feature.
- Explain its potential benefits for the OmniDriver ecosystem.

### 3. Submitting Code Changes

#### Step 1: Branch from `development`

| branch | holds | changes by |
|---|---|---|
| `main` | the last release, which plans the solvers' released versions | only the release pull request from `development` |
| `development` | the next release, which follows the solvers' `development` branches (cardiacFOAM `development`) | every other pull request |

These rules apply to everyone, and to coding agents without exception:

1. Start a branch from the current `development`, with one topic, named `<type>/<short-topic>` (`feat`, `fix`, `docs`, `refactor`, `test`, `ci`, `chore`). Contributors without write access branch in their fork.
2. Open the pull request against `development`.
3. Do not push to `main` or `development`. They change only by merged pull requests.
4. Do not force-push or delete `main` or `development`. Do not force-push a branch that someone else has pushed to or is reviewing; add commits, or merge `development` into it.
5. To pick up changes from `development`, merge it into your branch. Read both sides of every conflict before resolving it.
6. A pull request that needs another one first says so in its description and stays in draft until that one is merged.
7. Maintainers merge, with a merge commit. A coding agent does not merge, close, reopen or change the base of a pull request, delete a remote branch, create a tag or publish a release, unless a maintainer asks for that action on that pull request.
8. Do not tag or release from anything but `main`.

#### Step 2: Make Your Changes

- Follow the existing Python code structure and organization.
- We require Python >= 3.11. CI matrixes 3.11, 3.12 and 3.13.
- Ensure all structural and semantic contracts are preserved (e.g. `run-document.json` schemas).

**Running `pytest` once is not enough.** The suites must pass in three different
shapes, and each catches something the others cannot — an editable install
leaves the repository on `sys.path`, so a module that reads repo-relative state
at import time still works, and that class of defect is visible only from a
built wheel. [`CLAUDE.md`](CLAUDE.md) has the recipe for building each
environment; in short:

| shape | catches |
|---|---|
| all packages installed | ordinary regressions |
| core installed alone | core reaching into a sibling package |
| **core installed from a built wheel** | core reading repo-relative state at import time |
| static gates: `scripts/check-import-boundaries.py`, `scripts/check-case-writes.py`, `scripts/check-core-shape.py`, `scripts/check-benchmark-references.py` | import direction; a record module writing a case directly; core naming a new OpenFOAM layout token or any cardiac vocabulary; a benchmark reference that fails to load, or a comparison request whose reference or digest is wrong |

CI runs each of them. The wheel shape is the one contributors skip and the one that
has found the worst defects.

If a guard test fails, fix the cause — do not weaken the guard and do not add a
skip. `CLAUDE.md` lists each invariant and the test that protects it, and
explains why a skip there hides exactly what the guard exists to find.

#### Step 3: Commit and open the pull request

Write clear, descriptive commit messages. A change a user of omniD would notice adds an entry under `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md): one or two sentences on what can now be done, or what behaves differently, naming the commands, plugins or records concerned.

## Releases

One draft pull request from `development` to `main` tracks the next release. Its description is assembled from the `[Unreleased]` entries of `CHANGELOG.md`. omniD releases when a solver it follows on `development` releases, so that `main` again plans released solvers. Merging the pull request is the release: `[Unreleased]` becomes the version section, `main` is tagged (`omnidriver-v<version>`, and `<package>-v<version>` for each plugin package that changed; `.github/workflows/release.yml` builds them), and `development` continues from there.

## Plugin Development

OmniDriver is designed to be extensible. External solvers or pipelines should ideally be developed as separate Python packages exposing a `omnidriver.plugins` entry point. `agent-handbook/builder.md`'s "Plugin Guide" shows a minimal plugin and how to register it without modifying the core `omnidriver` repository.
