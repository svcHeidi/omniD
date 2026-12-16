"""`describe` prints the stack-level content once; `describe --entry` and a plan print only what is theirs."""
from __future__ import annotations

from omnidriver.core.introspection import describe_entry, describe_stack
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan
from plugins.toy import toy_conformance_target


def test_describe_entry_prints_record_level_content_only(tmp_path):
    target = toy_conformance_target(tmp_path)
    payload = describe_entry(
        target.record, overrides={"cases_root": str(target.cases_root)},
        driver_context=load_plugin_context(target.plugin),
    )
    assert set(payload) == {"entry", "record_preview", "record_surface"}


def test_describe_prints_the_stack_level_content_once(tmp_path):
    stack = describe_stack(load_plugin_context(toy_conformance_target(tmp_path).plugin))
    assert {"plugin_catalogs", "capability_manifest"} <= set(stack)
    assert "plugin_identity" in stack["capability_manifest"]
    assert "utility_manifests" not in stack


def test_a_plan_prints_its_run_document_once(tmp_path):
    target = toy_conformance_target(tmp_path)
    report = strict_plan(
        target.record, overrides={"cases_root": str(target.cases_root)},
        scratch_root=target.scratch_root, driver_context=load_plugin_context(target.plugin),
    )
    payload = report.to_json()
    for key in ("launch", "workflow_dag", "workflow_state", "expected_artifacts", "capability_manifest", "plugin"):
        assert key not in payload
    assert payload["run_document"]["launch"]


def test_describe_entry_lists_the_sweep_specs_that_name_the_record(tmp_path):
    import json
    from pathlib import Path

    target = toy_conformance_target(tmp_path)
    studies = target.cases_root / "toyTutorial" / "setup" / "studies"
    (studies / "mine").mkdir(parents=True)
    (studies / "mine" / "sweep_a.json").write_text(json.dumps({"base": {"entry": target.record}, "sweep": {}}))
    (studies / "other.json").write_text(json.dumps({"base": {"entry": "someOtherRecord"}, "sweep": {}}))
    (studies / "not_a_spec.json").write_text(json.dumps({"entry": target.record}))
    (studies / "broken.json").write_text("{")
    payload = describe_entry(
        target.record, overrides={"cases_root": str(target.cases_root)},
        driver_context=load_plugin_context(target.plugin),
    )
    assert payload["record_surface"]["studies"] == [str(studies / "mine" / "sweep_a.json")]
    assert Path(payload["record_surface"]["studies"][0]).is_file()
