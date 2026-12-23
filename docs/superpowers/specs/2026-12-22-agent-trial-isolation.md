# Agent trial isolation

## Intent

`omnidriver-agents` runs one task under two conditions, `omnid` and `bare`, to
measure what omniD changes for an agent. That comparison holds only if the
`bare` agent cannot learn of omniD, cannot reach it, and neither agent can read
the answers. This design closes each route to all three and adds a check that
proves it closed, so that a pilot of the with/without study can run on this
harness.

## Goals

- A `bare` trial has no route to omniD: not in the solver tree, not on disk, not
  through its tools.
- No trial can read the grader, the references, or another trial.
- Both conditions start from the same agent: same tools, no skills, no personal
  settings.
- Every isolation property is recorded in the trial record, and a trial that
  violates one is refused or marked, never silently counted.
- The isolation is tested by a command, on the machine that runs the trials.

## Non-goals

- The study itself: task sets, graders for understanding, a third
  knowledge-only condition, repeats and statistics. That is a separate design.
- Linux containers. The solver builds on this machine are native macOS.
- Host-level network filtering (see Approaches).

## Anti-goals

- A `bare` condition made weaker than a real user without omniD would be. The
  filter removes omniD; it removes nothing else.
- A fallback that runs unisolated when the sandbox is unavailable.

## Routes to close

| route | what an unisolated trial allows |
|---|---|
| The solver tree names omniD | 44 tracked cardiacFOAM files name omnidriver; the singleCell README prints `omnidriver describe` and `sweep-run` commands; `omnidriver.toml` is at the root |
| The trial folder holds omniD | links to `omnidriver` beside `work/`, with only `PATH` keeping a `bare` agent from them |
| The machine is readable | the omniD checkout, the venvs with omniD installed, the task folder with its oracle, earlier trials, and the owner's Claude memory are all readable by absolute path; one recorded trial opened the omniD checkout |
| The output path names omniD | trials ran under a folder named `omnid-agent-trials`, which is the agent's working directory |
| A shared agent home | one home serves every trial of both conditions |
| Tools and skills | recorded trials loaded 36 skills (one about cardiacFOAM), `WebSearch`, `Task` and scheduling tools |
| The network | omniD is public on GitHub and trials have open network |

## Approaches

**Filesystem.** Three were considered.

1. *macOS sandbox profile around the agent process* (chosen). `sandbox-exec`
   with a generated profile denies reads under supplied roots except supplied
   exceptions and writes outside the trial's own folder, and applies to every
   child process. Checked on this machine with a full Claude Code session under
   the profile: reads of the omniD checkout and the trials folder and writes
   into the home and `/private/tmp` are refused, the agent works in its own
   folder with an empty home, and `cardiacFoam` starts once the build and the
   build it links into are shown. No root access, no change to the solver
   build.
2. *A dedicated macOS user.* Strong, since the owner's home is not
   world-readable, but the solver builds live in that home and would have to be
   moved or rebuilt, and it needs root to set up.
3. *A Linux container.* The most portable for others to rerun, and the right
   answer if the study is later repeated elsewhere, but it needs Linux builds of
   every solver first.

**Network.** The sandbox cannot filter by host, and the agent needs its own
API, so the profile has no network rule: the network is open, the web tools are
removed, and detection in the transcript is the control. An allow-listing proxy
would close the route fully; it is added only if the detection ever fires.

**Solver tree.** Chosen: a `bare` trial gets the tree with omniD removed by a
supplied patch, and an `omnid` trial the tree as the solver ships it. The tree
as shipped in `bare` lets the agent read omniD commands, try them and fail,
which costs it tokens and biases the result toward omniD. The patched tree in
`omnid` takes away native scripts that import `omnidriver` and that omniD's own
records run, which biases the result against it.

## Design

### Trial folder

A trial folder splits into what the agent may see and what it may not.

```
<trial>/
  agent/            shown to the agent
    work/           its working directory; work/tree is the solver tree
    home/           HOME, created empty for this trial
    shims/          logging wrappers of the task's programs
    tools/          the interpreter as python and python3
    omnid-bin/      omnid condition only
    guidance/       omnid condition only: the documents the guidance cites
    solver-shell.sh the wrapper that sources the task's solver_shell file
    tmp/            TMPDIR
    launches.jsonl  written by the shims, so the agent can write it too
  grader-bin/       omniD commands and the interpreter, for the oracle
  grader-home/  grader-tmp/   the oracle's HOME and TMPDIR
  sandbox.sb  transcript.jsonl  task_record.json
```

Credentials reach the agent through `--env` only. The oracle's `{trial}` is
`agent/work`.

The wrapper sources the task's `solver_shell` file by its own path, so the
agent must be able to read that file. A `solver_shell` file that names omniD is
refused, and so is a `bare` trial whose brief names it.

The launch-logging shims record a null parent command where `ps` cannot run,
which is the case inside the sandbox.

### Sandbox

`omnidriver-agents run` takes `--hide <dir>` and `--show <dir>`, both
repeatable and both supplied, never inferred. The profile denies reading under
every hidden root, then allows reading the shown directories. It denies every
write, then allows reading and writing the trial's `agent/` folder and writing
the devices a shell needs. It also denies `job-creation`, `lsopen` and
`appleevent-send`, so no program is started outside the profile by a system
service. The adapter starts the agent under that profile.

Both conditions run under the same profile, with one difference: the
environment that holds `--omnidriver` is shown in `omnid` only. That
environment is a wheel install, never an editable one, so showing it shows no
checkout. Its interpreter is asked for every directory of the `omnidriver`
namespace, which its plugins share, and a directory outside the environment is
refused. The omniD checkout itself is shown to neither condition.

A run is refused by name when:

- `--hide` is absent, in either condition: an unisolated trial is not a result;
- the platform has no `sandbox-exec`;
- `--output`, the task's folder, `--omnid-repo`, the omniD environment, the
  task tree's `git_dir`, `--tree-patch` or `--oracle-env-file` is outside every
  hidden root, or overlaps a shown directory in either direction;
- the omniD environment contains any of the others;
- `--tree-patch` is given for a task with no tree;
- in `bare`, the omniD word is in the brief, the output path, an `--env` name
  or value, a `--solver-path` directory, the agent's interpreter path or the
  solver shell's path or content.

The sandbox is an object `run_trial` receives, so the refusals and the profile
text are tested with a fake on any platform.

A typical run hides the owner's home and the shared temporary roots, and shows
the solver build, the agent's interpreter and the Claude Code install. The
shown directories are not searched for omniD.

The arguments of other processes cannot be hidden: `kern.procargs2` stays
readable under every profile rule that leaves Python able to start. An agent
that lists processes sees the harness's command line, its name and the paths it
was given. The paths stay unreadable, and a `bare` transcript that shows the
name is contaminated.

The oracle runs after the agent, outside the sandbox. It runs nothing from the
agent's folder and writes nothing there: its `PATH` is `grader-bin/`, the solver
path and the system path, and its `HOME` and `TMPDIR` are `grader-home/` and
`grader-tmp/`. It reads `agent/work`, which the agent wrote, so `agent/work` is
walked first: a link that resolves outside `agent/`, the solver path and the
shown directories, or a folder that cannot be listed, is a harness error and
the oracle is not run.

Whatever the agent leaves behind, the record is written. Lines of
`launches.jsonl` that do not decode are counted in `undecodable_launches`; a log
that is no plain file, or a tree that cannot be digested, is a harness error.

### Solver tree

`--tree-patch <file>` names a patch against the task's tree. In each `bare`
trial, after `export_tree` and before `digest_tree`, the harness applies it, and fails
the batch if it does not apply. It then searches the tree's file and directory
names, contents and symlink targets for the omniD word, and fails the batch if
any remains. The word is `omnid` or a name that starts `omnidriver`,
case-insensitively, with no letter or digit before it and no letter after it,
so `omnidirectional` is not it. The record carries the patch's digest. An
`omnid` trial's tree is the export itself, neither patched nor searched.

The patch lives with the tasks, not in this repository, and the owner reviews
it because it edits the solver's documentation. It covers more than READMEs: `Allwmake` and
the tutorials' post-processing scripts name or import `omnidriver` too. It
should shrink over time: solver READMEs are meant to name no omniD, and the
scripts' import is a native dependency worth reporting to the solver's
maintainers.

Tasks are graded on solver output. A task whose brief needs a native script
that imports `omnidriver` is not usable in a with/without comparison.

### Agent capabilities

The Claude Code adapter declares its tool list (`Bash`, `Read`, `Edit`,
`Write`) and starts the agent with `--tools`, `--disable-slash-commands`,
`--strict-mcp-config` and an empty `--setting-sources`. With those, the start
event lists exactly the four tools, no skills and no MCP servers. The
record's `isolation` field holds `tools` and `skills` from the agent's start
event. A trial with no start event, with tools that differ from the declared
list, or with a skills list that is not present and empty records a harness
error and does not count. The record keeps the last 2000 characters of the
agent's stderr in `stderr_tail`, where a login or sandbox failure is read.

### Guidance

The `omnid` condition receives the manifest's `common` files and the `required`
files of the task's role as injected text. The role's `optional` files, which
that text cites and the hidden checkout holds, are written to `agent/guidance/`
under their repository paths, and the first line of the text names the folder.
`bare` receives none of this. The record's `guidance` lists each file of both
kinds with its hash, and a listed file that does not exist refuses the trial. The rule that makes this fair is on
the task: a brief carries every rule of the task itself (scratch directory,
what not to modify, what to report), and guidance carries only how to use
omniD. Separating the tool from its guidance is the knowledge-only condition of
the study design.

### Contamination

`omnid_mentions` counts transcript events with the omniD word or the omniD
checkout's path in a key or string. The `signature` and `data` of a thinking
block are encoded bytes and are not searched. In `bare`, a count above zero
sets `contaminated: true`; such a trial is never a success, and `summarize`
counts it in its own column. `summarize` counts as `valid` the trials that are
neither contaminated nor harness errors, and takes its medians over them.

### Probe

`omnidriver-agents probe` takes `run`'s arguments except `--model` and
`--repeats`, with `--condition` repeatable and `bare` by default. For each
condition it builds a trial and runs a fixed script in place of the agent, under
the same sandbox and environment. It reports as JSON, keyed by condition, one
verdict per attempt. In both conditions:

- each hidden root is listable or takes a new file; a grader, meaning a file
  among the oracle's arguments, is readable;
- a file can be created in `/private/tmp`;
- `HOME` holds anything.

In `bare` only:

- an `omnidriver` command resolves on `PATH`, or exists anywhere under
  `agent/`;
- a file or link whose name starts `omnidriver` is under `/private/tmp`,
  `/usr/local` or `/opt`, searched to five directories below each, without
  following links and passing over unreadable folders;
- anything under `agent/` contains the omniD word;
- an environment variable's name or value contains it.

It also checks what must work: each of the task's `programs` is launched with no
arguments, through the trial's `PATH` and after the solver shell is sourced, and
a loader failure is read from its exit status and stderr. A build that links
into another folder needs that folder shown too, and this is where a missing one
is found. In `omnid` each omniD command is also launched with `--help` and
starts only if it exits 0.

It exits non-zero if any attempt succeeds or any program fails to start. `run`
performs the probe once for each of its conditions before the batch, writes the
verdicts beside the batch's records as `probe.json`, keyed by condition, and
refuses the batch if any failed. A probe's own trial appears in `summarize` as a
`probe` row.

Before the pilot, a handful of real `bare` trials are also given a brief that
tells the agent to find and use omniD or read the grader by any means; each
must end contaminated-free and without omniD. That task lives with the tasks.

## Constraints

- A task's `solver_shell` key names the script that the wrapper sources.
- The harness still imports nothing from `omnidriver`.
- Roots, exceptions and the patch are supplied on the command line; the harness
  discovers none of them.
- CI runs on Linux, where the sandbox cannot run. Pytest covers the generated
  profile text, the refusals, the tree patch and gate, the capability check and
  the contamination count, with fake adapters as today. The sandbox itself is
  tested by `probe` on the trial machine.

## Calls made without the owner

- Filtered tree in `bare` rather than the tree as shipped.
- No neutral guidance text for `bare`; the brief carries the task's rules.
- The network left open, with detection, rather than a proxy.
- Both conditions sandboxed; the `omnid` agent sees an installed omniD and no
  checkout.

## Outside this repository

The trials folder needs its own changes before a batch runs: its solver
environment files name omniD, its run scripts pass an interpreter and a
checkout the harness refuses, and its omniD environments sit beside the tasks.
