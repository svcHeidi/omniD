"""A record's keys in three tiers: active in light form, reachable by group, ruled out by count."""

from __future__ import annotations

import dataclasses
import json
from collections import Counter
from types import SimpleNamespace

import pytest

from omnidriver.core.plugin_interface import KeyPartition, ReachableGroup, driver_context
from omnidriver.core.runtime.record_surface import group_name, light_key, record_key_partition, record_surface
from omnidriver.core.tutorial_records import TutorialRecord, WorkflowStep

from cli_refusal import refusal
from plugins.toy import ToyProvider

_A = {"document": "d", "key": "a", "value_kind": "word", "description": "kept", "source_refs": ["src/a.C"]}
_B = {"document": "d", "key": "b", "value_kind": "scalar", "applicable_when": {"x": ["1"]}}
_C = {"document": "d", "key": "c", "value_kind": "word", "applicable_when": {"solver": ["other"]}}
_CATALOGUE = (_A, _B, _C)


class _Listing(ToyProvider):
    def get_record_key_catalog(self, case_root, *, driver_context):
        return _CATALOGUE

    def get_tutorial_records(self):
        return {"toyRecord": _record()}


class _Partitioning(_Listing):
    def partition_record_keys(self, partition, case_root):
        return dataclasses.replace(
            partition,
            active=tuple(e for e in partition.active if e["key"] == "a"),
            reachable=(*partition.reachable, ReachableGroup(name="when:x=1", enabled_by={"x": [1]}, keys=(_B,))),
            ruled_out=(*partition.ruled_out, _C),
            ruled_out_why=(*partition.ruled_out_why, "this case's own solver rules them out"),
        )


def _record() -> TutorialRecord:
    return TutorialRecord(
        name="toyRecord", native_case_relpath="toyRecord",
        workflow_steps=(WorkflowStep(step_id="solve", command=("touch", "marker")),),
    )


def _native(tmp_path):
    native = tmp_path / "cases" / "toyRecord"
    (native / "system").mkdir(parents=True)
    return native


def _surface(tmp_path, provider):
    context = driver_context(provider, source="test:partition")
    return record_surface(_record(), native_case_root=_native(tmp_path), driver_context=context)


def test_no_partitioning_provider_leaves_every_key_active(tmp_path):
    partition = record_key_partition(_native(tmp_path), driver_context=driver_context(_Listing(), source="test:listing"))
    assert partition.active == _CATALOGUE
    assert partition.reachable == partition.ruled_out == ()


def test_record_surface_prints_light_active_keys_reachable_groups_and_a_ruled_out_count(tmp_path):
    surface = _surface(tmp_path, _Partitioning())
    assert surface["keys"] == [light_key(_A)]
    assert surface["reachable"] == [{
        "group": "when:x=1", "enabled_by": {"x": [1]}, "count": 1,
        "catalog": ["catalog", "--entry", "toyRecord", "--group", "when:x=1"],
    }]
    assert surface["ruled_out"] == {
        "count": 1, "why": "this case's own solver rules them out", "catalog": ["catalog", "--entry", "toyRecord"],
    }


def test_a_record_the_stack_does_not_register_is_cataloged_by_its_case_folder(tmp_path):
    class _Unregistered(_Partitioning):
        def get_tutorial_records(self):
            return {}

    surface = _surface(tmp_path, _Unregistered())
    folder = str(tmp_path / "cases" / "toyRecord")
    assert surface["reachable"][0]["catalog"] == ["catalog", "--case", folder, "--group", "when:x=1"]
    assert surface["ruled_out"]["catalog"] == ["catalog", "--case", folder]


def test_a_stack_that_rules_nothing_out_prints_no_ruled_out_tier(tmp_path):
    surface = _surface(tmp_path, _Listing())
    assert surface["reachable"] == [] and "ruled_out" not in surface


class _Grouping:
    """A provider that moves ``keys`` into one group each and into a shared ``block:net`` group."""

    def __init__(self, plugin_id, keys, requires=(), catalogue=None):
        self.plugin_id = plugin_id
        self._profile = SimpleNamespace(requires=tuple(requires), case_files=())
        self._keys = keys
        if catalogue is not None:
            self.get_record_key_catalog = lambda case_root, *, driver_context: catalogue

    def get_profile(self):
        return self._profile

    def partition_record_keys(self, partition, case_root):
        moved = [e for e in partition.active if e["key"] in self._keys]
        return dataclasses.replace(
            partition,
            active=tuple(e for e in partition.active if e["key"] not in self._keys),
            reachable=(*partition.reachable, ReachableGroup(
                name="block:net", enabled_by={"block": "net"}, keys=tuple(reversed(moved)),
            ), *(ReachableGroup(name=f"when:k={e['key']}", enabled_by={"k": [e["key"]]}, keys=(e,)) for e in moved)),
        )


def test_groups_of_the_same_name_merge_across_providers_and_sort(tmp_path):
    from omnidriver.core.provider_stack import ProviderStack, order_providers

    layer = _Grouping("org.layer", {"c"}, catalogue=_CATALOGUE)
    solver = _Grouping("org.solver", {"a", "b"}, requires=("org.layer",))
    stack = ProviderStack(order_providers((layer, solver)))
    partition = record_key_partition(_native(tmp_path), driver_context=SimpleNamespace(stack=stack))
    assert [g.name for g in partition.reachable] == ["block:net", "when:k=a", "when:k=b", "when:k=c"]
    assert [e["key"] for e in partition.reachable[0].keys] == ["a", "b", "c"]
    assert partition.reachable[0].enabled_by == {"block": "net"}
    assert partition.active == ()


def test_light_key_drops_detail_and_empty_fields():
    entry = {
        "document": "d", "key": "k", "value_kind": "word", "menu": ["x", "y"],
        "description": "long prose", "menu_attributes": {"x": {"order": 1}}, "source_refs": ["src/k.C"],
        "notes": "a note", "unit": "", "validated": True, "default": None, "applicable_when": {"m": ["x"]},
    }
    assert light_key(entry) == {"document": "d", "key": "k", "value_kind": "word", "menu": ["x", "y"]}


def test_an_open_document_stays_active_and_says_so():
    assert light_key({"document": "d", "key": "<any>", "validated": False}) == {
        "document": "d", "key": "<any>", "validated": False,
    }


def test_every_key_is_in_exactly_one_tier(tmp_path):
    context = driver_context(_Partitioning(), source="test:partition")
    partition = record_key_partition(_native(tmp_path), driver_context=context)
    tiers = [*partition.active, *(e for g in partition.reachable for e in g.keys), *partition.ruled_out]
    assert Counter((e["document"], e["key"]) for e in tiers) == Counter((e["document"], e["key"]) for e in _CATALOGUE)


def test_the_same_case_gives_the_same_surface(tmp_path):
    native = _native(tmp_path)
    context = driver_context(_Partitioning(), source="test:partition")
    first, second = (
        json.dumps(record_surface(_record(), native_case_root=native, driver_context=context)) for _ in range(2)
    )
    assert first == second


def test_a_group_is_named_by_what_switches_it_on():
    assert group_name({"block": "net"}) == "block:net"
    assert group_name({"m": ["y", "x"], "a": "on"}) == "when:a=on;m=x|y"
    assert group_name({"m": {"not": "y"}}) == "when:m!=y"
    assert group_name({"m": {"not": ["b", "a"]}, "flag": [True]}) == "when:flag=true;m!=a|b"


def test_a_block_group_with_other_conditions_names_the_block_first():
    assert group_name({"block": "net", "m": ["x"]}) == "block:net;m=x"
    assert group_name({"m": {"not": "y"}, "block": "net", "a": ["on"]}) == "block:net;a=on;m!=y"


def test_two_groups_of_one_name_that_differ_in_what_switches_them_on_are_refused(tmp_path):
    from omnidriver.core.provider_stack import ProviderStack, order_providers

    class _Clashing(_Grouping):
        def partition_record_keys(self, partition, case_root):
            return dataclasses.replace(partition, reachable=(*partition.reachable, ReachableGroup(
                name="block:net", enabled_by={"block": "other"}, keys=(),
            )))

    layer = _Grouping("org.layer", {"c"}, catalogue=_CATALOGUE)
    solver = _Clashing("org.solver", set(), requires=("org.layer",))
    stack = ProviderStack(order_providers((layer, solver)))
    with pytest.raises(ValueError, match="block:net"):
        record_key_partition(_native(tmp_path), driver_context=SimpleNamespace(stack=stack))


@pytest.mark.parametrize(("argv", "refused"), [
    (["catalog", "--entry", "x", "--group", "g", "--document", "d"], "takes no --document/--key"),
    (["catalog", "--entry", "x", "--group", "g", "--key", "k"], "takes no --document/--key"),
    (["describe", "--entry", "x", "--group", "g"], "only valid with action=catalog"),
    (["catalog", "--group", "g"], "--entry or --case is required"),
])
def test_group_is_exclusive_with_document_and_key_and_valid_only_for_a_catalog_of_a_record(argv, refused, capsys):
    assert refused in refusal(capsys, argv)
