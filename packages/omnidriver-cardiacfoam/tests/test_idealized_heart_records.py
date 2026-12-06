"""The idealized-heart records against the case folders committed as fixtures (``electroHeart``,
``pathos/ionicPathology`` and ``idealizedTorso``: their ``system/``, ``constant/`` and ``regression/``). The shared mesh
is no fixture, so the records are previewed, which leaves an unresolved input out, and each ``Allrun`` option is
checked by the patches, arguments and steps it resolves to. Nothing runs a solver."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_discovery import load_discovered_plugin
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import RecordInputIncomplete, resolve_record_inputs

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"

ELECTRO_HEART = {
    "monodomain": ("electroHeartMonodomain", "monodomainSolverCoeffs"),
    "eikonal": ("electroHeartEikonal", "eikonalSolverCoeffs"),
    "hybrid": ("electroHeartHybrid", "monodomainSolverCoeffs"),
}
IONIC_PATHOLOGY = {"ischemia": "ionicPathologyIschemia", "brugada": "ionicPathologyBrugada"}
CASES = {
    **{name: "idealizedHeart/electroHeart" for name, _ in ELECTRO_HEART.values()},
    **{name: "idealizedHeart/pathos/ionicPathology" for name in IONIC_PATHOLOGY.values()},
}


def _preview(name: str, study: dict | None = None) -> dict:
    return record_execution.preview_record_case(
        TUTORIAL_RECORDS[name], cases_root=TUTORIALS, study_by_source={"base": study or {}},
        driver_context=load_discovered_plugin("cardiacfoam"),
    )


def _patches(preview: dict) -> dict:
    return {(patch["document"], tuple(patch["key_path"])): patch for patch in preview["patches"]}


def _graph_file(coefficients: str) -> tuple[str, ...]:
    return (coefficients, "conductionNetworkDomains", "purkinjeNetwork", "purkinjeGraphModelCoeffs", "graphFile")


@pytest.mark.parametrize("variant, name", [
    *((variant, name) for variant, (name, _) in ELECTRO_HEART.items()), *IONIC_PATHOLOGY.items(),
])
def test_a_variant_record_overlays_its_variants_electro_properties_onto_the_name_the_solver_reads(variant, name):
    record = TUTORIAL_RECORDS[name]
    (variant_input,) = resolve_record_inputs(record, None, cases_root=TUTORIALS, strict=False)
    assert variant_input.path == TUTORIALS / CASES[name]
    assert variant_input.files == ((f"constant/electroProperties.{variant}", "constant/electroProperties"),)


@pytest.mark.parametrize("name", sorted(CASES))
def test_a_heart_record_takes_the_mesh_prepare_heart_mesh_writes_and_is_refused_by_name_without_it(name, tmp_path):
    inputs = {item.name: item for item in TUTORIAL_RECORDS[name].inputs}
    assert inputs["heartMesh"].native_relpath == "idealizedHeart/mesh"
    assert inputs["purkinjeGraphs"].native_relpath == "idealizedHeart/mesh/constant"
    with pytest.raises(RecordInputIncomplete, match="heartMesh"):
        strict_plan(
            name, overrides={"cases_root": str(TUTORIALS)}, scratch_root=tmp_path / "scratch",
            driver_context=load_plugin_context("cardiacfoam"),
        )


def test_electro_heart_copies_the_seven_fields_and_the_pathology_cases_the_two_they_read():
    def fields(name: str) -> list[str]:
        (mesh,) = [item for item in TUTORIAL_RECORDS[name].inputs if item.name == "heartMesh"]
        return [destination for _source, destination in mesh.files]

    assert fields("electroHeartMonodomain") == [
        "constant/polyMesh", "0/fiber", "0/sheet", "0/sheetNormal", "0/tm", "0/tv", "0/apicobasal", "0/Conductivity",
    ]
    assert fields("ionicPathologyBrugada") == ["constant/polyMesh", "0/tm", "0/Conductivity"]


@pytest.mark.parametrize("name", sorted(CASES))
def test_with_no_option_a_heart_record_runs_the_allruns_serial_steps_and_changes_nothing(name):
    preview = _preview(name)
    assert preview["patches"] == []
    assert preview["workflow_commands"] == {"setExprFields": ["setExprFields"], "solve": ["cardiacFoam"]}


@pytest.mark.parametrize("variant", sorted(ELECTRO_HEART))
def test_purkinje_tree_pig_names_the_pig_graph_and_human_the_cases_own(variant):
    name, coefficients = ELECTRO_HEART[variant]
    key = ("constant/electroProperties", _graph_file(coefficients))
    pig = _patches(_preview(name, {"purkinjeTree": "pig"}))[key]
    assert (pig["value"], pig["validated"], pig["status"]) == ("purkinjeGraphPig", True, "changed")
    human = _patches(_preview(name, {"purkinjeTree": "human"}))[key]
    assert (human["value"], human["status"]) == ("purkinjeGraph", "unchanged")


def test_parallel_decomposes_after_set_expr_fields_and_redistributes_the_restart_state():
    commands = _preview("electroHeartMonodomain", {"parallel": True})["workflow_commands"]
    assert list(commands) == [
        "setExprFields", "solve.decompose", "solve", "solve.reconstruct", "redistributeRestartState",
    ]
    assert commands["solve"] == ["mpirun", "-np", "6", "cardiacFoam", "-parallel"]


# idealizedTorso

_SEALED = {
    "grad(Vm)": "sealedWallLeastSquares", "grad(Vm.component(0))": "sealedWallLeastSquares",
    "grad(phiE)": "sealedWallLeastSquares", "grad(phiE.component(0))": "sealedWallLeastSquares",
}
_GRAD = ("system/fvSchemes", ("gradSchemes",))
_LAPLACIAN = ("system/fvSchemes", ("laplacianSchemes",))
_SEALED_HEART_BOUNDARY = ("constant/electroProperties", ("bidomainSolverCoeffs", "sealedHeartBoundary"))


def test_the_torso_writes_the_allruns_default_schemes_whole_since_the_staged_case_has_no_local_folder():
    patches = _patches(_preview("idealizedTorso"))
    assert set(patches) == {_GRAD, _LAPLACIAN}
    assert patches[_GRAD]["value"] == {"default": "leastSquares", **_SEALED}
    assert patches[_LAPLACIAN]["value"] == {"default": "Gauss linear corrected"}
    assert all(patch["derived"] for patch in patches.values())


def test_wall_stock_unseals_the_heart_and_keeps_the_cases_gradient():
    patches = _patches(_preview("idealizedTorso", {"wall": "stock"}))
    assert patches[_GRAD]["value"] == {"default": "leastSquares"}
    assert patches[_GRAD]["source"] == "wall"
    assert (patches[_SEALED_HEART_BOUNDARY]["value"], patches[_SEALED_HEART_BOUNDARY]["validated"]) == (False, True)


def test_laplacian_bounded_limits_the_heart_vm_term_and_end_time_sets_the_end_time():
    patches = _patches(_preview("idealizedTorso", {"laplacian": "bounded", "endTime": 0.03}))
    assert patches[_LAPLACIAN]["value"] == {
        "default": "Gauss linear corrected",
        "laplacian(interpolate(conductivityIntracellular),Vm)": "boundedCorrectionGauss linear corrected MC 0.1",
    }
    assert patches[("system/controlDict", ("endTime",))]["value"] == 0.03
    assert patches[_GRAD]["value"] == {"default": "leastSquares", **_SEALED}


def test_the_torso_builds_its_lead_fields_under_the_solves_decomposition_then_post_processes_vm():
    commands = _preview("idealizedTorso", {"parallel": True})["workflow_commands"]
    assert list(commands) == [
        "heartConductivity", "checkMesh", "buildLeadFields.decompose", "buildLeadFields", "solve",
        "solve.reconstruct", "redistributeRestartState", "myocardiumVmMin",
    ]
    assert commands["heartConductivity"] == ["./setup/heartConductivity.py"]
    assert commands["buildLeadFields"] == ["mpirun", "-np", "6", "buildLeadFields", "-parallel"]
    assert commands["myocardiumVmMin"] == [
        "postProcess", "-dict", "system/myocardiumVmMin", "-fields", "(Vm)", "-noZero",
    ]


def test_the_torso_takes_the_committed_heart_torso_mesh_and_its_whole_zero_folder():
    inputs = {item.name: item for item in TUTORIAL_RECORDS["idealizedTorso"].inputs}
    assert inputs["heartTorso"].native_relpath == "idealizedHeart/mesh/heartTorso"
    assert inputs["heartTorso"].files == (("constant/polyMesh", "constant/polyMesh"), ("0", "0"))
    assert inputs["purkinjeGraphs"].files == (("purkinjeGraph", "constant/purkinjeGraph"),)
