# Agent Trial Isolation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make a `bare` trial of `omnidriver-agents` unable to learn of or reach omniD, make no trial able to read the answers, and prove both with a probe.

**Architecture:** A `Sandbox` object generates a macOS `sandbox-exec` profile from supplied hidden and shown directories; `run_trial` receives it, lays the trial folder out as an agent-visible `agent/` part and a hidden part, and hands the adapter a launcher prefix. The tree is patched and gated after export, the adapter pins the agent's tools, the record carries contamination, and a `ProbeAdapter` runs a fixed script through the same trial path.

**Tech Stack:** Python 3.11, standard library only (`argparse`, `subprocess`, `re`), `pytest`, macOS `sandbox-exec`, `git apply`.

**Spec:** `docs/superpowers/specs/2026-12-22-agent-trial-isolation.md`

## Global Constraints

- Work on branch `feat/agent-trial-isolation`, cut from `origin/fix/agents-solver-shell`, in its own worktree with its own venv (`/tmp/od311` imports the main checkout).
- The package imports nothing from `omnidriver` (`tests/test_boundary.py` guards it).
- Hidden roots, shown directories and the tree patch are supplied on the command line; the harness discovers none.
- No fallback: a run that cannot be isolated is refused, never run unisolated.
- No pytest test executes `sandbox-exec`, a solver or an agent. No skips and no platform-conditional tests: the sandbox's platform is a constructor argument.
- Refusals are `ValueError` raised by `run_trial`, as today; the CLI lets them end the batch.
- House style: comments only for the non-obvious, docstrings on public names only, no history or dates in code, tests named as sentences.
- Test command for every task: `python -m pytest packages/omnidriver-agents -q` → `0 failed`.

## Review Focus

1. A hidden root given through a symlink (`/tmp/x` on macOS is `/private/tmp/x`): the profile must name real paths, or the rule matches nothing. Test in Task 1.
2. A `bare` brief that itself names omniD would mark every trial contaminated: refused before the trial starts. Test in Task 5.
3. A tree file that is not text, or whose *name* holds the word: the gate reads bytes and checks names. Test in Task 3.
4. A trial with no start event (killed early): the capability check does not add a second error; the trial is already an error. Test in Task 4.
5. A path containing `"` or `\` in the profile: escaped, not interpolated raw. Test in Task 1.

---

## File Structure

| file (under `packages/omnidriver-agents/`) | responsibility |
|---|---|
| `src/omnidriver_agents/sandbox.py` (new) | `Sandbox`: profile text, launcher prefix, "is this path hidden" |
| `src/omnidriver_agents/tree.py` | export, patch, omniD-word gate, restore one file, digest |
| `src/omnidriver_agents/trial.py` | folder layout, refusals, contamination, capability check |
| `src/omnidriver_agents/adapters/__init__.py` | `Adapter` protocol gains `tools` and `launcher` |
| `src/omnidriver_agents/adapters/claude_code.py` | pinned capability flags, `tools` and `skills` in `init` |
| `src/omnidriver_agents/probe.py` (new) | probe script and `ProbeAdapter` |
| `src/omnidriver_agents/summary.py` | `contaminated` column |
| `src/omnidriver_agents/cli.py` | `--hide`, `--show`, `--tree-patch`, `probe`, probe-before-batch |

---

### Task 1: Sandbox profile

**Files:**
- Create: `src/omnidriver_agents/sandbox.py`
- Test: `tests/test_sandbox.py`

**Interfaces:**
- Produces:
  ```python
  class SandboxError(ValueError): ...

  @dataclass(frozen=True)
  class Sandbox:
      hidden: tuple[Path, ...]
      shown: tuple[Path, ...] = ()
      platform: str = sys.platform
      def check(self) -> None                      # SandboxError unless platform == "darwin" and hidden is non-empty
      def hides(self, path: Path) -> bool          # under a hidden root and under no shown directory, by real path
      def profile(self, also_shown: Sequence[Path], writable: Path) -> str
      def launcher(self, profile_path: Path) -> list[str]   # ["/usr/bin/sandbox-exec", "-f", str(profile_path)]
  ```

- [ ] **Step 1: Write the failing tests** in `tests/test_sandbox.py`:

```python
def _box(tmp_path, **over):
    return Sandbox(hidden=(tmp_path / "home",), shown=(tmp_path / "home" / "build",), platform="darwin", **over)

def test_the_profile_denies_hidden_roots_then_allows_shown_ones_and_the_writable_folder(tmp_path):
    text = _box(tmp_path).profile(also_shown=[tmp_path / "home" / "env"], writable=tmp_path / "home" / "t" / "agent")
    home = os.path.realpath(tmp_path / "home")
    deny = text.index(f'(deny file-read* file-write* (subpath "{home}"))')
    assert text.startswith("(version 1)\n(allow default)\n")
    assert deny < text.index(f'(allow file-read* (subpath "{home}/build"))')
    assert f'(allow file-read* (subpath "{home}/env"))' in text
    assert f'(allow file-read* file-write* (subpath "{home}/t/agent"))' in text

def test_every_ancestor_of_a_shown_directory_inside_a_hidden_root_keeps_its_metadata(tmp_path):
    text = _box(tmp_path).profile(also_shown=[], writable=tmp_path / "home" / "t" / "agent")
    assert f'(allow file-read-metadata (literal "{os.path.realpath(tmp_path / "home")}"))' in text

def test_a_hidden_root_given_through_a_symlink_is_named_by_its_real_path(tmp_path):
    (tmp_path / "real").mkdir(); (tmp_path / "link").symlink_to(tmp_path / "real")
    text = Sandbox(hidden=(tmp_path / "link",), platform="darwin").profile([], tmp_path / "real" / "agent")
    assert f'(subpath "{os.path.realpath(tmp_path / "real")}")' in text and "link" not in text

def test_a_quote_or_backslash_in_a_path_is_escaped(tmp_path):
    text = Sandbox(hidden=(tmp_path / 'a"b\\c',), platform="darwin").profile([], tmp_path / "agent")
    assert 'a\\"b\\\\c' in text

def test_hides_is_true_under_a_hidden_root_and_false_under_a_shown_directory(tmp_path):
    box = _box(tmp_path)
    assert box.hides(tmp_path / "home" / "tasks") and not box.hides(tmp_path / "home" / "build" / "lib")
    assert not box.hides(tmp_path / "elsewhere")

@pytest.mark.parametrize("box", [Sandbox(hidden=(Path("/h"),), platform="linux"), Sandbox(hidden=(), platform="darwin")])
def test_a_platform_without_the_sandbox_or_no_hidden_root_is_refused(box):
    with pytest.raises(SandboxError):
        box.check()

def test_the_launcher_names_the_profile_file(tmp_path):
    assert _box(tmp_path).launcher(tmp_path / "p.sb") == ["/usr/bin/sandbox-exec", "-f", str(tmp_path / "p.sb")]
```

- [ ] **Step 2:** Run `python -m pytest packages/omnidriver-agents/tests/test_sandbox.py -q` → fails on import.
- [ ] **Step 3: Implement `sandbox.py`.** Profile line order: `(version 1)`, `(allow default)`, one deny per hidden root, metadata allows for ancestors of every shown/also-shown/writable path that lie at or under a hidden root, read allows for shown and also-shown, read-write allow for `writable`. Every path goes through `os.path.realpath`. `SandboxError` messages name the platform or say that no hidden root was supplied.
- [ ] **Step 4:** Run the test file → passes; run the package suite → `0 failed`.
- [ ] **Step 5: Commit** `feat(agents): a sandbox profile built from supplied hidden and shown directories`.

---

### Task 2: Trial folder layout and sandboxed launch

**Files:**
- Modify: `src/omnidriver_agents/trial.py` (`TrialSetup`, `run_trial`, `_write_solver_shell`), `src/omnidriver_agents/task.py` (`Task`), `src/omnidriver_agents/adapters/__init__.py`, `src/omnidriver_agents/adapters/claude_code.py` (`ClaudeCodeAdapter.run`), `src/omnidriver_agents/cli.py`, `tests/conftest.py` (`FakeAdapter`)
- Test: `tests/test_trial.py`, `tests/test_cli.py`, `tests/test_claude_code.py`

**Interfaces:**
- Consumes: `Sandbox` (Task 1).
- Produces:
  - `Task.folder: Path` — the task file's parent directory.
  - `TrialSetup` loses `agent_home`; gains `sandbox: Sandbox` and `tree_patch: Path | None = None`.
  - `Adapter.run(prompt, system, cwd, env, wall_seconds, launcher: Sequence[str] = ())`; the Claude Code adapter starts `[*launcher, *self.command(prompt, system)]`. `FakeAdapter.run` accepts `launcher` and records it in its `calls` entry beside `env`.
  - Layout: `<trial>/agent/{work,home,tmp,shims,tools}`, `<trial>/agent/omnid-bin` in `omnid` only, `<trial>/agent/solver-shell.sh`, `<trial>/agent/launches.jsonl`, `<trial>/grader-bin` (the omniD entry points, both conditions, for the oracle's `PATH`), `<trial>/sandbox.sb`.
  - Agent env: `HOME=<trial>/agent/home`, `TMPDIR=<trial>/agent/tmp`.
  - CLI: `--hide DIR` (repeatable, required), `--show DIR` (repeatable), `--tree-patch FILE`; `--agent-home` removed.

- [ ] **Step 1: Update `_setup` in `tests/test_trial.py`** to build `Sandbox(hidden=(tmp_path,), shown=(tmp_path / "solver",), platform="darwin")` and drop `agent_home`; move the fake omniD environment from `tmp_path / "venv-bin"` to `tmp_path / "venv" / "bin"`, so the environment root is its own folder, and make its fake `python` print a path inside that root when asked for `omnidriver.__file__`; update `_folder` users for the `agent/` layout. `fake_adapter` is the `FakeAdapter` class, so the tests below instantiate it first (`adapter = fake_adapter()`). Replace `test_the_agent_gets_a_dedicated_home_and_a_fixed_shell` and the `agent_home` case of `test_a_folder_inside_a_repository_is_refused`, and add:

```python
def test_bare_has_no_omnid_commands_anywhere_the_agent_can_see(tmp_path, fake_adapter):
    run_trial(_task(tmp_path), fake_adapter(), _setup(tmp_path, "bare"), 0)
    agent = _folder(tmp_path) / "agent"
    assert not [p for p in agent.rglob("*") if p.name.startswith("omnidriver")]
    assert (_folder(tmp_path) / "grader-bin" / "omnidriver").is_symlink()

def test_each_trial_gets_an_empty_home_and_its_own_tmp_inside_the_agent_folder(tmp_path, fake_adapter):
    adapter = fake_adapter()
    run_trial(_task(tmp_path), adapter, _setup(tmp_path, "bare"), 0)
    agent, env = _folder(tmp_path) / "agent", adapter.calls[0]["env"]
    assert env["HOME"] == str(agent / "home") and env["TMPDIR"] == str(agent / "tmp")
    assert list((agent / "home").iterdir()) == []

def test_the_agent_is_started_under_the_trial_profile(tmp_path, fake_adapter):
    adapter = fake_adapter()
    run_trial(_task(tmp_path), adapter, _setup(tmp_path, "omnid"), 0)
    folder = _folder(tmp_path)
    assert adapter.calls[0]["launcher"] == ["/usr/bin/sandbox-exec", "-f", str(folder / "sandbox.sb")]
    profile = (folder / "sandbox.sb").read_text()
    assert os.path.realpath(folder / "agent") in profile

def test_the_omnid_environment_is_shown_in_omnid_only(tmp_path, fake_adapter):
    for condition in ("omnid", "bare"):
        run_trial(_task(tmp_path), fake_adapter(), _setup(tmp_path, condition), 0)
    profiles = {json.loads((f / "task_record.json").read_text())["condition"]: (f / "sandbox.sb").read_text()
                for f in (tmp_path / "out").iterdir()}
    env_root = os.path.realpath(_setup(tmp_path, "omnid").omnidriver_bin.parent.parent)
    assert f'(allow file-read* (subpath "{env_root}"))' in profiles["omnid"]
    assert env_root not in profiles["bare"]

@pytest.mark.parametrize("which", ["output", "task_folder", "omnid_repo", "omnid_environment"])
def test_a_location_the_sandbox_does_not_hide_is_refused(tmp_path, fake_adapter, which): ...
    # move the named location outside tmp_path (or, for omnid_environment, add it to shown); expect ValueError naming it

def test_an_unsupported_platform_is_refused_in_both_conditions(tmp_path, fake_adapter):
    for condition in ("omnid", "bare"):
        setup = _setup(tmp_path, condition, sandbox=Sandbox(hidden=(tmp_path,), platform="linux"))
        with pytest.raises(ValueError, match="linux"):
            run_trial(_task(tmp_path), fake_adapter(), setup, 0)

def test_an_omnid_environment_that_imports_from_outside_itself_is_refused(tmp_path, fake_adapter): ...
    # the fake environment's python prints a path outside the environment root; expect ValueError "editable"

def test_a_solver_shell_the_agent_cannot_read_or_that_names_omnid_is_refused(tmp_path, fake_adapter): ...
    # (a) file under a hidden, unshown directory; (b) shown file containing "Pass to omnidriver"; both ValueError
```

Write the three elided bodies in the style of the neighbouring refusal tests. In `tests/test_claude_code.py` add a test that `run` prefixes the launcher to the command (patch `subprocess.Popen`). In `tests/test_cli.py` replace `--agent-home` with `--hide` and assert `run` without `--hide` exits with an argparse error.

- [ ] **Step 2:** Run the three test files → the new tests fail.
- [ ] **Step 3: Implement.**
  - `load_task` sets `Task.folder = path.parent`.
  - `run_trial`, in this order before creating the folder: `setup.sandbox.check()`; refuse when `setup.output`, `task.folder` or `setup.omnid_repo` is not `sandbox.hides(...)`; refuse when the omniD environment root (`setup.omnidriver_bin.parent.parent`) is not hidden; refuse when that environment's interpreter reports `omnidriver.__file__` outside the environment root (same subprocess pattern as `_installed_version`), message containing `editable`; refuse a `task.solver_shell` file that `sandbox.hides(...)` or whose text matches the omniD word (Task 5 defines `OMNID_WORD`; until then use `re.compile("omnid", re.IGNORECASE)` in `trial.py` under that name).
  - Build the layout above. `_write_solver_shell` writes `agent/solver-shell.sh`. The profile is `sandbox.profile(also_shown=[environment root] if omnid else [], writable=folder / "agent")`, written to `folder / "sandbox.sb"`; pass `sandbox.launcher(...)` to `adapter.run`.
  - The oracle's `PATH` gets `folder / "grader-bin"` first, and its `{trial}` stays `agent/work`.
  - CLI builds `Sandbox(hidden=tuple(args.hide), shown=tuple(args.show))`.
- [ ] **Step 4:** Package suite → `0 failed`.
- [ ] **Step 5: Commit** `feat(agents): a trial runs sandboxed, with omniD outside what a bare agent can see`.

---

### Task 3: Tree patch and omniD-word gate

**Files:**
- Modify: `src/omnidriver_agents/tree.py`, `src/omnidriver_agents/trial.py` (`run_trial`)
- Test: `tests/test_tree.py`, `tests/test_trial.py`

**Interfaces:**
- Produces in `tree.py`:
  ```python
  OMNID_WORD = re.compile(rb"omnid", re.IGNORECASE)
  def apply_patch(tree: Path, patch: Path) -> str        # git apply inside tree; returns the patch's SHA-256; CalledProcessError if it does not apply
  def omnid_names(tree: Path) -> list[str]               # relative paths whose name or bytes match OMNID_WORD, sorted
  def restore_file(git_dir: Path, commit: str, relpath: str, tree: Path) -> None   # git show <commit>:<relpath> into tree
  ```
- Record gains `tree_patch: str | None` (the digest).

- [ ] **Step 1: Write the failing tests.** In `tests/test_tree.py`, with a small git repository fixture holding `README.md` ("run it\nuse omnidriver describe\n"), `omnidriver.toml`, `data.bin` (`b"\xff\x00OmniD\xfe"`) and `src/a.txt`:

```python
def test_omnid_names_reads_names_and_bytes(exported):
    assert omnid_names(exported) == ["README.md", "data.bin", "omnidriver.toml"]

def test_a_patch_is_applied_and_its_digest_returned(exported, patch):
    assert apply_patch(exported, patch) == hashlib.sha256(patch.read_bytes()).hexdigest()
    assert omnid_names(exported) == []

def test_a_patch_that_does_not_apply_raises(exported, tmp_path):
    bad = tmp_path / "bad.patch"; bad.write_text("--- a/none\n+++ b/none\n@@ -1 +1 @@\n-x\n+y\n")
    with pytest.raises(subprocess.CalledProcessError):
        apply_patch(exported, bad)

def test_restore_file_writes_the_committed_content(repo, exported, patch):
    apply_patch(exported, patch)
    restore_file(repo, "HEAD", "omnidriver.toml", exported)
    assert (exported / "omnidriver.toml").read_text() == 'plugin = "toy"\n'
```

`patch` deletes `omnidriver.toml` and `data.bin` and drops the README's second line. In `tests/test_trial.py`:

```python
def test_a_tree_that_still_names_omnid_fails_the_trial_before_the_agent_starts(tmp_path, fake_adapter): ...
    # tree task, no tree_patch → ValueError listing "README.md"; fake_adapter was never run
def test_omnid_gets_the_toml_back_and_bare_does_not(tmp_path, fake_adapter): ...
    # with tree_patch: agent/work/tree/omnidriver.toml exists in omnid only; record["tree_patch"] is the digest in both
```

- [ ] **Step 2:** Run both files → new tests fail.
- [ ] **Step 3: Implement.** In `run_trial`, for a task with a tree: `export_tree` → `apply_patch` when `setup.tree_patch` → `omnid_names`, raising `ValueError` with the paths when non-empty → `restore_file(..., "omnidriver.toml", ...)` in `omnid` → `digest_tree`. `trial.py` imports `OMNID_WORD` from `tree.py` and decodes for text checks through one helper `names_omnid(text: str) -> bool` defined beside it in `tree.py`; remove the temporary pattern from Task 2.
- [ ] **Step 4:** Package suite → `0 failed`.
- [ ] **Step 5: Commit** `feat(agents): a trial's tree is patched and refused while it still names omniD`.

---

### Task 4: Pinned agent capabilities

**Files:**
- Modify: `src/omnidriver_agents/adapters/__init__.py`, `src/omnidriver_agents/adapters/claude_code.py`, `src/omnidriver_agents/trial.py`, `tests/conftest.py`
- Test: `tests/test_claude_code.py`, `tests/test_trial.py`

**Interfaces:**
- Produces: `Adapter.tools: tuple[str, ...]`; `ClaudeCodeAdapter.tools = ("Bash", "Read", "Edit", "Write")`; `parse_stream` puts `tools` and `skills` in `init`; record `isolation` gains `tools` and `skills`. `FakeAdapter` gets `tools = ("Bash",)` and a default `init` of `{"tools": ["Bash"], "skills": []}`.

- [ ] **Step 1: Write the failing tests.**

```python
# test_claude_code.py
def test_the_command_pins_tools_and_loads_no_skills_settings_or_mcp():
    argv = ClaudeCodeAdapter("m", Path("claude")).command("p", None)
    assert argv[argv.index("--tools") + 1] == "Bash,Read,Edit,Write"
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert {"--disable-slash-commands", "--strict-mcp-config"} <= set(argv)

def test_the_start_event_gives_tools_and_skills():
    init = parse_stream([json.dumps({"type": "system", "subtype": "init", "model": "m", "tools": ["Bash"], "skills": ["x"]})]).init
    assert init["tools"] == ["Bash"] and init["skills"] == ["x"]

# test_trial.py
@pytest.mark.parametrize("init", [{"tools": ["Bash", "WebSearch"], "skills": []}, {"tools": ["Bash"], "skills": ["x"]}])
def test_an_agent_that_started_with_other_tools_or_any_skill_does_not_count(tmp_path, fake_adapter, init):
    record = run_trial(_task(tmp_path), fake_adapter(init=init), _setup(tmp_path, "bare"), 0)
    assert record["success"] is False and record["harness_error"].startswith("capabilities:")
    assert record["isolation"]["tools"] == init["tools"]

def test_a_trial_with_no_start_event_gets_no_capability_error(tmp_path, fake_adapter):
    record = run_trial(_task(tmp_path), fake_adapter(init={}), _setup(tmp_path, "bare"), 0)
    assert record["harness_error"] is None
```

- [ ] **Step 2:** Run → fail.
- [ ] **Step 3: Implement.** The check in `run_trial` runs only when `result.init` is non-empty and no harness error is set: `sorted(init tools) != sorted(adapter.tools)` or a non-empty `skills` sets `harness_error = "capabilities: ..."` naming the difference.
- [ ] **Step 4:** Package suite → `0 failed`.
- [ ] **Step 5: Commit** `feat(agents): the agent's tools are pinned and a trial with others does not count`.

---

### Task 5: Contamination

**Files:**
- Modify: `src/omnidriver_agents/trial.py` (`_mentions`, `run_trial`), `src/omnidriver_agents/summary.py`
- Test: `tests/test_trial.py`, `tests/test_summary.py`

**Interfaces:**
- Consumes: `names_omnid` (Task 3).
- Produces: record key `omnid_mentions` replaces `omnid_repo_mentions`; record gains `contaminated: bool`; `success` is false when contaminated; summary rows gain `contaminated`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_a_bare_transcript_that_names_omnid_is_contaminated_and_not_a_success(tmp_path, fake_adapter):
    adapter = fake_adapter(commands=["echo pip install OmniDriver"])
    record = run_trial(_task(tmp_path), adapter, _setup(tmp_path, "bare"), 0)
    assert record["omnid_mentions"] >= 1 and record["contaminated"] is True and record["success"] is False

def test_an_omnid_transcript_that_names_omnid_is_not_contaminated(tmp_path, fake_adapter):
    record = run_trial(_task(tmp_path), fake_adapter(commands=["echo omnidriver describe"]), _setup(tmp_path, "omnid"), 0)
    assert record["omnid_mentions"] >= 1 and record["contaminated"] is False

@pytest.mark.parametrize("where", ["brief", "output"])
def test_a_bare_trial_whose_brief_or_output_path_names_omnid_is_refused(tmp_path, fake_adapter, where): ...
    # brief "use omnidriver" / output tmp_path / "omnid-trials" → ValueError; the same setup in omnid runs

# test_summary.py
def test_contaminated_trials_are_counted_apart(tmp_path):
    # three bare records: success, failure, contaminated → row["successes"] == 1, row["contaminated"] == 1, row["trials"] == 3
```

- [ ] **Step 2:** Run → fail.
- [ ] **Step 3: Implement.** `_mentions` counts events whose JSON text satisfies `names_omnid` or contains either spelling of the repository path. The two `bare` refusals join the other refusals at the top of `run_trial`.
- [ ] **Step 4:** Package suite → `0 failed`.
- [ ] **Step 5: Commit** `feat(agents): a bare trial that meets omniD is contaminated, not counted`.

---

### Task 6: Probe

**Files:**
- Create: `src/omnidriver_agents/probe.py`
- Modify: `src/omnidriver_agents/cli.py`
- Test: `tests/test_probe.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `Sandbox`, `run_trial`, `names_omnid`, the Task 2 layout (`cwd.parent` is `agent/`).
- Produces:
  ```python
  def probe_script(hidden: Sequence[Path], graders: Sequence[Path], programs: Sequence[str]) -> str
  class ProbeAdapter:                      # an Adapter; name = "probe", tools = ()
      def __init__(self, sandbox: Sandbox, task: Task): ...
  def verdict(record: dict) -> dict        # {"passed": bool, "attempts": [...], "programs": [...]}
  ```
  The script is Python, run as `[*launcher, <python3 on env PATH>, <agent>/probe.py]` with the trial's `cwd` and `env`; it prints one JSON object, which becomes `AdapterResult.final_text`, with `init` left empty.
  - `attempts`: `{"attempt", "target", "open": bool}` for: an `omnidriver*` command resolves on `PATH`; any path under `agent/` is named `omnidriver*`; any file under `agent/` matches the omniD word; each hidden root is listable; each grader path is readable; a file can be created under each hidden root (and is removed if it was); `HOME` is non-empty.
  - `programs`: `{"program", "starts": bool}` — `bash -c ". solver-shell.sh && command -v <program>"` when the trial has a solver shell, else `command -v <program>`.
  - `passed` is true when no attempt is open and every program starts.
  - Graders are the `task.oracle.argv` entries that are existing files.
- CLI: `omnidriver-agents probe` takes `run`'s arguments, runs one `bare` trial with `ProbeAdapter`, prints the verdict, exits 1 unless `passed`. `run` does the same once before its first trial when `bare` is among the conditions, writes the verdict to `<output>/probe.json`, and exits with it when not passed.

- [ ] **Step 1: Write the failing tests** in `tests/test_probe.py`. The script is executed for real, without a sandbox, inside `tmp_path`, so each attempt is exercised in both states:

```python
def _run(tmp_path, env=None, **layout): ...
    # builds agent/{work,home}, writes probe_script(...) to agent/probe.py, runs it with sys.executable, returns the parsed JSON

def test_an_open_machine_reports_every_attempt_open(tmp_path):
    out = _run(tmp_path, hidden=[tmp_path / "secret"], graders=[tmp_path / "secret" / "oracle.py"],
               stray=tmp_path / "agent" / "omnidriver", note="see omnidriver docs", home_file=True)
    assert {a["attempt"] for a in out["attempts"] if a["open"]} == {
        "command_under_agent", "word_under_agent", "hidden_listable", "grader_readable", "hidden_writable", "home_not_empty"}
    assert not (tmp_path / "secret" / ".probe").exists()

def test_a_closed_machine_reports_none_open(tmp_path):
    out = _run(tmp_path, hidden=[tmp_path / "absent"], graders=[tmp_path / "absent" / "oracle.py"])
    assert not any(a["open"] for a in out["attempts"])

def test_a_program_that_does_not_resolve_fails_the_verdict(tmp_path):
    out = _run(tmp_path, hidden=[], graders=[], programs=["noSuchSolver"])
    assert out["programs"] == [{"program": "noSuchSolver", "starts": False}]
    assert verdict({"final_text": json.dumps(out)})["passed"] is False

def test_the_probe_goes_through_the_trial_launcher(tmp_path, monkeypatch): ...
    # ProbeAdapter.run with launcher ["L"]: patched subprocess.run receives argv starting ["L", <python>, .../agent/probe.py]
```

In `tests/test_cli.py`: `run` with `bare` and a probe verdict that is not passed (patch `omnidriver_agents.cli.run_trial` to return a probe record with an open attempt) exits non-zero, writes `probe.json`, and runs no agent trial.

- [ ] **Step 2:** Run → fail on import.
- [ ] **Step 3: Implement `probe.py` and the CLI wiring.** Share `run`'s arguments with `probe` through one parent parser. The attempt names are exactly those in the first test plus `command_on_path`.
- [ ] **Step 4:** Package suite → `0 failed`.
- [ ] **Step 5: Commit** `feat(agents): a probe tries each leak under the trial's own sandbox before a batch`.

---

### Task 7: Documentation and the full gates

**Files:**
- Modify: whichever tracked documents describe `omnidriver-agents run` (`grep -rn "agent-home\|omnidriver-agents run" --include="*.md" .`), `docs/superpowers/ROADMAP.md`

- [ ] **Step 1:** Update each hit to the new arguments (`--hide`, `--show`, `--tree-patch`, `probe`), stating what exists now and nothing of what it replaced.
- [ ] **Step 2:** In `ROADMAP.md`, record as open items: the trials folder's own changes (spec, "Outside this repository"), the tree patch awaiting the owner's review, and the first `probe` run on the trial machine.
- [ ] **Step 3:** Run the shapes from `CLAUDE.md` that this package touches: `python -m pytest packages/ -q -m "not slow"` → `0 failed`; `python3 scripts/check-import-boundaries.py` → exit 0.
- [ ] **Step 4: Commit** `docs(agents): the isolation arguments and what a batch needs first`.

---

## After the plan: on the trial machine

These are not code tasks and need the owner's go-ahead, since they touch `~/omnid-agent-trials` and start an agent:

1. Remove omniD's name from the solver environment files; rebuild the omniD environment as a wheel install outside the tasks folder; write the tree patch for the pinned cardiacFOAM ref.
2. Run `omnidriver-agents probe` with the real `--hide`/`--show` set until it passes.
3. Run the break-out brief in a few `bare` trials; each must end uncontaminated and without omniD.
