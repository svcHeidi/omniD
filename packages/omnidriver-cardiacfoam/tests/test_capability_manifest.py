"""Tests for the capability manifest — the machine-readable surface of what the
driver will accept (allowed commands + samplable field names)."""

from omnidriver.core.capability_manifest import build_capability_manifest

from omnidriver.cardiacfoam.case_introspection import (
    samplable_fields as _samplable_fields,
)
from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.cardiacfoam.command_authorization import CARDIAC_SOLVER_COMMANDS
from omnidriver.openfoam.command_authorization import openfoam_runtime_commands
from omnidriver.openfoam.case_runtime_conventions import openfoam_case_runtime_conventions
import functools

# The manifest advertises the accept-surface: the plugin's solver commands, matching what `capability_manifest`
# composes.
CARDIAC_AUTHORIZED_COMMANDS = CARDIAC_SOLVER_COMMANDS

build_capability_manifest = functools.partial(
    build_capability_manifest,
    environment_commands=openfoam_runtime_commands(),
    plugin_commands=CARDIAC_AUTHORIZED_COMMANDS,
    case_script_commands=frozenset(
        openfoam_case_runtime_conventions().case_script_commands
    ),
)


def _resolved(
    *,
    solver: str | None = None,
    ionic_model: str | None = None,
    active_tension: str | None = None,
):
    """What CardiacFoamPlugin.get_samplable_fields yields, without the filesystem."""

    return _samplable_fields(
        {"solver": solver, "ionic_model": ionic_model, "active_tension": active_tension}
    )


from omnidriver.core.plugin_interface import driver_context as _driver_context
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin
from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin

# Two adapters are installed side by side, so there is no ambient default
# left to discover. A test that means cardiacFoam says so.
_CTX = _driver_context(OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:capability_manifest")
from omnidriver.core.runtime.workflow import (
    CORE_NEUTRAL_COMMANDS,
    validate_workflow_commands,
)


def test_core_commands_match_enforcer():
    manifest = build_capability_manifest()
    assert set(manifest["allowed_commands"]["core"]) == set(CORE_NEUTRAL_COMMANDS)
    assert set(manifest["allowed_commands"]["environment"]) == set(
        openfoam_runtime_commands(),
    )
    assert set(manifest["allowed_commands"]["plugin"]) == set(
        CARDIAC_AUTHORIZED_COMMANDS,
    )
    assert set(manifest["allowed_commands"]["case_scripts"]) == set(
        openfoam_case_runtime_conventions().case_script_commands
    )


def test_manifest_utilities_are_accepted_by_validator():
    manifest = build_capability_manifest()
    context = _CTX
    for cmd in manifest["allowed_commands"]["utilities"]:
        dag = {"steps": [{"id": "s", "command": cmd}]}
        errors = [
            d for d in validate_workflow_commands(dag, driver_context=context)
            if d.level == "error"
        ]
        assert errors == [], f"utility {cmd!r} in manifest but rejected by validator: {errors}"


def test_samplable_fields_for_tnnp_single_cell():
    manifest = build_capability_manifest(
        samplable_fields=_resolved(solver="singleCellSolver", ionic_model="TNNP")
    )
    electro = manifest["samplable_fields"]["region0"]
    assert "membrane_V" in electro
    assert "Vm" in electro
    assert "bananas" not in electro
    assert manifest["samplable_fields"]["solid"] == []


def test_species_labels_are_not_samplable_fields():
    manifest = build_capability_manifest(
        samplable_fields=_resolved(solver="monodomainSolver", ionic_model="TNNP")
    )
    electro = manifest["samplable_fields"]["region0"]
    assert "human" not in electro
    assert "pig" not in electro
    assert "generic" not in electro


def test_plain_spatial_ep_has_no_solid_region():
    for solver in ("monodomainSolver", "bidomainSolver", "eikonalSolver"):
        manifest = build_capability_manifest(samplable_fields=_resolved(solver=solver))
        assert manifest["samplable_fields"]["solid"] == []


def test_single_cell_active_tension_does_not_imply_solid_region():
    manifest = build_capability_manifest(
        samplable_fields=_resolved(
            solver="singleCellSolver", active_tension="LandNiederer"
        )
    )
    assert manifest["samplable_fields"]["solid"] == []


def test_samplable_fields_multi_region_tags_solid():
    manifest = build_capability_manifest(
        samplable_fields=_resolved(
            solver="monodomainSolver",
            ionic_model="TNNP",
            active_tension="LandNiederer",
        )
    )
    solid = manifest["samplable_fields"]["solid"]
    assert "Ta" in solid
    assert "lambda" in solid
    assert "XW" in solid


def test_unknown_model_is_not_an_error():
    manifest = build_capability_manifest(
        samplable_fields=_resolved(ionic_model="NotARealModel")
    )
    assert "Vm" in manifest["samplable_fields"]["region0"]


def test_describe_lists_each_utility_of_the_supplied_repository_as_the_capability_manifest_holds_it(tmp_path):
    from omnidriver.core.capability_manifest import capability_manifest
    from omnidriver.core.introspection import _serialize, describe_stack
    from utility_tree import with_utilities

    context = with_utilities(
        _CTX, tmp_path, "setTorsoOrganConductivityField", "wallGradientProbe",
        manifests={"setTorsoOrganConductivityField": (
            'name = "setTorsoOrganConductivityField"\ndescription = "d"\noutputs = ["0/bodyAndOrgansConductivity"]\n'
        )},
    )
    listed = describe_stack(context)["capability_manifest"]
    assert listed["utilities"] == _serialize(capability_manifest(context)["utilities"])
    assert listed["allowed_commands"]["utilities"] == ["setTorsoOrganConductivityField", "wallGradientProbe"]
    assert listed["utilities"]["setTorsoOrganConductivityField"]["outputs"] == ["0/bodyAndOrgansConductivity"]
    assert listed["utilities"]["wallGradientProbe"]["description"] == "", "a utility with no manifest is still listed"


def test_without_a_repository_describe_lists_no_utility_and_says_why():
    from omnidriver.core.introspection import describe_stack

    listed = describe_stack(_CTX)["capability_manifest"]
    assert (listed["utilities"], listed["allowed_commands"]["utilities"]) == ({}, [])
    assert "no repository was supplied" in listed["utilities_note"]
