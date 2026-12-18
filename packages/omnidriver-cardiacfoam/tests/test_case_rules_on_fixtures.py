"""Every rule cardiacFOAM's plugin judges a case by, met through ``plan --strict`` on a record's native case kept as a
fixture (``fixtures/tutorials``): a study, or a one-key edit of a copied fixture when no study can reach the broken
state, and the refusal names the document, the key and the rule. An edit a record's signature would not take, or a
case whose record takes a mesh, is judged by the case's own rules (``case_diagnostics``). Where a case reads a file
its Allrun writes, or one it does not keep, another fixture case's file stands in. A rule a mesh decides is judged on
the staged case once the slab mesh blockMesh would make (``fixtures/slab_mesh``) sits in it, by the stack's
``validate_run_semantics``, the check every plan, step and run passes. Nothing runs a solver."""
from __future__ import annotations

import math
import re
import shutil
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS
from omnidriver.cardiacfoam.validation import case_diagnostics
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import TutorialRecordError

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TUTORIALS = FIXTURES / "tutorials"
ELECTRO, MYO, IONIC, CONDUCTION, ECG, ACTIVE_TENSION, PRE_PACING = (
    f"constant/{name}Properties"
    for name in ("electro", "myocardium", "ionic", "conductionSystem", "ecg", "activeTension", "prePacing")
)
CONTROL = "system/controlDict"
NET = f"{CONDUCTION}:purkinjeNetwork."
OTHER = f"{CONDUCTION}:otherNetwork."
COUPLING = NET + "coupling."
TEMPLATES = f"{ECG}:ECG.personalizedTemplates."
AXIS = f"{IONIC}:ionicHeterogeneity.gradientAxes.apicobasal."
REGIONS = f"{IONIC}:ionicHeterogeneity.regions."
#: The cube's 11-node graph, which manufacturedMonodomain1D3D's graphFile axis selects.
NODES011 = {"graphFile": "purkinjeGraph.nodes011"}
GRAPH = "constant/purkinjeGraph.nodes011"
#: A complete apicobasal gradient axis.
GRADIENT = {AXIS + "field": "t", AXIS + "beta": 2, AXIS + "scalingMin": 0.5, AXIS + "scalingMax": 2, AXIS + "variables": ["g_Ks"]}
#: A complete template block but for nBeats, duration, dt and nstim2, which each row sets.
TEMPLATE = {
    TEMPLATES + "ionicModelConfig.ionicModel": "BuenoOrovio", TEMPLATES + "ionicModelConfig.solver": "RKF45",
    **{TEMPLATES + f"ionicModelConfig.singleCellStimulus.{key}": value for key, value in (
        ("stim_start", 20), ("stim_period_S1", 1000), ("stim_duration", 1), ("stim_amplitude", 0.4),
    )},
}


def _plan(record: str, tmp_path: Path, study: dict | None = None, cases_root: Path = TUTORIALS):
    report = strict_plan(
        record, overrides={"cases_root": str(cases_root), **(study or {})},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    return report, tmp_path / "scratch" / "records" / record


def _refused(record: str, tmp_path: Path, study: dict | None = None, cases_root: Path = TUTORIALS):
    with pytest.raises(TutorialRecordError) as caught:
        _plan(record, tmp_path, study, cases_root)
    return caught.value


def _edited(tmp_path: Path, case_relpath: str, *edits: tuple[str, str, str]) -> Path:
    """A copy of the fixture tree with, for each ``(document, old, new)``, the first ``old`` of that real file of the
    case replaced by ``new``."""
    cases_root = tmp_path / "tutorials"
    shutil.copytree(TUTORIALS, cases_root, symlinks=True)
    for document, old, new in edits:
        path = cases_root / case_relpath / document
        text = path.read_text()
        assert old in text, (path, old)
        path.write_text(text.replace(old, new, 1))
    return cases_root


def _case_of(record: str) -> str:
    return TUTORIAL_RECORDS[record].native_case_relpath


def _assert_names(found, source: str, field: str, fragment: str) -> None:
    """One of ``found`` is the rule on ``field`` whose message holds ``fragment``, and it names ``source``."""
    matching = [d for d in found if d.field == field and fragment in d.message]
    assert matching, [(d.source, d.field, d.message) for d in found]
    assert matching[0].source == source, (matching[0].source, matching[0].field, matching[0].message)


def _clean(report) -> list:
    return [(d.code, d.field, d.message) for d in report.plugin_diagnostics if d.level == "error"]


STUDY_REFUSALS = [
    # The catalogue: a menu, a numeric bound, required_when, forbidden_when, mutually_exclusive.
    ("niederer2011", {f"{MYO}:myocardiumModel": "futureModel"}, MYO, "myocardiumModel", "not one of the values the catalogue lists"),
    ("niederer2011", {f"{IONIC}:batchedIntegrator": "rushLarsenHeun"}, IONIC, "batchedIntegrator", "['euler', 'rushLarsen']"),
    ("manufacturedBathBidomain", {f"{MYO}:bathHeartPhiETrace": "conormal"}, MYO, "bathHeartPhiETrace", "'conormal'"),
    ("purkinjeRestitution2DMonodomain", {COUPLING + "rPvj": 0}, CONDUCTION, "purkinjeNetwork.coupling.rPvj", "must be more than 0"),
    ("purkinjeRestitution2DMonodomain", {NET + "rootStimulus.node": -1}, CONDUCTION, "purkinjeNetwork.rootStimulus.node", "must be at least 0"),
    (
        "purkinjeRestitution2DMonodomain", {COUPLING + "couplingMode": "bidirectional", NET + "purkinjeFibreRadius": 0},
        CONDUCTION, "purkinjeNetwork.purkinjeFibreRadius", "must be more than 0",
    ),
    ("singleCell", {f"{CONTROL}:deltaT": 0}, CONTROL, "deltaT", "must be more than 0"),
    (
        "purkinjeRestitution2DMonodomain", {COUPLING + "couplingMode": "bidirectional"},
        CONDUCTION, "purkinjeNetwork.purkinjeFibreRadius", "is required when <network>.coupling.couplingMode=bidirectional",
    ),
    ("niederer2011", {f"{IONIC}:ionicModel": "TNNP"}, IONIC, "solver", "solver is required when ionicModel in ("),
    ("niederer2011", {AXIS + "beta": 2}, IONIC, "ionicHeterogeneity.gradientAxes.apicobasal.field", "is required"),
    ("purkinjeRestitution2DMonodomain", {f"{IONIC}:ionicModel": "TNNP"}, IONIC, "ionicModel", "forbidden when $ionicModels_present=True"),
    (
        "niederer2011", {f"{MYO}:externalStimulus.stimulusLocationMinList": [[0, 0, 0]]},
        MYO, "externalStimulus.stimulusLocationMinList", "mutually exclusive with externalStimulus.stimulusLocationMin",
    ),
    (
        "purkinjeRestitution2DMonodomain", {f"{IONIC}:ionicModels.atria.field": "t"},
        IONIC, "ionicModels.atria.cellZone", "mutually exclusive with ionicModels.atria.field",
    ),
    # The coupling of a network to the myocardium.
    (
        "purkinjeRestitution2DMonodomain", {COUPLING + "type": "eikonalPvjCoupler"},
        CONDUCTION, "purkinjeNetwork.coupling.type", "expected reactionDiffusionPvjCoupler",
    ),
    (
        "purkinjeRestitution2DMonodomain", {NET + "conductionSystemSolver": "eikonalSolver"},
        CONDUCTION, "purkinjeNetwork.coupling.type", "reaction-diffusion myocardium cannot couple to eikonal Purkinje",
    ),
    (
        "purkinjeRestitution2DMonodomain", {COUPLING + "pvjDelay": 0.005},
        CONDUCTION, "purkinjeNetwork.coupling.pvjDelay", "reactionDiffusionPvjCoupler refuses a non-zero pvjDelay",
    ),
    (
        "purkinjeRestitution2DMonodomain", {NET + "rootStimulus.node": 377},
        CONDUCTION, "purkinjeNetwork.rootStimulus.node", "is 377, outside the nodes 0 to 376 of constant/purkinjeGraph",
    ),
    # The cell model and its heterogeneity.
    ("ionicHeterogeneity", {f"{IONIC}:tissue": "myocyte"}, IONIC, "tissue", "is not in the compatible tissues for ionicModel 'BuenoOrovio'"),
    (
        "ionicHeterogeneity", {f"{IONIC}:ionicModel": "monodomainFDAManufactured"},
        IONIC, "ionicHeterogeneity", "does not support transmural heterogeneity",
    ),
    ("ionicHeterogeneity", {REGIONS + "mCells.range": [0.2, 0.7]}, IONIC, "ionicHeterogeneity.regions.mCells.range", "overlaps with region 'endocardialCells'"),
    ("ionicHeterogeneity", {REGIONS + "mCells.range": [0.7, 0.3]}, IONIC, "ionicHeterogeneity.regions.mCells.range", "must be strictly increasing"),
    (
        "ionicHeterogeneity", {REGIONS + "epicardialCells.range": [0.7, 1.2]},
        IONIC, "ionicHeterogeneity.regions.epicardialCells.range", "must be within [0, 1]",
    ),
    (
        "niederer2011", {**GRADIENT, f"{IONIC}:ionicModel": "StewartcompactBatched"},
        IONIC, "ionicHeterogeneity.gradientAxes", "does not support gradient-axis heterogeneity",
    ),
    (
        "niederer2011", {**GRADIENT, AXIS + "scalingMin": 8},
        IONIC, "ionicHeterogeneity.gradientAxes.apicobasal.scalingMin", "scalingMax (2) must be >= scalingMin (8)",
    ),
    (
        "niederer2011", {**GRADIENT, AXIS + "variables": []},
        IONIC, "ionicHeterogeneity.gradientAxes.apicobasal.variables", "variables must not be empty",
    ),
    # The tissue's conductivity, its verifier and the ECG's.
    (
        "niederer2011", {f"{MYO}:conductivity": {"value": [0.1334, 0, 0, -0.0176, 0, 0.0176], "dimensions": [-1, -3, 3, 0, 0, 2, 0]}},
        MYO, "conductivity", "has diagonal [0.1334, -0.0176, 0.0176]; each diagonal component must be at least 0",
    ),
    (
        "niederer2011Bidomain", {f"{MYO}:conductivityExtracellular": {"value": [0.1, 0, 0, 0.1, 0, -0.1], "dimensions": [-1, -3, 3, 0, 0, 2, 0]}},
        MYO, "conductivityExtracellular", "each diagonal component must be at least 0",
    ),
    (
        "manufacturedMonodomainPseudoECG", {f"{ECG}:ECG.verificationModel.anisotropic": False},
        ECG, "ECG.verificationModel.anisotropic", "anisotropic must be yes when the tissue verifier is",
    ),
    (
        "manufacturedMonodomainPseudoECG", {"dimension": "2D"},
        IONIC, "dimension", "whose sin^2 field is 3D only",
    ),
    # Personalized ECG templates.
    (
        "manufacturedMonodomainPseudoECG", {TEMPLATES + "nBeats": 1},
        ECG, "ECG.personalizedTemplates", "supported only by ecgSolver=eikonalECG",
    ),
    (
        "manufacturedEikonalShell", {"ecg": True, TEMPLATES + "nBeats": 1},
        ECG, "ECG.personalizedTemplates.dt", "is required when <domain>.$personalizedTemplates_present=True",
    ),
    (
        "manufacturedEikonalECG", {**TEMPLATE, TEMPLATES + "nBeats": 1, TEMPLATES + "duration": 0.5, TEMPLATES + "dt": 1e-4},
        ECG, "ECG.personalizedTemplates", "cannot be combined with a manufactured eikonal ECG verification",
    ),
    (
        "manufacturedEikonalECG", {**TEMPLATE, TEMPLATES + "nBeats": 1, TEMPLATES + "duration": 0.5, TEMPLATES + "dt": 1e-4},
        MYO, "ionicHeterogeneity", "personalizedTemplates requires an ionicHeterogeneity block",
    ),
    (
        "manufacturedEikonalECG", {**TEMPLATE, TEMPLATES + "nBeats": 0, TEMPLATES + "duration": 0.5, TEMPLATES + "dt": 1e-4},
        ECG, "ECG.personalizedTemplates.nBeats", "nBeats must be at least 1",
    ),
    (
        "manufacturedEikonalECG", {**TEMPLATE, TEMPLATES + "nBeats": 1, TEMPLATES + "duration": 0.5, TEMPLATES + "dt": 0},
        ECG, "ECG.personalizedTemplates.dt", "dt must be positive",
    ),
    (
        "manufacturedEikonalECG", {**TEMPLATE, TEMPLATES + "nBeats": 1, TEMPLATES + "duration": 1.5, TEMPLATES + "dt": 1e-4},
        ECG, "ECG.personalizedTemplates.duration", "duration must not exceed one S1 period",
    ),
    (
        "manufacturedEikonalECG", {**TEMPLATE, TEMPLATES + "nBeats": 1, TEMPLATES + "duration": 0, TEMPLATES + "dt": 1e-4},
        ECG, "ECG.personalizedTemplates.duration", "duration must be positive",
    ),
    (
        "manufacturedEikonalECG", {
            **TEMPLATE, TEMPLATES + "nBeats": 1, TEMPLATES + "duration": 0.5, TEMPLATES + "dt": 1e-4,
            TEMPLATES + "ionicModelConfig.singleCellStimulus.nstim2": 1,
        },
        ECG, "ECG.personalizedTemplates.ionicModelConfig.singleCellStimulus.nstim2", "does not support non-zero nstim2",
    ),
    # A switch that has the C++ read a file the case does not hold.
    ("niederer2011Bidomain", {f"{ELECTRO}:conductionSystem": True}, ELECTRO, "", "conductionSystemProperties"),
]


@pytest.mark.parametrize(("record", "study", "source", "field", "fragment"), STUDY_REFUSALS)
def test_a_study_that_breaks_a_rule_is_refused_naming_document_key_and_rule(record, study, source, field, fragment, tmp_path):
    _assert_names(_refused(record, tmp_path, study).diagnostics, source, field, fragment)


@pytest.mark.parametrize(("record", "study"), [
    ("purkinjeRestitution2DMonodomain", {COUPLING + "couplingMode": "bidirectional", NET + "purkinjeFibreRadius": 1.7e-5}),
    ("niederer2011", {f"{IONIC}:ionicModel": "TNNP", f"{IONIC}:solver": "RKF45"}),
    ("niederer2011", GRADIENT),
    # beta carries no native constraint: validateGradientAxisConfig checks only scalingMin, scalingMax and variables.
    ("niederer2011", {**GRADIENT, AXIS + "beta": -1}),
    # Transmural regions and a gradient axis compose in one cell model.
    ("niederer2011", {**GRADIENT, f"{IONIC}:ionicHeterogeneity.mode": "namedRegions", f"{IONIC}:ionicHeterogeneity.field": "t"}),
    ("purkinjeRestitution2DAntegrade", {COUPLING + "pvjDelay": 0.005}),
    ("purkinjeRestitution2DMonodomain", {COUPLING + "pvjDelay": 0}),
    ("purkinjeRestitution2DMonodomain", {NET + "rootStimulus.node": 376}),
    # A batched active-tension model always steps with explicit Euler (batchedActiveTensionModel::advanceSubstep), so
    # no batchedIntegrator is asked of it, whatever the batched cell model beside it integrates with.
    *[
        ("singleCell", {
            f"{ACTIVE_TENSION}:activeTensionModel": model, f"{ACTIVE_TENSION}:outputVariables.export": [],
            "ionicModel": cell, f"{IONIC}:batchedIntegrator": "rushLarsen", f"{IONIC}:outputVariables.export": ["Vm"],
        })
        for model, cell in (
            ("LandNiedererBatched", "TNNPcompactBatched"), ("LandNiedererTWorldBatched", "TWorldcompactBatched"),
            ("NashPanfilovBatched", "TWorldcompactBatched"),
        )
    ],
    # Every name of OpenFOAM's Foam::Time::writeControlNames.
    *[
        ("singleCell", {f"{CONTROL}:writeControl": control})
        for control in ("none", "timeStep", "runTime", "adjustable", "adjustableRunTime", "clockTime", "cpuTime")
    ],
])
def test_the_same_case_with_its_companion_key_plans_clean(record, study, tmp_path):
    report, _ = _plan(record, tmp_path, study)
    assert report.status == "ok" and _clean(report) == []


def _assert_network_judged(found, field: str, fragment: str | None) -> None:
    """``field`` of the second network is refused with ``fragment``, or not named when ``fragment`` is ``None``, and
    nothing of the case's own network is."""
    if fragment is None:
        assert not [d for d in found if d.field == field]
    else:
        _assert_names(found, CONDUCTION, field, fragment)
    assert not [d.field for d in found if d.field.startswith("purkinjeNetwork.")]


@pytest.mark.parametrize(("study", "field", "fragment"), [
    ({OTHER + "coupling.type": "reactionDiffusionPvjCoupler"}, "otherNetwork.coupling.couplingMode", "is required"),
    ({OTHER + "conductionSystemSolver": "eikonalSolver1D"}, "otherNetwork.purkinjeCV", "is required when <network>.conductionSystemSolver=eikonalSolver1D"),
    # An eikonal network integrates no cell model.
    ({OTHER + "conductionSystemSolver": "eikonalSolver1D"}, "otherNetwork.ionic.ionicModel", None),
])
def test_a_networks_requirements_are_its_own_and_never_a_siblings(study, field, fragment, tmp_path):
    _assert_network_judged(_refused("purkinjeRestitution2DMonodomain", tmp_path, study).diagnostics, field, fragment)


@pytest.mark.parametrize(("study", "field", "fragment"), [
    ({OTHER + "chi": 1.0}, "otherNetwork.ionic.ionicModel", "is required when <network>.conductionSystemSolver in (monodomain1DSolver)"),
    (
        {OTHER + "coupling.type": "eikonalMonodomainPvjCoupler"}, "otherNetwork.coupling.type",
        "'eikonalMonodomainPvjCoupler' is incompatible with myocardiumModel=monodomain + conductionSystemSolver=monodomain1DSolver",
    ),
    (
        {OTHER + "coupling.couplingMode": "unidirectional"}, "otherNetwork.coupling.type",
        "is required: myocardiumModel=monodomain + conductionSystemSolver=monodomain1DSolver; expected reactionDiffusionPvjCoupler",
    ),
    ({OTHER + "coupling.type": "reactionDiffusionPvjCoupler"}, "otherNetwork.coupling.type", None),
])
def test_a_network_that_names_no_solver_runs_the_default_whatever_its_sibling_runs(study, field, fragment, tmp_path):
    """The antegrade case's network runs restitutionEikonalSolver1D; a second network that names no solver runs
    monodomain1DSolver, and is judged by it alone."""
    _assert_network_judged(_refused("purkinjeRestitution2DAntegrade", tmp_path, study).diagnostics, field, fragment)


EDIT_REFUSALS = [
    # (record, document, old, new, study, source, field, fragment)
    ("niederer2011", MYO, "sealedHeartBoundary false;", "", {}, MYO, "sealedHeartBoundary", "sealedHeartBoundary is required."),
    ("niederer2011Bidomain", f"{MYO}.equal", "sealedHeartBoundary", "//", {}, MYO, "sealedHeartBoundary", "sealedHeartBoundary is required."),
    ("niederer2011Eikonal", MYO, "sealedHeartBoundary", "//", {}, MYO, "sealedHeartBoundary", "sealedHeartBoundary is required."),
    (
        "manufacturedBathBidomain", MYO, "bathHeartPhiETrace zeroGradient;", "", {},
        MYO, "bathHeartPhiETrace", "required when myocardiumModel=bidomain and torsoCoupling in (bath, leadField)",
    ),
    (
        "manufacturedLeadFieldECG", f"{MYO}.bidomain.anisotropic", "conductivityExtracellular", "//", {"myocardium": "bidomain"},
        MYO, "conductivityExtracellular", "required when myocardiumModel=bidomain and torsoCoupling=leadField",
    ),
    ("manufacturedBidomain", MYO, "phiERefPoint", "//", {}, MYO, "phiERefPoint", "required when verificationModel.type in ("),
    (
        "niederer2011", MYO, "stimulusLocationMax (1.5e-3 1.5e-3 7e-3);", "", {},
        MYO, "externalStimulus.stimulusLocationMax", "one of externalStimulus.stimulusLocationMax, externalStimulus.stimulusLocationMaxList is required.",
    ),
    (
        "purkinjeRestitution2DRetrograde", MYO, "stimulusLocationMaxList", "//", {},
        MYO, "externalStimulus.stimulusLocationMax", "one of externalStimulus.stimulusLocationMax, externalStimulus.stimulusLocationMaxList is required.",
    ),
    (
        "purkinjeRestitution2DMonodomain", CONDUCTION, "solver   RKF45;", "", {},
        CONDUCTION, "purkinjeNetwork.ionic.solver", "is required when <network>.ionic.ionicModel in (",
    ),
    (
        "purkinjeRestitution2DMonodomain", CONDUCTION, "ionicModel             BuenoOrovio;", "", {},
        CONDUCTION, "purkinjeNetwork.ionic.ionicModel", "is required when <network>.conductionSystemSolver in (monodomain1DSolver)",
    ),
    (
        "purkinjeRestitution2DMonodomain", IONIC, "cellZone      atria;", "", {},
        IONIC, "ionicModels.atria.cellZone", "one of ionicModels.atria.cellZone, ionicModels.atria.field is required.",
    ),
    ("singleCell", CONTROL, "endTime        2;", "", {}, CONTROL, "endTime", "endTime is required when stopAt=endTime."),
    ("singleCell", CONTROL, "writeInterval   100000000;", "", {}, CONTROL, "writeInterval", "one of writeFrequency, writeInterval is required."),
    # A Purkinje graph the solver stops on, and the coupling that reads it.
    ("manufacturedMonodomain1D3D", GRAPH, "rootNode\n0;\n", "", NODES011, GRAPH, "rootNode", "rootNode is required."),
    (
        "manufacturedMonodomain1D3D", CONDUCTION, "rPvj 1.0;", "", NODES011,
        CONDUCTION, "purkinjeNetwork.coupling.rPvj", "neither rPvj nor a graph-provided pvjResistances list is available",
    ),
    (
        "manufacturedMonodomain1D3D", GRAPH, "(5 10);", "(5 10);\npvjResistances (150);", NODES011,
        GRAPH, "pvjResistances", "pvjResistances holds 1 values for 2 pvjNodes",
    ),
    (
        "manufacturedMonodomain1D3D", GRAPH, "(5 10);", "(5 10);\npvjResistances (150 150 150);",
        {**NODES011, COUPLING + "pvjCouplingScheme": "implicit"},
        GRAPH, "pvjResistances", "the implicit scheme (pvjMapper::depositImplicitCoupling) stops on any other length",
    ),
    (
        "purkinjeRestitution2DAntegrade", "constant/purkinjeGraph", "(2 3 4);", "(2 3 4);\npvjResistances (150);", {},
        "constant/purkinjeGraph", "pvjResistances", "eikonalMonodomainPvjCoupler reads one per junction, past the list's end",
    ),
]


@pytest.mark.parametrize(("record", "document", "old", "new", "study", "source", "field", "fragment"), EDIT_REFUSALS)
def test_a_case_edited_to_break_a_rule_is_refused_naming_document_key_and_rule(
    record, document, old, new, study, source, field, fragment, tmp_path,
):
    cases_root = _edited(tmp_path, _case_of(record), (document, old, new))
    _assert_names(_refused(record, tmp_path, study, cases_root).diagnostics, source, field, fragment)


@pytest.mark.parametrize(("record", "edit", "study"), [
    # A batched cell model builds no ODE solver, so the network's cell model asks for none.
    ("purkinjeRestitution2DMonodomain", (CONDUCTION, "solver   RKF45;", ""), {NET + "ionic.ionicModel": "StewartcompactBatched"}),
    # phiERefPoint is asked of a bidomain myocardium only under a verifier that reads it.
    ("niederer2011Bidomain", (f"{MYO}.equal", "phiERefPoint", "//"), {}),
    # eikonalMonodomainPvjCoupler reads one resistance per junction and leaves the rest.
    ("purkinjeRestitution2DAntegrade", ("constant/purkinjeGraph", "(2 3 4);", "(2 3 4);\npvjResistances (150 150 150 150);"), {}),
])
def test_a_case_edited_within_the_rules_plans_clean(record, edit, study, tmp_path):
    report, _ = _plan(record, tmp_path, study, _edited(tmp_path, _case_of(record), edit))
    assert report.status == "ok" and _clean(report) == []


def test_an_empty_external_stimulus_block_still_needs_its_corners(tmp_path):
    """The C++ takes the stimulus boxes from ``externalStimulus`` whenever it is found, empty or not."""
    cases_root = tmp_path / "tutorials"
    shutil.copytree(TUTORIALS, cases_root, symlinks=True)
    path = cases_root / _case_of("niederer2011") / MYO
    path.write_text(re.sub(r"externalStimulus\s*\{[^}]*\}", "externalStimulus\n{\n}", path.read_text(), count=1))
    _assert_names(
        _refused("niederer2011", tmp_path, cases_root=cases_root).diagnostics, MYO, "externalStimulus.stimulusLocationMin",
        "one of externalStimulus.stimulusLocationMin, externalStimulus.stimulusLocationMinList is required.",
    )


#: (case, document, old, new, source, field, fragment): an edit that changes what the record's signature fixes, or a
#: case whose record takes a mesh no fixture holds (``--input``), so only the case's own rules can judge it.
CASE_ONLY = [
    (
        "manufacturedSolutions/leadFieldECG", ELECTRO, "torsoCoupling       leadField;", "",
        ELECTRO, "torsoCoupling", "torsoCoupling is required when electroModel=electrophysiology.",
    ),
    (
        "benchmarks/NiedererEtAl2011verification/monodomain", MYO, "myocardiumModel     monodomain;", "",
        MYO, "myocardiumModel", "myocardiumModel is required.",
    ),
    (
        "benchmarks/NiedererEtAl2011verification/monodomain", IONIC, "ionicModel    TNNPcompactBatched;", "",
        IONIC, "ionicModel", "ionicModel is required when $ionicModels_present=False.",
    ),
    (
        "manufacturedSolutions/monodomain/cube", MYO, "manufacturedAnisotropicMonodomainVerifier;", "manufacturedFDAMonodomainVerifier;",
        ECG, "ECG.verificationModel.anisotropic", "anisotropic must match the tissue verifier",
    ),
    (
        "electrophysiologyProtocols/purkinjeRestitution2D/antegrade", CONDUCTION, "couplingMode            bidirectional;", "",
        CONDUCTION, "purkinjeNetwork.coupling.couplingMode", "purkinjeNetwork.coupling.couplingMode is required.",
    ),
    (
        "electrophysiologyProtocols/purkinjeRestitution2D/monodomain", CONDUCTION, "type                    reactionDiffusionPvjCoupler;", "",
        CONDUCTION, "purkinjeNetwork.coupling.type", "is required: myocardiumModel=monodomain + conductionSystemSolver=monodomain1DSolver",
    ),
    (
        "idealizedHeart/electroHeart/monodomain", "constant/prePacingProperties", "    stim_period_S1  1000;   // ms: pacing cycle length\n", "",
        "constant/prePacingProperties", "singleCellStimulus.stim_period_S1", "is required when $singleCellStimulus_present=True.",
    ),
    (
        "idealizedHeart/electroHeart/monodomain", "constant/prePacingProperties", "tolerance   1e-4;", "tolerance   1e-4;\nsingleCellIonicModel NoSuchModel;",
        "constant/prePacingProperties", "singleCellIonicModel", "singleCellIonicModel is 'NoSuchModel', not one of the values",
    ),
    (
        "idealizedHeart/electroHeart/monodomain", "constant/prePacingProperties", "tolerance   1e-4;", "tolerance   1e-4;\nbatchedIntegrator rk4;",
        "constant/prePacingProperties", "batchedIntegrator", "batchedIntegrator is 'rk4', not one of the values",
    ),
    (
        "idealizedHeart/electroHeart/monodomain", "constant/prePacingProperties", "    nstim2          0;\n}", "    nstim2          0;\n",
        "constant/prePacingProperties", "", "cannot be read: parsing failed",
    ),
]


@pytest.mark.parametrize(("case", "document", "old", "new", "source", "field", "fragment"), CASE_ONLY)
def test_a_rule_only_the_case_itself_can_meet_is_named(case, document, old, new, source, field, fragment, tmp_path):
    cases_root = _edited(tmp_path, case, (document, old, new))
    _assert_names(case_diagnostics(cases_root / case), source, field, fragment)


ELECTRO_HEART = "idealizedHeart/electroHeart/monodomain"


def test_a_pre_pacing_region_is_judged_like_the_root(tmp_path):
    region = (
        "regions { epicardialCells { singleCellIonicModel NoSuchModel; maxBeats 5;"
        " singleCellStimulus { stim_start 20; stim_period_S1 1000; } } }"
    )
    cases_root = _edited(tmp_path, ELECTRO_HEART, (PRE_PACING, "tolerance   1e-4;", f"tolerance   1e-4;\n{region}"))
    found = {d.field: d.message for d in case_diagnostics(cases_root / ELECTRO_HEART) if d.source == PRE_PACING}
    stimulus = "regions.epicardialCells.singleCellStimulus."
    assert sorted(found) == [
        "regions.epicardialCells.singleCellIonicModel", stimulus + "stim_amplitude", stimulus + "stim_duration",
    ]
    assert found["regions.epicardialCells.singleCellIonicModel"].startswith(
        "regions.epicardialCells.singleCellIonicModel is 'NoSuchModel', not one of the values",
    )
    for key in ("stim_amplitude", "stim_duration"):
        assert found[stimulus + key] == (
            f"{stimulus}{key} is required when regions.<region_name>.$singleCellStimulus_present=True."
        )


def test_a_single_cell_reads_no_pre_pacing_and_is_not_judged_by_it(tmp_path):
    cases_root = _edited(tmp_path, _case_of("singleCell"))
    native = (TUTORIALS / ELECTRO_HEART / PRE_PACING).read_text()
    (cases_root / _case_of("singleCell") / PRE_PACING).write_text(
        native.replace("tolerance   1e-4;", "tolerance   1e-4;\nsingleCellIonicModel NoSuchModel;", 1),
    )
    assert case_diagnostics(cases_root / _case_of("singleCell")) == ()


def test_a_bidomain_myocardium_couples_to_a_monodomain_network(tmp_path):
    case = _case_of("purkinjeRestitution2DMonodomain")
    cases_root = _edited(tmp_path, case, (MYO, "myocardiumModel     monodomain;", "myocardiumModel     bidomain;"))
    assert not [d for d in case_diagnostics(cases_root / case) if d.field == "purkinjeNetwork.coupling.type"]


# The eikonal heart's ECG with a complete template block: its myocardiumProperties holds the ionicHeterogeneity the
# templates are weighted with.
EIKONAL_HEART = "idealizedHeart/electroHeart/eikonal"
SOLVER_LINE = "    ecgSolver eikonalECG;\n"
TEMPLATE_BLOCK = SOLVER_LINE + (
    "    personalizedTemplates\n    {\n        nBeats 10;\n        duration 0.6;\n        dt 1e-4;\n"
    "        ionicModelConfig\n        {\n            ionicModel TWorldcompactBatched;\n"
    "            singleCellStimulus { stim_start 20; stim_period_S1 1000; stim_duration 1; stim_amplitude 60; nstim2 0; }\n"
    "        }\n    }\n"
)
TEMPLATE_KEYS = (
    "ionicModelConfig.ionicModel", "duration", "dt", *(
        f"ionicModelConfig.singleCellStimulus.{key}"
        for key in ("stim_start", "stim_period_S1", "stim_duration", "stim_amplitude")
    ),
)


@pytest.mark.parametrize(("old", "new", "field", "fragment"), [
    (None, None, None, None),
    ("nBeats 10;", "", "nBeats", "is required when <domain>.personalizedTemplates.$regionStates_present=False."),
    # Region states seeded from a file stand in for the beats that pace them.
    ("nBeats 10;", "regionStates system/setIonicRestartStateDict;", None, None),
    (
        "TWorldcompactBatched", "BuenoOrovio",
        "ionicModelConfig.solver", "is required when <domain>.personalizedTemplates.ionicModelConfig.ionicModel in (",
    ),
    ("TWorldcompactBatched", "BuenoOroviocompactBatched", None, None),
])
def test_a_template_block_needs_what_its_generator_reads(old, new, field, fragment, tmp_path):
    block = TEMPLATE_BLOCK if old is None else TEMPLATE_BLOCK.replace(old, new, 1)
    cases_root = _edited(tmp_path, EIKONAL_HEART, (ECG, SOLVER_LINE, block))
    found = case_diagnostics(cases_root / EIKONAL_HEART)
    assert [d.field for d in found] == ([f"ECG.personalizedTemplates.{field}"] if field else [])
    if field:
        _assert_names(found, ECG, f"ECG.personalizedTemplates.{field}", fragment)


def test_a_template_block_asks_its_keys_of_its_own_ecg_domain_only(tmp_path):
    cases_root = _edited(tmp_path, EIKONAL_HEART)
    path = cases_root / EIKONAL_HEART / ECG
    text = path.read_text()
    native = re.search(r"^ECG\n\{.*?^\}\n", text, flags=re.S | re.M).group(0)
    templated = native.replace(SOLVER_LINE, SOLVER_LINE + "    personalizedTemplates { nBeats 3; }\n", 1)
    path.write_text(text.replace(native, templated + "\nvest" + native.removeprefix("ECG"), 1))
    found = case_diagnostics(cases_root / EIKONAL_HEART)
    assert sorted(d.field for d in found) == sorted(f"ECG.personalizedTemplates.{key}" for key in TEMPLATE_KEYS)


@pytest.mark.parametrize(("record", "edit", "study", "code", "source", "field", "fragment"), [
    (
        "niederer2011", (MYO, "solutionAlgorithm    implicit;", "solutionAlgorithm    implicit;\ntorsoCoupling none;"), {},
        "electro_key_misplaced", MYO, "torsoCoupling", "the catalogue places it in electroProperties",
    ),
    # An eikonal myocardium reads no cell model, so myocardiumProperties is no owner of its keys.
    (
        "niederer2011Eikonal", (MYO, "myocardiumModel     eikonal;", "myocardiumModel     eikonal;\nionicModel TNNP;"), {},
        "electro_key_misplaced", MYO, "ionicModel", "the catalogue places it in ionicProperties",
    ),
    (
        "niederer2011", None, {f"{MYO}:tissue": "mCells"},
        "cell_model_key_in_both", MYO, "tissue", "the cell model reads ionicProperties' entry and ignores the other",
    ),
    (
        "manufacturedMonodomainPseudoECG", None, {"field": "fda", "dimension": "2D"},
        "electro_file_not_read", ECG, None, "constant/ecgProperties is not read: ecg is off.",
    ),
    (
        "manufacturedMonodomain1D3D", (GRAPH, "(5 10);", "(5 $junction);"), NODES011,
        "conduction_graph_unjudged", GRAPH, "pvjNodes", "pvjNodes is not judged, since omniD cannot read it",
    ),
])
def test_a_note_or_warning_never_fails_the_plan_and_names_what_it_is_about(record, edit, study, code, source, field, fragment, tmp_path):
    cases_root = _edited(tmp_path, _case_of(record), edit) if edit else TUTORIALS
    report, _ = _plan(record, tmp_path, study, cases_root)
    assert report.status == "ok" and _clean(report) == []
    noted = [d for d in report.plugin_diagnostics if d.code == code]
    assert [(d.source, d.field or None) for d in noted] == [(source, field)] and fragment in noted[0].message


def test_an_eikonal_case_holding_ionic_properties_is_told_the_file_is_not_read(tmp_path):
    case = _case_of("niederer2011Eikonal")
    cases_root = _edited(tmp_path, case)
    shutil.copy(TUTORIALS / _case_of("niederer2011") / IONIC, cases_root / case / IONIC)
    report, _ = _plan("niederer2011Eikonal", tmp_path, cases_root=cases_root)
    assert report.status == "ok" and _clean(report) == []
    noted = [d for d in report.plugin_diagnostics if d.code == "electro_file_not_read"]
    assert [(d.source, d.level) for d in noted] == [(IONIC, "info")]
    assert "myocardiumModel eikonal integrates no cell model" in noted[0].message


def test_a_network_solver_no_rule_covers_is_said_to_be_of_unknown_compatibility(tmp_path):
    refused = _refused("manufacturedEikonal1D3DSphere", tmp_path, {NET + "conductionSystemSolver": "eikonalSolver"})
    assert "Also noted: Solver coupling compatibility is unknown for network 'purkinjeNetwork': myocardiumModel=eikonal" in str(refused)


GRAPH_BREAKS = [
    ("(9 10 0.1 1)", "(9 10 0.1)", "conductionEdges", "entry 9 has 3 values"),
    ("(9 10 0.1 1)", "(9 10 0.1 1)\n    (10 0 0.1 1)", "conductionEdges", "11 edges over 11 nodes"),
    ("(4 5 0.1 1)", "(5 5 0.1 1)", "conductionEdges", "node 0 reaches 10 of 11 nodes"),
    ("(4 5 0.1 1)", "(4 1e400 0.1 1)", "conductionEdges", "entry 4 names a node that is no number"),
    ("(4 5 0.1 1)", "(nan 5 0.1 1)", "conductionEdges", "entry 4 names a node that is no number"),
    ("(2 3 0.1 1)", "(2 3 0 1)", "conductionEdges", "1 edge whose length is not above 0, which the solvers divide by or sort on: entry 2 has 0"),
    ("(2 3 0.1 1)", "(2 3 -0.1 1)", "conductionEdges", "entry 2 has -0.1"),
    ("(2 3 0.1 1)", "(2 3 nan 1)", "conductionEdges", "entry 2 has nan"),
    ("(2 3 0.1 1)", "(2 3 0.1 -1)", "conductionEdges", "1 edge whose conductance is not 0 or more, 0 being a blocked edge: entry 2 has -1"),
    ("(2 3 0.1 1)", "(2 3 0.1 nan)", "conductionEdges", "whose conductance is not 0 or more, 0 being a blocked edge: entry 2 has nan"),
    ("(2 3 0.1 1)", "(2 3.5 0.1 1)", "conductionEdges", "entry 2 names node 2 and 3.5; the solver truncates"),
    ("(2 3 0.1 1)", "(2 -3 0.1 1)", "conductionEdges", "names a negative node index"),
    ("rootNode\n0;", "rootNode\n11;", "rootNode", "rootNode 11 is outside"),
    ("(5 10);", "(5 11);", "pvjNodes", "[11] are outside"),
    ("    (1 0.166666666667 0.333333333333)\n);\n\nconductionEdges", ");\n\nconductionEdges", "pvjLocations", "1 values for 2"),
    ("    (0.9 0.166666666667 0.333333333333)\n", "", "points", "10 positions for 11 nodes"),
    ("(5 10);", "(5 10);\npvjResistances (150 0);", "pvjResistances", "1 junction whose resistance is not above 0, which a junction current is divided by: entry 1 has 0"),
    ("(5 10);", "(5 10);\npvjResistances (-150 150);", "pvjResistances", "entry 0 has -150"),
    ("(5 10);", "(5 10);\npvjResistances (150 nan);", "pvjResistances", "entry 1 has nan"),
]


@pytest.mark.parametrize(("old", "new", "field", "fragment"), GRAPH_BREAKS)
def test_a_graph_the_solver_stops_on_is_refused_naming_the_break(old, new, field, fragment, tmp_path):
    cases_root = _edited(tmp_path, _case_of("manufacturedMonodomain1D3D"), (GRAPH, old, new))
    found = _refused("manufacturedMonodomain1D3D", tmp_path, NODES011, cases_root).diagnostics
    assert [(d.code, d.field) for d in found if d.source == GRAPH] == [("conduction_graph_invalid", field)]
    _assert_names(found, GRAPH, field, fragment)


def test_every_bad_edge_is_counted_and_the_first_few_shown(tmp_path):
    edges = ("(0 1 0.1 1)\n    (1 2 0.1 1)\n    (2 3 0.1 1)", "(0 1 0 1)\n    (1 2 0 1)\n    (2 3 0 1)")
    cases_root = _edited(tmp_path, _case_of("manufacturedMonodomain1D3D"), (GRAPH, *edges))
    _assert_names(
        _refused("manufacturedMonodomain1D3D", tmp_path, NODES011, cases_root).diagnostics, GRAPH, "conductionEdges",
        "holds 3 edges whose length is not above 0, which the solvers divide by or sort on: entry 0 has 0, entry 1 has 0, entry 2 has 0",
    )


@pytest.mark.parametrize("edits", [
    # conductionBlock severs a bundle branch by zeroing an edge's conductance.
    [(GRAPH, "(2 3 0.1 1)", "(2 3 0.1 0)")],
    # 1DgraphToFoam writes every list with its element count first.
    [(GRAPH, "(5 10);", "2(5 10);"), (GRAPH, "conductionEdges\n(", "conductionEdges\n10\n("), (GRAPH, "(0 1 0.1 1)", "4(0 1 0.1 1)")],
    # An explicit coupler reads one resistance per junction and leaves the rest.
    [(GRAPH, "(5 10);", "(5 10);\npvjResistances (150 150 150);")],
    # OpenFOAM's N{value} is a list of N copies, so the coupler has its resistances and never reads rPvj.
    [(CONDUCTION, "rPvj 1.0;", ""), (GRAPH, "(5 10);", "(5 10);\npvjResistances 2{100};")],
])
def test_a_graph_the_solver_reads_plans_clean(edits, tmp_path):
    cases_root = _edited(tmp_path, _case_of("manufacturedMonodomain1D3D"), *edits)
    report, _ = _plan("manufacturedMonodomain1D3D", tmp_path, NODES011, cases_root)
    assert report.status == "ok" and _clean(report) == []


def test_an_absent_rpvj_waits_for_the_graph_the_allrun_writes(tmp_path):
    """The shell's Allrun writes constant/purkinjeGraph, whose pvjResistances may stand in for rPvj."""
    case = "manufacturedSolutions/monodomain/coupled1D3DShell"
    cases_root = _edited(tmp_path, case, (CONDUCTION, "rPvj 1.0;", ""))
    assert [d for d in case_diagnostics(cases_root / case) if d.level != "info"] == []


@pytest.mark.parametrize(("coupler", "refused"), [("eikonalPvjCoupler", False), ("eikonalMonodomainPvjCoupler", True)])
def test_a_short_resistance_list_is_refused_only_where_the_coupler_reads_it(coupler, refused, tmp_path):
    """The eikonal sphere's Allrun writes its graph; the cube's eleven-node one stands in, holding one resistance for
    its two junctions. eikonalPvjCoupler seeds the myocardium and reads no resistance."""
    case = _case_of("manufacturedEikonal1D3DSphere")
    cases_root = _edited(tmp_path, case, (CONDUCTION, "eikonalPvjCoupler;", f"{coupler};"))
    graph = (TUTORIALS / _case_of("manufacturedMonodomain1D3D") / GRAPH).read_text()
    (cases_root / case / "constant/purkinjeGraph").write_text(graph + "pvjResistances (150);\n")
    found = [d.field for d in case_diagnostics(cases_root / case) if d.code in ("conduction_graph_invalid", "missing_rpvj")]
    assert found == (["pvjResistances"] if refused else [])


# The explicit junction term against the time step, and the junctions against the mesh. The purkinjeRestitution2D
# cases (dt 5e-5 s, chi*cm 1400 F/m^3, backward, pvjRadius 0.6 mm, linear kernel) stand on 0.333 mm cells; the slab
# is that geometry, 12 x 12 cells, so their graph's three junctions are moved into it. A junction on a cell corner
# gathers twelve cells, as the one that diverged on this geometry did.

CELL = 1e-3 / 3


def _meshed(record: str, tmp_path: Path, study: dict, *junctions, graph_tail: str = "", mesh: bool = True):
    """What the stack finds in the staged case of ``record`` under ``study``, its junctions at ``junctions`` (in
    cells from the slab's corner; the graph's own when none), once the slab mesh sits in it."""
    cases_root = tmp_path / "tutorials"
    shutil.copytree(TUTORIALS, cases_root, symlinks=True)
    graph = cases_root / _case_of(record) / "constant/purkinjeGraph"
    text = graph.read_text() + graph_tail
    if junctions:
        located = "".join(f"    ({x * CELL:.9g} {y * CELL:.9g} 5e-05)\n" for x, y in junctions)
        text = re.sub(r"pvjLocations\n\(.*?\);", f"pvjLocations\n(\n{located});", text, count=1, flags=re.S)
    graph.write_text(text)
    _, staged = _plan(record, tmp_path, study, cases_root)
    if mesh:
        shutil.copytree(FIXTURES / "slab_mesh", staged / "constant/polyMesh", ignore=shutil.ignore_patterns("blockMeshDict"))
    context = load_plugin_context("cardiacfoam")
    return staged, list(context.stack.call("validate_run_semantics", staged, driver_context=context))


def _pvj(found) -> list[tuple[str, str, str]]:
    return [(d.level, d.code, d.message) for d in found if d.code.startswith("pvj_")]


APART = ((6, 6), (3, 3), (9, 9))
EXPLICIT = {COUPLING + "pvjCouplingScheme": "explicit"}


@pytest.mark.parametrize(("rpvj", "code"), [
    (90, "error"), (105, "error"), (110, "error"), (111, "info"), (115, "info"), (150, "info"), (300, None),
])
def test_an_explicit_junction_below_the_stability_bound_is_refused(rpvj, code, tmp_path):
    """90, 105 and 110 ohm crashed on this geometry, and 115, 125 and 150 ran; within twice the bound the ripple is noted."""
    _, found = _meshed("purkinjeRestitution2DMonodomain", tmp_path, {**EXPLICIT, COUPLING + "rPvj": rpvj}, *APART)
    assert [level for level, _, _ in _pvj(found)] == ([code] if code else [])
    if code == "error":
        _assert_names(found, CONDUCTION, "purkinjeNetwork.coupling.rPvj", f"its lowest resistance, {rpvj} ohm, would have to be 110.6 ohm")
        message = _pvj(found)[0][2]
        assert "dt 5e-05 s, chi*cm 1400 F/m^3" in message and "A = 4 for ddtSchemes backward" in message
    if code == "info":
        assert _pvj(found)[0][1] == "pvj_stability_ripple"


@pytest.mark.parametrize(("rpvj", "refused"), [(200, True), (230, False)])
def test_euler_doubles_the_bound_backward_allows(rpvj, refused, tmp_path):
    study = {**EXPLICIT, COUPLING + "rPvj": rpvj, "system/fvSchemes:ddtSchemes.default": "Euler"}
    _, found = _meshed("purkinjeRestitution2DMonodomain", tmp_path, study, *APART)
    assert ("pvj_resistance_below_stability_bound" in [code for _, code, _ in _pvj(found)]) is refused


@pytest.mark.parametrize(("record", "study", "graph_tail"), [
    ("purkinjeRestitution2DMonodomain", {**EXPLICIT, COUPLING + "rPvj": 50}, ""),
    # The eikonal coupler deposits its template current explicitly in either mode, and with no scheme set.
    ("purkinjeRestitution2DAntegrade", {COUPLING + "rPvj": 50}, ""),
    # A resistance the graph lists stands in for rPvj.
    ("purkinjeRestitution2DMonodomain", {**EXPLICIT, COUPLING + "rPvj": 10000}, "\npvjResistances (100 100 100);\n"),
])
def test_both_couplers_that_deposit_the_explicit_term_are_judged(record, study, graph_tail, tmp_path):
    _, found = _meshed(record, tmp_path, study, *APART, graph_tail=graph_tail)
    assert [code for _, code, _ in _pvj(found)] == ["pvj_resistance_below_stability_bound"]


@pytest.mark.parametrize(("record", "study"), [
    ("purkinjeRestitution2DMonodomain", {COUPLING + "rPvj": 1}),
    ("purkinjeRestitution2DAntegrade", {COUPLING + "rPvj": 1, COUPLING + "pvjCouplingScheme": "implicit"}),
    # The reaction-diffusion tissue receives the current the network solved, whatever the scheme.
    *[
        ("purkinjeRestitution2DMonodomain", {
            COUPLING + "rPvj": rpvj, COUPLING + "pvjCouplingScheme": scheme, COUPLING + "couplingMode": "bidirectional",
            NET + "purkinjeFibreRadius": 1.7e-5,
        })
        for rpvj in (1, 50, 110) for scheme in ("explicit", "implicit")
    ],
])
def test_a_junction_the_tissue_takes_implicitly_is_not_judged(record, study, tmp_path):
    _, found = _meshed(record, tmp_path, study, *APART)
    assert _pvj(found) == []


def _bound(*junctions, radius=6e-4) -> float:
    """``dt/(chi*cm*A)`` times the largest eigenvalue of ``N_lk = sum_j w_lj w_kj V_j / (V_l V_k)`` over the slab's
    cells with a linear kernel, for one or two junctions: the resistance below which they are refused."""
    volume = CELL * CELL * 1e-4
    weights = [
        {(i, j): 1.0 - d / radius for i in range(12) for j in range(12)
         if (d := math.dist((x * CELL, y * CELL), ((i + 0.5) * CELL, (j + 0.5) * CELL))) <= radius}
        for x, y in junctions
    ]
    totals = [sum(w.values()) * volume for w in weights]
    n = [[sum(a[c] * b.get(c, 0.0) for c in a) * volume / (totals[k] * totals[m]) for m, b in enumerate(weights)]
         for k, a in enumerate(weights)]
    largest = n[0][0] if len(n) == 1 else (n[0][0] + n[1][1]) / 2 + math.sqrt(((n[0][0] - n[1][1]) / 2) ** 2 + n[0][1] * n[1][0])
    return 5e-5 / (1400.0 * 4.0) * largest


def test_junctions_that_share_cells_have_one_bound_above_each_alone(tmp_path):
    """Two junctions a third of a cell apart gather mostly the same cells, so the term they put on them adds up."""
    here, beside, far = (6, 6), (6.3, 6), (3, 9)
    alone, together = _bound(here), _bound(here, beside)
    assert together > 1.5 * alone and f"{alone:.4g}" == "110.6"
    _, refused = _meshed("purkinjeRestitution2DMonodomain", tmp_path / "a", {**EXPLICIT, COUPLING + "rPvj": round(together * 0.98, 3)}, here, beside, far)
    ((_, code, message),) = _pvj(refused)
    assert code == "pvj_resistance_below_stability_bound" and "2 junctions of purkinjeNetwork.coupling, in 1 groups" in message
    assert f"would have to be {together:.4g} ohm" in message
    _, passed = _meshed("purkinjeRestitution2DMonodomain", tmp_path / "b", {**EXPLICIT, COUPLING + "rPvj": round(together * 1.02, 3)}, here, beside, far)
    _, apart = _meshed("purkinjeRestitution2DMonodomain", tmp_path / "c", {**EXPLICIT, COUPLING + "rPvj": round((alone + together) / 2, 3)}, *APART)
    assert "pvj_resistance_below_stability_bound" not in [code for _, code, _ in _pvj(passed) + _pvj(apart)]


def test_a_case_without_a_mesh_plans_and_reports_the_bound_it_can_compute(tmp_path):
    report, _ = _plan("purkinjeRestitution2DMonodomain", tmp_path, {**EXPLICIT, COUPLING + "rPvj": 1})
    assert report.status == "ok"
    (message,) = [d.message for d in report.plugin_diagnostics if d.code == "pvj_stability_unjudged"]
    assert "before the mesh exists" in message and "dt/(chi*cm) is 3.571e-08 ohm m^3/A" in message


def test_a_compressed_mesh_is_said_to_be_unreadable_not_absent(tmp_path):
    staged, _ = _meshed("purkinjeRestitution2DMonodomain", tmp_path, {**EXPLICIT, COUPLING + "rPvj": 1}, *APART)
    (staged / "constant/polyMesh/faces").rename(staged / "constant/polyMesh/faces.gz")
    (message,) = [d.message for d in case_diagnostics(staged) if d.code == "pvj_stability_unjudged"]
    assert "since omniD cannot read the mesh" in message and "faces.gz is compressed" in message


def test_a_time_scheme_whose_limit_is_unknown_is_not_judged_and_named_by_its_scheme(tmp_path):
    study = {**EXPLICIT, COUPLING + "rPvj": 1, "system/fvSchemes:ddtSchemes.default": "CrankNicolson 0.9"}
    ((level, code, message),) = _pvj(_meshed("purkinjeRestitution2DMonodomain", tmp_path, study, *APART)[1])
    assert (level, code) == ("info", "pvj_stability_unjudged")
    assert "'CrankNicolson'" in message and "0.9" not in message


def test_junctions_in_other_units_than_the_mesh_are_refused(tmp_path):
    """The graph's own junctions lie 35 to 45 mm into the 50 mm tissue; pvjMapper couples each to the nearest cell of
    a mesh they miss, without a message."""
    _, found = _meshed("purkinjeRestitution2DMonodomain", tmp_path, {})
    _assert_names(
        found, "constant/purkinjeGraph", "pvjLocations",
        "3 of 3 pvjLocations lie more than purkinjeNetwork.coupling's pvjRadius (0.0006 m) outside the mesh's bounding box "
        "(0 0 0) to (0.004 0.004 0.0001)",
    )


@pytest.mark.parametrize(("radius", "beyond", "refused"), [
    (None, 4e-4, False), (None, 8e-4, True), (1e-3, 8e-4, False), (1e-3, 1.2e-3, True),
])
def test_a_junction_beyond_the_pvj_radius_of_the_mesh_is_refused(radius, beyond, refused, tmp_path):
    study = {} if radius is None else {COUPLING + "pvjRadius": radius}
    _, found = _meshed("purkinjeRestitution2DMonodomain", tmp_path, study, (6, 6), (3, 3), (12 + beyond / CELL, 6))
    assert [(d.code, d.field) for d in found if d.level == "error"] == (
        [("conduction_graph_invalid", "pvjLocations")] if refused else []
    )


def test_an_unreadable_mesh_leaves_the_junctions_to_the_solver(tmp_path):
    staged, _ = _meshed("purkinjeRestitution2DMonodomain", tmp_path, {})
    (staged / "constant/polyMesh/points").rename(staged / "constant/polyMesh/points.gz")
    found = [d for d in case_diagnostics(staged) if d.code.startswith("conduction_graph")]
    assert [(d.level, d.code, d.field) for d in found] == [("info", "conduction_graph_unjudged", "pvjLocations")]
