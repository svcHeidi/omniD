import json

from omnidriver_agents.summary import summarize


def _record(folder, **over):
    folder.mkdir(parents=True)
    record = {"task": "t", "adapter": "fake", "condition": "omnid", "success": True, "seconds": 10, "turns": 2,
              "cost_usd": 0.5, "launches": 1, "refusals": 0, "tree_before": "a", "tree_after": "a",
              "timed_out": False, "contaminated": False, "oracle": {"status": "passed"}, "harness_error": None}
    (folder / "task_record.json").write_text(json.dumps({**record, **over}))


def test_one_row_per_task_adapter_condition(tmp_path):
    for i, (ok, s) in enumerate([(True, 10), (False, 30), (True, 20)]):
        _record(tmp_path / f"opaque{i}", success=ok, seconds=s)
    [row] = summarize(tmp_path)
    assert (row["trials"], row["successes"], row["median_seconds"], row["cost_usd"]) == (3, 2, 20, 1.5)
    assert row["tree_changed"] == 0


def test_unknown_costs_timeouts_and_errors_are_counted(tmp_path):
    _record(tmp_path / "a")
    _record(tmp_path / "b", cost_usd=None, timed_out=True)
    _record(tmp_path / "c", oracle={"oracle_error": "x"}, success=False)
    _record(tmp_path / "d", harness_error="boom", success=False)
    [row] = summarize(tmp_path)
    assert (row["cost_usd"], row["cost_unknown"]) == (1.5, 1)
    assert (row["timeouts"], row["oracle_errors"], row["harness_errors"]) == (1, 1, 1)


def test_contaminated_trials_are_counted_apart(tmp_path):
    _record(tmp_path / "a", condition="bare")
    _record(tmp_path / "b", condition="bare", success=False)
    _record(tmp_path / "c", condition="bare", success=False, contaminated=True)
    [row] = summarize(tmp_path)
    assert (row["trials"], row["successes"], row["contaminated"]) == (3, 1, 1)


def test_the_medians_are_over_the_trials_that_are_neither_contaminated_nor_harness_errors(tmp_path):
    _record(tmp_path / "a", seconds=10, turns=2)
    _record(tmp_path / "b", seconds=30, turns=4, success=False)
    _record(tmp_path / "c", seconds=900, turns=90, success=False, contaminated=True)
    _record(tmp_path / "d", seconds=1, turns=0, success=False, harness_error="boom")
    [row] = summarize(tmp_path)
    assert (row["trials"], row["valid"], row["median_seconds"], row["median_turns"]) == (4, 2, 20, 3)


def test_a_group_with_no_valid_trial_has_no_median(tmp_path):
    _record(tmp_path / "a", success=False, harness_error="boom")
    [row] = summarize(tmp_path)
    assert (row["valid"], row["median_seconds"], row["median_turns"]) == (0, None, None)
