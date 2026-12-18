"""The four spherical-shell manufactured-solution records against the case folders committed as fixtures
(``fixtures/tutorials/manufacturedSolutions/<bidomain|monodomain|bathBidomain|eikonal>/sphericalShell``): each route
plans clean, each axis does what its ``Allrun`` option does, and a parallel run decomposes once, after the fields
are written. Nothing runs a solver."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.electro_files import read_electro_case
from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime import record_execution
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
BIDOMAIN, MONODOMAIN, BATH, EIKONAL = (
    "manufacturedBidomainShell", "manufacturedMonodomainShell", "manufacturedBathBidomainShell", "manufacturedEikonalShell",
)
ALL = (BIDOMAIN, MONODOMAIN, BATH, EIKONAL)
TIMED = (BIDOMAIN, MONODOMAIN, BATH)
ELECTRO, MYOCARDIUM, ECG, TORSO = (
    "constant/electroProperties", "constant/myocardiumProperties", "constant/ecgProperties", "constant/torsoProperties",
)
CONTROL, FV_SCHEMES, FV_SOLUTION, BLOCK_MESH = (
    "system/controlDict", "system/fvSchemes", "system/fvSolution", "system/blockMeshDict",
)
#: The terms each case's ``Allrun -wallGradient stock`` sets to ``leastSquares``.
WALL_TERMS = {
    BIDOMAIN: ("grad(Vm)", "grad(Vm.component(0))", "grad(phiE)", "grad(phiE.component(0))"),
    MONODOMAIN: ("grad(Vm)", "grad(Vm.component(0))"),
    BATH: ("grad(Vm)", "grad(Vm.component(0))", "grad(phiE)", "grad(phiE.component(0))"),
    EIKONAL: ("grad(activationTime)", "grad(activationTime.component(0))"),
}


def _preview(record: str, study: dict) -> dict:
    return record_execution.preview_record_case(
        TUTORIAL_RECORDS[record], cases_root=TUTORIALS, study_by_source={"base": study},
        driver_context=load_plugin_context("cardiacfoam"),
    )


def _patches(record: str, study: dict) -> dict[tuple[str, str], object]:
    return {
        (patch["document"], ".".join(patch["key_path"])): None if patch.get("removes") else patch["value"]
        for patch in _preview(record, study)["patches"]
    }


def _plan(record: str, study: dict, tmp_path: Path) -> Path:
    """The case ``plan --strict`` stages and commits, links included."""
    strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **study},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    return tmp_path / "scratch" / "records" / record


def _linked_to(case: Path, document: str) -> str:
    return os.readlink(case / document)


def _setnumbers(gmsh: list[str]) -> dict[str, str]:
    return {gmsh[i + 1]: gmsh[i + 2] for i, word in enumerate(gmsh) if word == "-setnumber"}


def _allrun_time_step(n: int, end_time: float = 0.2) -> float:
    """The ``Allrun``'s ``awk``: the step ``endTime/n_steps`` for the fewest steps no longer than ``0.00892857 (10/N)^2``."""
    h = 0.00892857 * (10 / n) ** 2
    steps = int(end_time / h)
    if steps * h < end_time:
        steps += 1
    return end_time / steps


@pytest.mark.parametrize("record", ALL)
@pytest.mark.parametrize("mesh", ["hex", "tet"])
def test_each_route_plans_clean(record, mesh, tmp_path):
    report = strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), "mesh": mesh},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    # The utilities are the supplied repository's and the binaries OpenFOAM's: neither is here, so only the case is
    # judged.
    errors = [
        d.message for group in (report.plugin_diagnostics, report.configuration_diagnostics)
        for d in group if d.level == "error"
    ]
    assert errors == []


@pytest.mark.parametrize("record, study", [
    (MONODOMAIN, {"ecg": True}),
    (EIKONAL, {"ecg": True}),
    (EIKONAL, {"ecg": True, "template": "sine"}),
    (BATH, {"outer": "grounded", "parameterSet": "alternate"}),
])
def test_a_route_with_its_optional_blocks_plans_clean(record, study, tmp_path):
    report = strict_plan(
        record, overrides={"cases_root": str(TUTORIALS), **study},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    errors = [
        d.message for group in (report.plugin_diagnostics, report.configuration_diagnostics)
        for d in group if d.level == "error"
    ]
    assert errors == []


@pytest.mark.parametrize("record", ALL)
@pytest.mark.parametrize("n", [8, 12, 16])
def test_the_hex_n_is_a_multiple_of_4_and_the_verifier_follows_it(record, n):
    patches = _patches(record, {"numberCells": n})
    assert patches[(BLOCK_MESH, "N")] == n
    assert patches[(MYOCARDIUM, "verificationModel.N")] == n


@pytest.mark.parametrize("record", ALL)
def test_any_other_hex_n_is_refused(record):
    with pytest.raises(TutorialRecordError, match="multiple of 4"):
        _preview(record, {"numberCells": 10})


@pytest.mark.parametrize("record", ALL)
def test_the_tet_route_defaults_to_the_allruns_n_and_seed(record):
    gmsh = _preview(record, {"mesh": "tet"})["workflow_commands"]["gmsh"]
    assert _setnumbers(gmsh) == {"lc": str(1 / 12), "seed": "1"}


@pytest.mark.parametrize("record", ALL)
def test_a_tet_n_and_seed_reach_gmsh_and_the_verifier(record):
    preview = _preview(record, {"mesh": "tet", "tetNumberCells": 10, "seed": 3})
    gmsh = preview["workflow_commands"]["gmsh"]
    assert gmsh[gmsh.index("-3") + 1] == "shell.geo.template"
    assert _setnumbers(gmsh) == {"lc": "0.1", "seed": "3"}
    patches = {(p["document"], ".".join(p["key_path"])): p["value"] for p in preview["patches"]}
    assert patches[(MYOCARDIUM, "verificationModel.N")] == 10
    assert (BLOCK_MESH, "N") not in patches


@pytest.mark.parametrize("record", ALL)
def test_a_hex_study_naming_the_tet_n_is_refused(record):
    with pytest.raises(TutorialRecordError, match="tetNumberCells"):
        _preview(record, {"mesh": "hex", "tetNumberCells": 10})


@pytest.mark.parametrize("record", ALL)
def test_the_two_ns_are_one_allrun_n(record):
    with pytest.raises(TutorialRecordError, match="one Allrun -N"):
        _preview(record, {"mesh": "tet", "numberCells": 8, "tetNumberCells": 12})


@pytest.mark.parametrize("record", ALL)
def test_the_tet_route_gmshs_the_physical_volumes_the_template_names(record):
    names = {
        BIDOMAIN: "myocardium", MONODOMAIN: "myocardium", EIKONAL: "myocardium",
        BATH: ("bloodPool", "myocardium", "bath"),
    }[record]
    template = (TUTORIALS / TUTORIAL_RECORDS[record].native_case_relpath / "shell.geo.template").read_text()
    volumes = [line.split('"')[1] for line in template.splitlines() if line.startswith("Physical Volume")]
    assert tuple(volumes) == (names if isinstance(names, tuple) else (names,))
    sets = [
        output for step in TUTORIAL_RECORDS[record].workflow_steps if step.step_id == "gmshToFoam"
        for output in step.produces if "/sets/" in output
    ]
    assert sets == [f"constant/polyMesh/sets/{name}" for name in volumes]


@pytest.mark.parametrize("record", ALL)
def test_the_sealed_wall_gradient_is_the_cases_own_and_stock_replaces_each_sealed_entry(record):
    def schemes(study):
        return {key: value for (document, key), value in _patches(record, study).items() if document == FV_SCHEMES}

    assert schemes({"wallGradient": "sealed"}) == {}
    assert schemes({"wallGradient": "stock"}) == {f"gradSchemes.{term}": "leastSquares" for term in WALL_TERMS[record]}


@pytest.mark.parametrize("record", ALL)
def test_a_wall_gradient_that_is_neither_is_refused(record):
    with pytest.raises(TutorialRecordError, match="not one of"):
        _preview(record, {"wallGradient": "leastSquares"})


@pytest.mark.parametrize("record", TIMED)
def test_a_study_naming_neither_n_nor_end_time_leaves_the_cases_time_controls_alone(record):
    assert not [key for (document, key) in _patches(record, {}) if document == CONTROL]


@pytest.mark.parametrize("record", TIMED)
def test_the_time_step_follows_the_n_a_study_states(record):
    for n in (8, 12, 16):
        assert _patches(record, {"numberCells": n})[(CONTROL, "deltaT")] == _allrun_time_step(n)
    assert _patches(record, {"mesh": "tet", "tetNumberCells": 10})[(CONTROL, "deltaT")] == _allrun_time_step(10)


@pytest.mark.parametrize("record", TIMED)
def test_an_end_time_sets_the_write_interval_and_follows_into_the_time_step(record):
    patches = _patches(record, {"endTime": 2, "numberCells": 16})
    assert patches[(CONTROL, "endTime")] == patches[(CONTROL, "writeInterval")] == 2
    assert patches[(CONTROL, "deltaT")] == _allrun_time_step(16, 2)


@pytest.mark.parametrize("record", TIMED)
def test_a_time_step_replaces_the_derived_one(record):
    assert _patches(record, {"dt": 0.001, "numberCells": 16})[(CONTROL, "deltaT")] == 0.001


@pytest.mark.parametrize("record", TIMED)
def test_a_time_step_and_an_end_time_must_be_positive(record):
    for study in ({"dt": 0}, {"endTime": -1}):
        with pytest.raises(TutorialRecordError, match="outside its bounds"):
            _preview(record, study)


def test_the_bidomain_phie_tolerance_is_the_phie_solvers():
    patches = _patches(BIDOMAIN, {"phiTolerance": 1e-6})
    assert patches[(FV_SOLUTION, 'solvers."phiE|phiEFinal".tolerance')] == 1e-6


def test_the_monodomain_ecg_links_the_root_to_the_variant_that_reads_the_cases_ecg_domains(tmp_path):
    """The ECG domains are the case's own ``ecgProperties``: ``Allrun -ecg`` switches the root's ``ecg``, writes none."""
    for study in ({}, {"ecg": False}, {"ecg": True}):
        assert not [key for (document, key) in _patches(MONODOMAIN, study) if document in (ECG, ELECTRO)]
    without = _plan(MONODOMAIN, {"ecg": False}, tmp_path / "without")
    assert _linked_to(without, ELECTRO) == "electroProperties.noECG"
    assert "ecgProperties" not in read_electro_case(without).read
    unstated = _plan(MONODOMAIN, {}, tmp_path / "unstated")
    assert _linked_to(unstated, ELECTRO) == "electroProperties.noECG"
    with_ecg = _plan(MONODOMAIN, {"ecg": True}, tmp_path / "with")
    assert _linked_to(with_ecg, ELECTRO) == "electroProperties.pseudoECG"
    assert "ecgProperties" in read_electro_case(with_ecg).read


def test_a_study_replaces_an_ecg_entry_and_adds_an_electrode():
    """``Allrun -electrodes`` adds the electrodes of a file to the five; a study names each as a key."""
    patches = _patches(MONODOMAIN, {
        "ecg": True,
        f"{ECG}:ECG.electrodePositions.E6": [1.3, 0.1, 0.2],
        f"{ECG}:ECG.verificationModel.referenceQuadratureOrder": 48,
    })
    assert patches == {
        (ECG, "ECG.electrodePositions.E6"): [1.3, 0.1, 0.2],
        (ECG, "ECG.verificationModel.referenceQuadratureOrder"): 48,
    }


def test_the_eikonal_ecg_takes_the_templates_over_the_cases_own_entries(tmp_path):
    case = _plan(EIKONAL, {"ecg": True}, tmp_path)
    assert _linked_to(case, ELECTRO) == "electroProperties.eikonalECG"
    assert not [key for (document, key) in _patches(EIKONAL, {"ecg": True}) if document == ECG]

    own = [p for p in _preview(EIKONAL, {"ecg": True, "template": "singleEvent"})["patches"] if p["document"] == ECG]
    assert {".".join(p["key_path"]): (p["value"], p["status"]) for p in own} == {
        "ECG.verificationModel.template": ("singleEvent", "unchanged"),
    }

    sine = {key: value for (document, key), value in _patches(EIKONAL, {"ecg": True, "template": "sine"}).items() if document == ECG}
    assert sine == {
        "ECG.sampling.start": 0.0, "ECG.sampling.end": 2.0, "ECG.sampling.deltaT": 0.01,
        "ECG.verificationModel.template": "sine",
        "ECG.verificationModel.referenceQuadratureOrder": 192,
        "ECG.verificationModel.checkQuadratureOrders": [48, 96, 128],
    }


def test_the_templates_are_the_allruns_two():
    with pytest.raises(TutorialRecordError, match="not one of"):
        _preview(EIKONAL, {"ecg": True, "template": "square"})


def test_the_eikonal_allrun_refusals():
    for study, message in (
        ({"template": "sine"}, "template needs ecg"),
        ({"template": "sine", "ecg": False}, "template needs ecg"),
        ({"fibreAngles": [30, 60]}, "fibreAngles needs eigenvalues"),
        ({"eigenvalues": [1.0, 0.5, 0.25], "ecg": True}, "eigenvalues does not apply"),
    ):
        with pytest.raises(TutorialRecordError, match=message):
            _preview(EIKONAL, study)


@pytest.mark.parametrize("study, key, value", [
    ({"formulation": "explicit"}, "eikonalAdvectionDiffusionApproach", False),
    ({"formulation": "advectionDiffusion"}, "eikonalAdvectionDiffusionApproach", True),
    ({"exactStart": True}, "verificationModel.initialiseExact", True),
    ({"conormalStabilisation": True}, "eikonalConormalStabilisation", True),
    ({"pinnedRadius": 0.2}, "verificationModel.pinnedRadius", 0.2),
    ({"eigenvalues": [1.0, 0.5, 0.25]}, "verificationModel.conductivityEigenvalues", [1.0, 0.5, 0.25]),
    ({"eigenvalues": [1.0, 0.5, 0.25], "fibreAngles": [30, 60]}, "verificationModel.fibreAngles", [30, 60, 0]),
    ({"c0": 2.0}, "c0", {"value": 2.0, "dimensions": [0, 0, -0.5, 0, 0, 0, 0]}),
])
def test_an_eikonal_option_sets_its_key(study, key, value):
    assert _patches(EIKONAL, study)[(MYOCARDIUM, key)] == value


def test_the_eikonal_iterations_are_the_outer_correctors():
    assert _patches(EIKONAL, {"iterations": 100})[(FV_SOLUTION, "PIMPLE.nOuterCorrectors")] == 100


def test_the_eikonal_relaxation_is_the_factor_of_activation_time_or_none():
    assert _patches(EIKONAL, {"relaxation": "0.7"})[(FV_SOLUTION, 'relaxationFactors.equations."activationTime.*"')] == 0.7
    assert _patches(EIKONAL, {"relaxation": "none"})[(FV_SOLUTION, "relaxationFactors")] is None
    removal = [p for p in _preview(EIKONAL, {"relaxation": "none"})["patches"] if p["key_path"] == ["relaxationFactors"]]
    assert [p.get("removes") for p in removal] == [True]
    for refused in ("fast", "0", "-1", "inf"):
        with pytest.raises(TutorialRecordError, match="neither a positive number nor none"):
            _preview(EIKONAL, {"relaxation": refused})


def test_the_eikonal_fibre_angles_are_two():
    with pytest.raises(TutorialRecordError, match="two angles"):
        _preview(EIKONAL, {"eigenvalues": [1.0, 0.5, 0.25], "fibreAngles": [30, 60, 10]})


def test_the_bath_outer_sphere_is_insulated_or_grounded_at_the_parameter_sets_c0():
    insulated = _patches(BATH, {"outer": "insulated"})
    assert insulated[(MYOCARDIUM, "verificationModel.outerClosure")] == "insulated"
    assert (TORSO, "groundPatches.outer") not in insulated
    assert _patches(BATH, {"outer": "grounded"})[(TORSO, "groundPatches.outer")] == 0.1
    alternate = _patches(BATH, {"outer": "grounded", "parameterSet": "alternate"})
    assert alternate[(TORSO, "groundPatches.outer")] == -0.05
    assert alternate[(MYOCARDIUM, "verificationModel.parameterSet")] == "alternate"
    assert (TORSO, "groundPatches.outer") not in _patches(BATH, {"parameterSet": "alternate"})


@pytest.mark.parametrize("outer", ["insulated", "grounded"])
def test_the_outer_sphere_links_the_torso_to_its_variant(outer, tmp_path):
    assert _linked_to(_plan(BATH, {"outer": outer}, tmp_path), TORSO) == f"torsoProperties.{outer}"


def test_a_study_naming_the_closure_and_parameter_set_by_key_grounds_the_bath_alike():
    verifier = f"{MYOCARDIUM}:verificationModel"
    patches = _patches(BATH, {f"{verifier}.outerClosure": "grounded", f"{verifier}.parameterSet": "alternate"})
    assert patches[(TORSO, "groundPatches.outer")] == -0.05


def test_a_parameter_set_with_no_ground_value_is_refused():
    verifier = f"{MYOCARDIUM}:verificationModel"
    with pytest.raises(TutorialRecordError, match="no ground value for parameterSet 'third'"):
        _preview(BATH, {f"{verifier}.outerClosure": "grounded", f"{verifier}.parameterSet": "third"})


def test_a_study_grounds_the_bath_at_a_value_of_its_own():
    patches = _patches(BATH, {"outer": "grounded", f"{TORSO}:groundPatches.outer": 0.3})
    assert patches[(TORSO, "groundPatches.outer")] == 0.3


@pytest.mark.parametrize("study, document, key, value", [
    ({"interface": "conormalHarmonic"}, TORSO, "interfaceConductivityInterpolation", "conormalHarmonic"),
    ({"trace": "global"}, MYOCARDIUM, "bathHeartPhiETrace", "global"),
    ({"predictorCorrector": "no"}, MYOCARDIUM, "bathPredictorCorrector", False),
    ({"predictorCorrector": "yes"}, MYOCARDIUM, "bathPredictorCorrector", True),
])
def test_a_bath_option_sets_its_key(study, document, key, value):
    assert _patches(BATH, study)[(document, key)] == value


def test_the_bath_outer_correctors_are_the_piples():
    assert _patches(BATH, {"outerCorrectors": 3})[(FV_SOLUTION, "PIMPLE.nOuterCorrectors")] == 3


@pytest.mark.parametrize("study", [
    {"parameterSet": "third"}, {"interface": "linear"}, {"trace": "local"}, {"predictorCorrector": "maybe"},
])
def test_a_bath_word_the_allrun_refuses_is_refused(study):
    with pytest.raises(TutorialRecordError, match="not one of"):
        _preview(BATH, study)


def test_an_outer_closure_the_case_keeps_no_torso_for_is_refused_naming_the_ones_it_keeps():
    with pytest.raises(TutorialRecordError, match=r"no 'torsoProperties.open' beside it.*grounded.*insulated"):
        _preview(BATH, {"outer": "open"})


@pytest.mark.parametrize("record, fields", [
    (BIDOMAIN, ("0/ConductivityIntracellular", "0/ConductivityExtracellular")),
    (MONODOMAIN, ("0/Conductivity",)),
    (BATH, ("0/ConductivityIntracellular", "0/ConductivityExtracellular", "0/bodyAndOrgansConductivity")),
    (EIKONAL, ("0/Conductivity",)),
])
def test_the_field_step_produces_what_the_verifier_writes(record, fields):
    """A file a step writes is its ``produces``, never the solve's ``consumes``: it is no input of the case."""
    steps = {step.step_id: step for step in TUTORIAL_RECORDS[record].workflow_steps}
    assert set(fields) <= set(steps["setManufacturedFields"].produces)
    assert not set(fields) & set(steps["solve"].consumes)


@pytest.mark.parametrize("record", ALL)
def test_a_parallel_run_writes_the_fields_in_serial_then_decomposes_once(record):
    """``setManufacturedFields`` refuses a parallel run, so ``decomposePar`` follows it, as the Allrun's does."""
    chosen = TUTORIAL_RECORDS[record]
    serial = record_execution._workflow_dag_for_record(
        chosen, workflow_step_ids=chosen.workflow_variants["hex"], command_arguments={},
    )
    dag = record_execution._parallel_workflow_dag(
        chosen, serial, request=True, driver_context=load_plugin_context("cardiacfoam"),
        read_value=lambda document, key_path: 2, allocation=None,
    )
    tail = [(step["command"], step.get("args", [])) for step in dag["steps"]][-4:]
    assert tail == [
        ("setManufacturedFields", []), ("decomposePar", ["-force"]),
        ("mpirun", ["-np", "2", "cardiacFoam", "-parallel"]), ("reconstructPar", []),
    ]
