"""A strict plan refuses a gmsh step whose ``-setnumber`` names a value its template does not declare.

``fixtures/gmsh_templates/declares_numbers.geo.template`` is a native tet box template verbatim, as input to the
parser: it declares ``lc`` and ``seed`` with ``DefineConstant``. ``ASSIGNS_ONLY`` is a template that declares nothing.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.cardiacfoam.gmsh_templates import declared_numbers, undeclared_setnumber_diagnostics
from omnidriver.core.plugin_interface import driver_context
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin

DECLARING = (Path(__file__).parent / "fixtures" / "gmsh_templates" / "declares_numbers.geo.template").read_text()
ASSIGNS_ONLY = "lc = 0.1;\nBox(1) = {0, 0, 0, 1, 1, 1};\n"
TEMPLATE = "setup/box.geo.template"


def _dag(*args: str) -> dict:
    return {"steps": [{"id": "gmsh", "command": "gmsh", "args": ["-3", TEMPLATE, "-o", "box.msh", *args], "cwd": "."}]}


def _case(tmp_path: Path, template: str) -> Path:
    case = tmp_path / "case"
    (case / "setup").mkdir(parents=True)
    (case / TEMPLATE).write_text(template)
    return case


def test_a_template_declares_the_names_its_define_constant_lists_and_a_plain_assignment_declares_none():
    assert declared_numbers(DECLARING) == {"lc", "seed"}
    assert declared_numbers(ASSIGNS_ONLY) == frozenset()


def test_a_name_option_replaces_the_variable_as_the_key_and_comments_declare_nothing():
    text = (
        '// DefineConstant[ ghost = { 1, Name "ghost" } ];\n'
        'DefineConstant[ lc = { 0.1, Name "Parameters/lc" }, n = 3 ];\n'
    )
    assert declared_numbers(text) == {"Parameters/lc", "n"}


def test_a_setnumber_the_template_does_not_declare_is_refused_by_name(tmp_path):
    found = undeclared_setnumber_diagnostics(_case(tmp_path, ASSIGNS_ONLY), _dag("-setnumber", "lc", "0.05"))
    assert [(item.level, item.code) for item in found] == [("error", "gmsh_setnumber_not_declared")]
    assert found[0].detail["name"] == "lc" and found[0].detail["declared"] == []
    assert "-setnumber lc" in found[0].message


def test_a_setnumber_the_template_declares_passes(tmp_path):
    case = _case(tmp_path, DECLARING)
    assert undeclared_setnumber_diagnostics(case, _dag("-setnumber", "lc", "0.05", "-setnumber", "seed", "2")) == ()
    assert [item.detail["name"] for item in undeclared_setnumber_diagnostics(case, _dag("-setnumber", "h", "1"))] == ["h"]


def test_a_gmsh_step_without_setnumber_or_a_missing_template_is_not_judged(tmp_path):
    case = _case(tmp_path, ASSIGNS_ONLY)
    assert undeclared_setnumber_diagnostics(case, _dag()) == ()
    assert undeclared_setnumber_diagnostics(tmp_path / "empty", _dag("-setnumber", "lc", "1")) == ()
    assert undeclared_setnumber_diagnostics(case, None) == ()


@pytest.mark.parametrize(("template", "refused"), [(ASSIGNS_ONLY, True), (DECLARING, False)])
def test_the_plugin_contributes_the_refusal_to_a_strict_plan(tmp_path, template, refused):
    case = _case(tmp_path, template)
    context = driver_context(OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:gmsh_templates")
    plan = context.stack.call(
        "get_plan_diagnostics", case, workflow_dag=_dag("-setnumber", "lc", "0.05"),
        env={}, scratch_root=tmp_path / "scratch", driver_context=context,
    )
    assert any(item.code == "gmsh_setnumber_not_declared" for item in plan) is refused
