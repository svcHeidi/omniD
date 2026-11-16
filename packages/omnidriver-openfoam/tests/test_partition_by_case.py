"""The OpenFOAM layer sorts a document's keys by the case's state: active, reachable by what would switch them on,
or ruled out by a selector the record fixes."""
from __future__ import annotations

from omnidriver.core.contracts.dictionary import DictEntry
from omnidriver.core.plugin_interface import KeyPartition, ReachableGroup
from omnidriver.openfoam.case_rules import judge_entry
from omnidriver.openfoam.record_key_validation import listed_entry, partition_by_case

DOCUMENT = "constant/props"


def _entry(path: str, **relations) -> DictEntry:
    return DictEntry(driver_path=path, description=path, value_kind="word", **relations)


def _partition(entries, **kwargs) -> KeyPartition:
    by_path = {entry.driver_path: entry for entry in entries}
    listed = KeyPartition(active=tuple(listed_entry(DOCUMENT, path, entry) for path, entry in by_path.items()))
    return partition_by_case(listed, document=DOCUMENT, entries=by_path, **kwargs)


def _groups(partition: KeyPartition) -> dict[str, ReachableGroup]:
    return {group.name: group for group in partition.reachable}


def test_a_selector_failure_rules_out_and_any_other_unmet_predicate_is_reachable():
    a = _entry("A", applicable_when={"sel": "s1", "m": ("x",)})
    b = _entry("B", applicable_when={"sel": "s2"})
    partition = _partition((a, b), selectors=("sel",), context={"sel": "s1", "m": "y"})
    assert [item["key"] for item in partition.ruled_out] == ["B"]
    assert partition.ruled_out_why and "sel" in partition.ruled_out_why[0]
    assert [item["key"] for item in _groups(partition)["when:m=x"].keys] == ["A"]
    assert _groups(partition)["when:m=x"].enabled_by == {"m": ["x"]}
    assert partition.active == ()


def test_a_key_under_an_absent_block_is_reachable_by_that_block():
    partition = _partition((_entry("net.<name>.cv"),), context={"m": "y"})
    group = _groups(partition)["block:net"]
    assert group.enabled_by == {"block": "net"}
    assert [item["key"] for item in group.keys] == ["net.<name>.cv"]


def test_a_virtual_predicate_is_shown_as_what_sets_it():
    partition = _partition(
        (_entry("cv", applicable_when={"$net_present": True}),),
        context={"m": "y"}, virtual_sources={"$net_present": {"block": "net"}},
    )
    (group,) = partition.reachable
    assert group.enabled_by == {"block": "net"} and "$" not in group.name


def test_a_key_forbidden_by_a_held_value_is_reachable_by_changing_it():
    partition = _partition((_entry("k", forbidden_when={"m": "y"}),), context={"m": "y"})
    (group,) = partition.reachable
    assert group.enabled_by == {"m": {"not": "y"}} and group.name == "when:m!=y"


def test_a_template_held_twice_is_one_active_key_with_a_value_per_instance():
    partition = _partition((_entry("ecg.<name>.solver"),), context={"ecg.a.solver": "p", "ecg.b.solver": "q"})
    (item,) = partition.active
    assert item["key"] == "ecg.<name>.solver" and item["value"] == {"a": "p", "b": "q"}


def test_an_unreadable_document_leaves_its_keys_active():
    by_path = {"A": _entry("A", applicable_when={"sel": "s2"})}
    listed = KeyPartition(active=(listed_entry(DOCUMENT, "A", by_path["A"]),))
    assert partition_by_case(listed, document=DOCUMENT, entries=by_path, selectors=("sel",)) == listed


def test_another_documents_keys_are_untouched():
    entry = _entry("A", applicable_when={"sel": "s2"})
    other = {"document": "constant/other", "key": "A", "driver_path": "A"}
    listed = KeyPartition(active=(other,))
    partitioned = partition_by_case(
        listed, document=DOCUMENT, entries={"A": entry}, selectors=("sel",), context={"sel": "s1"},
    )
    assert partitioned == listed


def test_a_predicate_on_an_absent_key_sees_its_catalogued_default():
    selector = DictEntry(driver_path="kind", description="", value_kind="enum", enum_values=("a", "b"), default="a")
    partition = _partition((selector, _entry("x", applicable_when={"kind": "a"})), context={"m": "y"})
    assert [item["key"] for item in partition.active] == ["kind", "x"]


def test_a_judgement_names_the_unmet_predicate_in_the_cases_own_spelling():
    judged = judge_entry(_entry("$SCOPE.k", applicable_when={"$SCOPE.mode": ("on",)}), {"mode": "off"})
    assert judged.unmet == {"mode": ["on"]} and judged.absent_block is None and judged.value is None


def test_a_key_whose_predicate_lies_under_an_absent_block_is_reachable_by_that_block():
    partition = _partition(
        (_entry("net.<name>.solver", applicable_when={"net.<name>.mode": "x"}),), context={"m": "y"},
    )
    (group,) = partition.reachable
    assert group.name == "block:net" and group.enabled_by == {"block": "net"}


def test_a_key_under_a_held_instance_is_grouped_by_its_unmet_predicate():
    partition = _partition(
        (_entry("net.<name>.solver", applicable_when={"net.<name>.mode": "x"}),), context={"net.a.mode": "y"},
    )
    (group,) = partition.reachable
    assert group.name == "when:net.<name>.mode=x"


def test_a_selector_rules_out_a_key_under_an_absent_block():
    partition = _partition((_entry("net.<name>.cv", applicable_when={"sel": "s2"}),), selectors=("sel",), context={"sel": "s1"})
    assert [item["key"] for item in partition.ruled_out] == ["net.<name>.cv"] and not partition.reachable


def test_a_key_under_an_absent_block_keeps_every_condition_outside_that_block():
    partition = _partition(
        (_entry("het.k", applicable_when={"$supported": True, "het.mode": "x", "m": ("x",)}),),
        context={"m": "y"}, virtual_sources={"$supported": {"model": ["B", "C"]}},
    )
    (group,) = partition.reachable
    assert group.enabled_by == {"block": "het", "m": ["x"], "model": ["B", "C"]}
    assert group.name == "block:het;m=x;model=B|C"


def test_a_virtual_predicate_set_by_the_absent_block_itself_is_dropped():
    partition = _partition(
        (_entry("net.k", applicable_when={"$net_present": True}),),
        context={"m": "y"}, virtual_sources={"$net_present": {"block": "net"}},
    )
    (group,) = partition.reachable
    assert group.enabled_by == {"block": "net"} and group.name == "block:net"


def test_two_predicates_on_one_key_switch_it_on_where_both_hold():
    partition = _partition(
        (_entry("k", applicable_when={"$v": True, "m": ("x", "z")}),),
        context={"m": "y"}, virtual_sources={"$v": {"m": ["w", "z"]}},
    )
    (group,) = partition.reachable
    assert group.enabled_by == {"m": ["z"]} and group.name == "when:m=z"


def test_a_value_list_less_a_forbidden_value_is_what_switches_a_key_on():
    partition = _partition(
        (_entry("k", applicable_when={"$v": True}, forbidden_when={"m": "y"}),),
        context={"m": "y"}, virtual_sources={"$v": {"m": ["y", "z"]}},
    )
    (group,) = partition.reachable
    assert group.enabled_by == {"m": ["z"]}


def test_two_predicates_no_value_meets_rule_the_key_out_naming_the_conflict():
    partition = _partition(
        (_entry("k", applicable_when={"$v": True, "m": ("x",)}), _entry("free")),
        context={"m": "y"}, virtual_sources={"$v": {"m": ["z"]}},
    )
    assert [item["key"] for item in partition.ruled_out] == ["k"]
    assert not partition.reachable
    (why,) = partition.ruled_out_why
    assert "constant/props:k" in why and "'m'" in why and "x" in why and "z" in why


def test_a_held_empty_block_counts_as_present():
    partition = _partition(
        (_entry("stim.k", applicable_when={"$stim_present": True}),),
        context={"m": "y", "$stim_present": True}, virtual_sources={"$stim_present": {"block": "stim"}},
    )
    assert [item["key"] for item in partition.active] == ["stim.k"] and not partition.reachable


def test_a_judgement_counts_an_empty_block_the_case_holds_as_present():
    entry = _entry("stim.k")
    assert judge_entry(entry, {"m": "y"}).absent_block == "stim"
    assert judge_entry(entry, {"m": "y"}, empty_blocks=frozenset({"stim"})).absent_block is None


def test_a_templated_value_leaves_out_the_literal_siblings_the_catalogue_names():
    partition = _partition(
        (_entry("table.default"), _entry("table.<term>")),
        context={"table.default": "a", "table.ddt(V)": "b"},
    )
    values = {item["key"]: item["value"] for item in partition.active}
    assert values == {"table.default": "a", "table.<term>": {"ddt(V)": "b"}}
