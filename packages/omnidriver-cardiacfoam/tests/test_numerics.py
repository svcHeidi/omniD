"""The numerics cardiacFOAM's own keys carry on their menu values: each claim with the source that states it, never as settled."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.cardiacfoam.numerics import (
    ODE_FIXED_STEP, SOLUTION_ALGORITHM, TIME_COUPLING_SCHEME, excerpt_diagnostics,
)

_KEYS = {
    "timeCouplingScheme": TIME_COUPLING_SCHEME, "solutionAlgorithm": SOLUTION_ALGORITHM, "ODESolver.solver": ODE_FIXED_STEP,
}
_ENTRIES = [
    (entry, key) for entry in CardiacFoamPlugin.get_dictionary_catalog().entries for key in _KEYS
    if entry.driver_path == key or entry.driver_path.endswith("." + key)
]


def test_each_numerics_key_carries_its_attributes_on_every_entry_that_offers_its_menu():
    assert {key for _, key in _ENTRIES} == set(_KEYS)
    for entry, key in _ENTRIES:
        assert entry.menu_attributes == _KEYS[key], entry.driver_path
        assert set(entry.menu_attributes) <= set(entry.enum_values)


@pytest.mark.parametrize("key,attributes", [(key, attrs) for key, table in _KEYS.items() for attrs in table.values()])
def test_a_claim_names_where_it_is_stated_and_is_not_settled(key, attributes):
    assert attributes["settled_by"] is None and attributes["stated_by"]
    assert {source["kind"] for source in attributes["stated_by"]} <= {"source", "inferred", "method"}
    assert all(isinstance(order, int) for order in attributes.get("formal_order", {}).values())


def _quoted() -> list[dict]:
    return [
        source for table in _KEYS.values() for attrs in table.values() for source in attrs["stated_by"] if source["kind"] == "source"
    ]


def _repository(tmp_path: Path, *, leave_out: tuple[str, ...] = ()) -> Path:
    """A repository holding each quoted line in the file its claim names, broken across lines as C++ breaks a long one,
    and returns the folder holding its source."""
    for source in _quoted():
        if source["excerpt"] in leave_out:
            continue
        path = tmp_path / source["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        head, _, tail = source["excerpt"].partition(" ")
        with path.open("a") as handle:
            handle.write(f"// a neighbouring line\n    {head}\n        {tail}\n")
    return tmp_path / "src"


def test_a_repository_holding_every_quoted_line_has_nothing_to_report(tmp_path):
    assert excerpt_diagnostics(_repository(tmp_path)) == ()


def test_a_quoted_line_the_source_no_longer_holds_is_a_warning_naming_its_claim(tmp_path):
    gone = "return IionOld_ + r*(IionOld_ - IionOldOld_);"
    [found] = excerpt_diagnostics(_repository(tmp_path, leave_out=(gone,)))
    assert (found.level, found.code, found.field) == ("warning", "plugin_numerics_excerpt_not_found", "timeCouplingScheme.sbdf2")
    assert found.detail == {
        "key": "timeCouplingScheme", "value": "sbdf2", "excerpt": gone, "file_found": True,
        "file": "src/electroModels/electroDomains/myocardiumDomain/myocardiumDomain.C",
    }


def test_a_file_the_supplied_repository_lacks_is_reported_for_every_line_quoted_from_it(tmp_path):
    source = _repository(tmp_path)
    readme = tmp_path / next(item["file"] for item in _quoted() if item["file"].endswith("README.md"))
    readme.unlink()
    [found] = excerpt_diagnostics(source)
    assert found.field == "timeCouplingScheme.godunov" and found.detail["file_found"] is False


def test_the_plugin_checks_the_claims_only_when_the_plan_supplies_the_source(tmp_path):
    plugin = CardiacFoamPlugin()
    variable = plugin.get_profile().cxx_mapping.source_root_variable
    _repository(tmp_path, leave_out=("domain.ionicCurrentForImplicitDiffusion()",))

    def plan(env):
        return plugin.get_plan_diagnostics(
            tmp_path, workflow_dag=None, env=env, scratch_root=None, driver_context=None,
        )

    assert [item.field for item in plan({variable: str(tmp_path / "tutorials")})] == ["timeCouplingScheme.sbdf2"]
    assert plan({}) == ()
    assert plan({variable: str(tmp_path / "elsewhere" / "tutorials")}) == ()


def test_the_descriptions_state_no_order_the_data_now_carries():
    for entry, key in _ENTRIES:
        assert not re.search(r"first[- ]order|second[- ]order|forward-Euler", entry.description), entry.driver_path


def test_an_order_no_author_states_is_labelled_inferred():
    sbdf2 = TIME_COUPLING_SCHEME["sbdf2"]
    assert [s["claim"] for s in sbdf2["stated_by"] if s["kind"] == "inferred"] == ["formal_order"]
    assert sbdf2["composes"]["kind"] == "inferred"
    assert [s["file"] for s in TIME_COUPLING_SCHEME["godunov"]["stated_by"]] == [
        "tutorials/manufacturedSolutions/monodomain/cube/setup/studies/temporalConvergence/README.md",
    ]
