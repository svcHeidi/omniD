"""The catalogue's relations over each electro file and cardiacFOAM's cross-field rules over the composed context,
and ``case_diagnostics`` over case folders written file by file.

``_filled_case`` gives each file a case reads a stub for every key the catalogue requires of it, so a test isolates
the rule it names."""

from __future__ import annotations

import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from omnidriver.core.contracts.dictionary import DictEntry
from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.cardiacfoam.electro_files import files_read
from omnidriver.core.planning_types import StrictDiagnostic
from omnidriver.cardiacfoam.validation import case_diagnostics, cross_field_diagnostics
from omnidriver.core.contracts.catalogue_paths import slot_key
from omnidriver.openfoam.case_rules import rule_diagnostics
from omnidriver.openfoam.control_dict import CONTROL_DICT_ENTRIES

_CATALOGUE = CardiacFoamPlugin.get_dictionary_catalog()

_TISSUE = {"electroModel": "electrophysiology", "torsoCoupling": "none", "conductionSystem": "no", "ecg": "no"}
_HEADER = "FoamFile { version 2.0; format ascii; class dictionary; object x; }\n"


def _judge(name, context, entries=None):
    """The catalogue's relations over file ``name``: ``context`` holds the file's leaves and the selectors."""
    entries = _CATALOGUE.entries_for(name) if entries is None else entries
    return tuple(rule_diagnostics(entries, context, document=f"constant/{name}"))


def _dictionary_text(leaves: Mapping[str, Any]) -> str:
    """``leaves``, keyed by dotted path, as one OpenFOAM dictionary."""
    tree: dict[str, Any] = {}
    for key, value in leaves.items():
        node = tree
        *parents, leaf = key.split(".")
        for name in parents:
            node = node.setdefault(name, {})
        node[leaf] = value

    def lines(node, indent):
        for name, value in node.items():
            if isinstance(value, dict):
                yield f"{indent}{name} {{"
                yield from lines(value, indent + "    ")
                yield f"{indent}}}"
            else:
                yield f"{indent}{name} {value};"

    return _HEADER + "\n".join(lines(tree, "")) + "\n"


def _write_case(root: Path, files: Mapping[str, Mapping[str, Any]]) -> Path:
    """The electro files ``files`` maps to their leaves, written to ``root/constant``."""
    (root / "constant").mkdir(parents=True, exist_ok=True)
    for name, leaves in files.items():
        (root / "constant" / name).write_text(_dictionary_text(leaves))
    return root


def _filled_case(root: Path, files: Mapping[str, Mapping[str, Any]]) -> Path:
    """A case at ``root`` with ``files`` and a stub for every key ``case_diagnostics`` finds the catalogue requires of
    a file the root declares; a stub is the first value of an enum, ``no`` for a switch and ``stub`` otherwise."""
    files = {name: dict(leaves) for name, leaves in files.items()}
    selectors = {**files["electroProperties"], "myocardiumModel": files.get("myocardiumProperties", {}).get("myocardiumModel")}
    for name in files_read(selectors):
        files.setdefault(name, {})
    for _ in range(6):
        _write_case(root, files)
        added = False
        for item in case_diagnostics(root):
            rule = (item.detail or {}).get("rule", {})
            if item.code != "catalog_rule" or not {"required", "required_when", "required_one_of"} & rule.keys():
                continue
            name = item.source.rsplit("/", 1)[-1]
            entry = next(entry for entry in _CATALOGUE.entries_for(name) if slot_key(entry.driver_path) == item.field)
            files[name][item.field] = (
                entry.enum_values[0] if entry.value_kind == "enum" and entry.enum_values
                else "no" if entry.value_kind == "boolean" else "stub"
            )
            added = True
        if not added:
            break
    return _write_case(root, files)


def _errors(root: Path) -> list[StrictDiagnostic]:
    return [item for item in case_diagnostics(root) if item.level == "error"]


class TestSlotKeyScopeTokenStripping:
    """slot_key strips any "$TOKEN." shape, not only the scope tokens the cardiac plugin declares."""

    @pytest.mark.parametrize(("path", "key"), [
        ("$IONIC.ionicModel", "ionicModel"),
        ("$TORSO.cellZones", "cellZones"),
        ("$ACTIVE_TENSION.outputVariables.export", "outputVariables.export"),
        ("$ELECTRO_MECHANICAL.verificationModel.type", "verificationModel.type"),
    ])
    def test_strips_each_cardiac_scope_token(self, path, key) -> None:
        assert slot_key(path) == key

    def test_strips_an_arbitrary_scope_token_of_the_same_shape(self) -> None:
        assert slot_key("$SOME_OTHER_PLUGIN.foo.bar") == "foo.bar"

    def test_leaves_an_unprefixed_path_unchanged(self) -> None:
        assert slot_key("myocardiumModel") == "myocardiumModel"

    def test_leaves_a_dollar_sign_not_matching_the_scope_token_shape_unchanged(self) -> None:
        # No trailing "." after an all-caps run, so not the $TOKEN. convention.
        assert slot_key("$notAToken") == "$notAToken"


_RUNS: dict[str, dict[str, dict[str, str]]] = {
    "single_cell": {
        "electroProperties": {"electroModel": "singleCell", "activeTension": "no"},
        "ionicProperties": {"ionicModel": "TNNP", "tissue": "epicardialCells"},
    },
    "manufactured_monodomain_pseudo_ecg": {
        "electroProperties": _TISSUE,
        "myocardiumProperties": {"myocardiumModel": "monodomain"},
        "ionicProperties": {"ionicModel": "monodomainFDAManufactured"},
    },
    "manufactured_bidomain": {
        "electroProperties": _TISSUE,
        "myocardiumProperties": {"myocardiumModel": "bidomain"},
        "ionicProperties": {"ionicModel": "bidomainFDAManufactured"},
    },
    "manufactured_bath_bidomain": {
        "electroProperties": {**_TISSUE, "torsoCoupling": "bath"},
        "myocardiumProperties": {"myocardiumModel": "bidomain"},
        "ionicProperties": {"ionicModel": "bathBidomainFDAManufactured"},
    },
    "niederer_2011": {
        "electroProperties": _TISSUE,
        "myocardiumProperties": {"myocardiumModel": "monodomain"},
        "ionicProperties": {"ionicModel": "TNNP", "tissue": "epicardialCells"},
    },
    "restitution_curves": {
        "electroProperties": {"electroModel": "singleCell", "activeTension": "no"},
        "ionicProperties": {"ionicModel": "TNNP", "tissue": "epicardialCells"},
    },
    "generic_case": {
        "electroProperties": _TISSUE,
        "myocardiumProperties": {"myocardiumModel": "monodomain"},
        "ionicProperties": {"ionicModel": "TNNP", "tissue": "epicardialCells"},
    },
}


@pytest.mark.parametrize(("name", "key"), [("electroProperties", "electroModel"), ("myocardiumProperties", "myocardiumModel")])
def test_an_empty_file_reports_the_selector_it_requires(name, key):
    errors = _judge(name, {})
    assert any(e.field == key and "is required" in e.message for e in errors)
    assert all(isinstance(e, StrictDiagnostic) for e in errors)


def test_valid_minimal_run_has_no_errors(tmp_path):
    files = {
        "electroProperties": {"electroModel": "electrophysiology"},
        "myocardiumProperties": {"myocardiumModel": "monodomain"},
        "ionicProperties": {"ionicModel": "TNNP"},
    }
    errors = _errors(_filled_case(tmp_path, files))
    assert errors == [], f"expected no errors, got: {errors}"


@pytest.mark.parametrize(
    "write_control",
    # OpenFOAM v2412 `Foam::Time::writeControlNames`. The native bathBidomain
    # controlDict uses adjustableRunTime and a real cardiacFoam run accepts it
    # (see docs/solver-learning/cardiacfoam.md).
    ["none", "timeStep", "runTime", "adjustable", "adjustableRunTime", "clockTime", "cpuTime"],
)
def test_every_upstream_write_control_is_accepted(write_control):
    found = rule_diagnostics(CONTROL_DICT_ENTRIES, {"writeControl": write_control}, document="system/controlDict")
    assert [e for e in found if e.field == "writeControl"] == []


def test_personalized_templates_valid_contract_is_accepted():
    from omnidriver.cardiacfoam.validation import _evaluate_personalized_templates

    prefix = "ecgProperties.ECG."
    template = prefix + "personalizedTemplates."
    context = {
        prefix + "ecgSolver": "eikonalECG",
        "ionicHeterogeneity.mode": "namedRegions",
        template + "ionicModelConfig.ionicModel": "TWorldcompactBatched",
        template + "ionicModelConfig.singleCellStimulus.stim_start": 20,
        template + "ionicModelConfig.singleCellStimulus.stim_period_S1": 1000,
        template + "ionicModelConfig.singleCellStimulus.stim_duration": 1,
        template + "ionicModelConfig.singleCellStimulus.stim_amplitude": 60,
        template + "nBeats": 10,
        template + "duration": 0.6,
        template + "dt": 1e-4,
        template + "ionicModelConfig.singleCellStimulus.nstim2": 0,
    }
    assert _evaluate_personalized_templates(context) == []


def test_a_configured_personalized_templates_block_must_set_the_keys_the_catalogue_requires_of_it():
    from omnidriver.cardiacfoam.validation import infer_virtual_presence

    def judge(context):
        context = dict(context)
        infer_virtual_presence(context)
        return sorted(item.field for item in _judge("ecgProperties", context) if "personalizedTemplates" in item.field)

    case = {"A.ecgSolver": "eikonalECG", "B.ecgSolver": "eikonalECG", "A.personalizedTemplates.nBeats": 3}
    assert judge(case) == sorted(
        "A.personalizedTemplates." + leaf for leaf in (
            "ionicModelConfig.ionicModel", "duration", "dt",
            "ionicModelConfig.singleCellStimulus.stim_start",
            "ionicModelConfig.singleCellStimulus.stim_period_S1",
            "ionicModelConfig.singleCellStimulus.stim_duration",
            "ionicModelConfig.singleCellStimulus.stim_amplitude",
        )
    )
    assert judge({k: v for k, v in case.items() if "personalizedTemplates" not in k}) == []

    paced = {"A.ecgSolver": "eikonalECG", "A.personalizedTemplates.duration": 0.5}
    assert "A.personalizedTemplates.nBeats" in judge(paced)
    seeded = {**paced, "A.personalizedTemplates.regionStates": "system/setIonicRestartStateDict"}
    assert "A.personalizedTemplates.nBeats" not in judge(seeded)


def test_personalized_templates_rejects_manufactured_ecg_before_execution():
    from omnidriver.cardiacfoam.validation import _evaluate_personalized_templates

    prefix = "ecgProperties.ECG."
    context = {
        prefix + "ecgSolver": "eikonalECG",
        prefix + "personalizedTemplates.nBeats": 1,
        prefix + "verificationModel.type": "manufacturedEikonalECGVerifier",
    }
    errors = _evaluate_personalized_templates(context)
    assert any("cannot be combined" in error.message for error in errors)
    diagnostics = cross_field_diagnostics(context)
    assert any("cannot be combined" in error.message for error in diagnostics)


def _ecg_context(*, tissue_type: str, anisotropic: str) -> dict:
    return {
        "verificationModel.type": tissue_type,
        "ecgProperties.ECG.verificationModel.type": "manufacturedPseudoECGVerifier",
        "ecgProperties.ECG.verificationModel.anisotropic": anisotropic,
    }


def test_ecg_anisotropic_matches_anisotropic_tissue_verifier_passes():
    from omnidriver.cardiacfoam.validation import _evaluate_ecg_anisotropic_consistency

    context = _ecg_context(
        tissue_type="manufacturedAnisotropicMonodomainVerifier",
        anisotropic="yes",
    )
    assert _evaluate_ecg_anisotropic_consistency(context) == []
    assert cross_field_diagnostics(context) == []


def test_ecg_anisotropic_matches_isotropic_tissue_verifier_passes():
    from omnidriver.cardiacfoam.validation import _evaluate_ecg_anisotropic_consistency

    context = _ecg_context(
        tissue_type="manufacturedFDAMonodomainVerifier",
        anisotropic="no",
    )
    assert _evaluate_ecg_anisotropic_consistency(context) == []
    assert cross_field_diagnostics(context) == []


def test_ecg_anisotropic_no_rejected_when_tissue_verifier_is_anisotropic():
    """The mismatch found in the native case: anisotropic left `no` (or unset) under the anisotropic verifier."""
    from omnidriver.cardiacfoam.validation import _evaluate_ecg_anisotropic_consistency

    context = _ecg_context(
        tissue_type="manufacturedAnisotropicMonodomainVerifier",
        anisotropic="no",
    )
    errors = _evaluate_ecg_anisotropic_consistency(context)
    assert len(errors) == 1
    assert errors[0].field == "ECG.verificationModel.anisotropic"
    assert "must be yes" in errors[0].message

    diagnostics = cross_field_diagnostics(context)
    assert any("must be yes" in d.message for d in diagnostics)


def test_ecg_anisotropic_yes_rejected_when_tissue_verifier_is_not_anisotropic():
    from omnidriver.cardiacfoam.validation import _evaluate_ecg_anisotropic_consistency

    context = _ecg_context(
        tissue_type="manufacturedFDAMonodomainVerifier",
        anisotropic="yes",
    )
    errors = _evaluate_ecg_anisotropic_consistency(context)
    assert len(errors) == 1
    assert errors[0].field == "ECG.verificationModel.anisotropic"
    assert "must match the tissue verifier" in errors[0].message

    diagnostics = cross_field_diagnostics(context)
    assert any("must match the tissue verifier" in d.message for d in diagnostics)


_CUBE = Path(__file__).parent / "fixtures" / "tutorials" / "manufacturedSolutions" / "monodomain" / "cube" / "constant"


def _cube_case(tmp_path, *, anisotropic: str) -> Path:
    """The monodomain manufactured cube's files, whose ecgProperties holds the pseudo-ECG verifier."""
    shutil.copytree(_CUBE, tmp_path / "constant")
    ecg = tmp_path / "constant" / "ecgProperties"
    text = ecg.read_text()
    assert "anisotropic    yes;" in text
    ecg.write_text(text.replace("anisotropic    yes;", f"anisotropic    {anisotropic};"))
    return tmp_path


def test_the_ecg_rules_read_the_domains_of_a_cases_ecg_properties(tmp_path):
    assert _errors(_cube_case(tmp_path / "native", anisotropic="yes")) == []
    [refused] = _errors(_cube_case(tmp_path / "mismatched", anisotropic="no"))
    assert refused.field == "ECG.verificationModel.anisotropic"
    assert "must be yes" in refused.message


@pytest.mark.parametrize("model", ["LandNiedererBatched", "LandNiedererTWorldBatched", "NashPanfilovBatched"])
def test_batched_integrator_does_not_constrain_active_tension_model(model):
    """Batched active-tension models always use explicit Euler and never read it (``batchedActiveTensionModel::advanceSubstep``)."""
    selectors = {"electroModel": "singleCell", "activeTension": "yes"}
    assert _judge("activeTensionProperties", {**selectors, "activeTensionModel": model}) == ()
    cell = {**selectors, "ionicModel": "TNNPcompactBatched", "tissue": "epicardialCells", "batchedIntegrator": "rushLarsen"}
    assert not [d for d in (*_judge("ionicProperties", cell), *cross_field_diagnostics(cell)) if d.field == "batchedIntegrator"]


def test_an_eikonal_case_that_holds_ionic_properties_is_told_the_file_is_not_read(tmp_path):
    """An eikonal myocardium integrates no cell model, so the C++ never opens ionicProperties."""
    files = {
        "electroProperties": _TISSUE, "myocardiumProperties": {"myocardiumModel": "eikonal"},
        "ionicProperties": {"ionicModel": "TNNP"},
    }
    found = [d for d in case_diagnostics(_write_case(tmp_path, files)) if d.code == "electro_file_not_read"]
    assert [(d.source, d.level) for d in found] == [("constant/ionicProperties", "info")]
    assert "eikonal" in found[0].message


def test_an_eikonal_case_that_sets_an_ionic_model_in_myocardium_properties_is_told_where_it_belongs(tmp_path):
    files = {
        "electroProperties": _TISSUE,
        "myocardiumProperties": {"myocardiumModel": "eikonal", "ionicModel": "TNNP"},
    }
    found = [d for d in case_diagnostics(_write_case(tmp_path, files)) if d.code == "electro_key_misplaced"]
    assert [(d.source, d.field, d.level) for d in found] == [("constant/myocardiumProperties", "ionicModel", "warning")]
    assert "ionicProperties" in found[0].message


# -------- Structured constraint evaluation --------
#
# These tests use synthesized DictEntry fixtures rather than the live
# catalog so the assertions stay stable independently of catalog changes.


def _entry(driver_path: str, **overrides) -> DictEntry:
    defaults = {
        "driver_path": driver_path,
        "description": "fixture",
        "value_kind": "word",
        "source_refs": ("ref.C",),
        "phases": frozenset({"physics"}),
    }
    defaults.update(overrides)
    return DictEntry(**defaults)


def _judged(entries, context):
    return tuple(rule_diagnostics(entries, context, document="constant/fixture"))


def test_forbidden_when_flags_violation_in_run():
    """forbidden_when matches AND entry value is set in context → error."""
    entry = _entry("$IONIC.ionicModel", forbidden_when={"myocardiumModel": "eikonal"})
    errors = _judged([entry], {"myocardiumModel": "eikonal", "ionicModel": "TNNP"})
    forbidden_errors = [e for e in errors if "forbidden" in e.message.lower()]
    assert len(forbidden_errors) == 1, (
        f"expected exactly one forbidden_when violation, got: "
        f"{[e.message for e in errors]}"
    )
    assert "myocardiumModel" in forbidden_errors[0].message
    assert "eikonal" in forbidden_errors[0].message


def test_forbidden_when_silent_when_predicate_doesnt_match():
    entry = _entry("$IONIC.ionicModel", forbidden_when={"myocardiumModel": "eikonal"})
    errors = _judged([entry], {"myocardiumModel": "monodomain", "ionicModel": "TNNP"})
    forbidden_errors = [e for e in errors if "forbidden" in e.message.lower()]
    assert forbidden_errors == []


def test_required_when_flags_missing_value():
    entry = _entry(
        "$IONIC.singleCellStimulus.stim_amplitude",
        required_when={"electroModel": "singleCell"},
        phases=frozenset({"stimulus"}),
    )
    errors = _judged([entry], {"electroModel": "singleCell"})
    required_errors = [
        e for e in errors
        if "required" in e.message.lower() and "stim_amplitude" in e.message
    ]
    assert len(required_errors) == 1, (
        f"expected one required_when violation, got: {[e.message for e in errors]}"
    )


def test_required_when_silent_when_value_present():
    entry = _entry(
        "$IONIC.singleCellStimulus.stim_amplitude",
        required_when={"electroModel": "singleCell"},
        phases=frozenset({"stimulus"}),
    )
    assert _judged([entry], {"electroModel": "singleCell", "singleCellStimulus.stim_amplitude": "60"}) == ()


def test_required_when_silent_when_predicate_doesnt_match():
    entry = _entry(
        "$IONIC.singleCellStimulus.stim_amplitude",
        required_when={"electroModel": "singleCell"},
        phases=frozenset({"stimulus"}),
    )
    assert _judged([entry], {"electroModel": "electrophysiology"}) == ()


def test_applicable_when_skips_inapplicable_entry():
    """Skipped entirely: even required=True does not fire."""
    entry = _entry("bidomainOnlyKey", required=True, applicable_when={"myocardiumModel": "bidomain"})
    errors = _judged([entry], {"myocardiumModel": "monodomain"})
    assert errors == (), (
        f"inapplicable entry must not fire required check, got: "
        f"{[e.message for e in errors]}"
    )


def test_mutually_exclusive_with_flags_violation():
    """mutually_exclusive_with takes full driver_path or slot_key form; leaf-only names would collide across groups."""
    entry_a = _entry(
        "$TORSO.phiERefPoint",
        mutually_exclusive_with=("$TORSO.phiEReferenceValue",),
        phases=frozenset({"stimulus"}),
    )
    entry_b = _entry("$TORSO.phiEReferenceValue", phases=frozenset({"stimulus"}))
    errors = _judged([entry_a, entry_b], {"phiERefPoint": "(0 0 0)", "phiEReferenceValue": "0"})
    mutex_errors = [e for e in errors if "mutually exclusive" in e.message.lower()]
    assert len(mutex_errors) >= 1, (
        f"expected mutually-exclusive violation, got: {[e.message for e in errors]}"
    )


def test_tuple_predicate_matches_membership():
    entry = _entry(
        "$IONIC.manufacturedCoeff",
        applicable_when={"ionicModel": (
            "monodomainFDAManufactured",
            "bidomainFDAManufactured",
            "bathBidomainFDAManufactured",
        )},
        required=True,
    )
    assert _judged([entry], {"ionicModel": "TNNP"}) == ()

    errors = _judged([entry], {"ionicModel": "monodomainFDAManufactured"})
    required_errors = [e for e in errors if "required" in e.message.lower()]
    assert len(required_errors) >= 1


def test_applicable_when_matches_a_scope_prefixed_predicate_key():
    """applicable_when keys carry the scope token; it is stripped before comparing against slot_key context."""
    from omnidriver.openfoam.case_rules import applicable_entries

    entry = _entry("$IONIC.gatedByPrefixedKey", applicable_when={"$IONIC.ionicModel": ("TNNP",)})
    assert applicable_entries([entry], {"ionicModel": "TWorld"}) == []
    assert applicable_entries([entry], {"ionicModel": "TNNP"}) == [entry]


def test_applicable_when_matches_a_dynamic_placeholder_sibling_key():
    """A ``<network>`` placeholder in a sibling predicate key matches any configured instance name."""
    from omnidriver.openfoam.case_rules import applicable_entries

    entry = _entry(
        "<network>.useEdgeConductance",
        applicable_when={"<network>.conductionSystemSolver": ("restitutionEikonalSolver1D",)},
    )
    inactive = applicable_entries([entry], {"purkinjeNetwork.conductionSystemSolver": "eikonalSolver1D"})
    assert inactive == []

    active = applicable_entries([entry], {"purkinjeNetwork.conductionSystemSolver": "restitutionEikonalSolver1D"})
    assert active == [entry]


# -------- Solver-coupling evaluator --------
#
# conductionSystemSolver and a network's coupling type fit no DictEntry family; their rules live in
# SOLVER_COMPATIBILITY_RULES, over the composed context's "conductionSystemProperties.<network>.*" keys.

_NETWORKS = "conductionSystemProperties."


def _coupling_context(myocardium: str, *, purkinje: str | None = None, coupler: str | None = None,
                      network: str = "purkinjeNet") -> dict:
    """The composed context of a case with the selected myocardium model and optionally one network's solver and coupling."""
    context: dict = {"myocardiumModel": myocardium}
    if purkinje is not None:
        context[f"{_NETWORKS}{network}.conductionSystemSolver"] = purkinje
    if coupler is not None:
        context[f"{_NETWORKS}{network}.coupling.type"] = coupler
    return context


def test_solver_coupling_silent_when_no_purkinje_pairing():
    errors = cross_field_diagnostics(_coupling_context("monodomain"))
    coupling_errors = [
        e for e in errors
        if "coupling" in e.message.lower() or "coupler" in e.message.lower()
    ]
    assert coupling_errors == []


def test_solver_coupling_valid_monodomain_pair_silent():
    """mono + monodomain1D + reactionDiffusionPvjCoupler emits no coupling error."""
    context = _coupling_context(
        "monodomain",
        purkinje="monodomain1DSolver",
        coupler="reactionDiffusionPvjCoupler",
    )
    errors = cross_field_diagnostics(context)
    coupling_errors = [
        e for e in errors
        if "incompatible" in e.message.lower()
        or "required_coupler" in e.message.lower()
    ]
    assert coupling_errors == [], (
        f"valid pair must not error, got: {[e.message for e in errors]}"
    )


def test_solver_coupling_flags_incompatible_mono_eikonal_pair():
    context = _coupling_context(
        "monodomain",
        purkinje="eikonalSolver",
        coupler="reactionDiffusionPvjCoupler",
    )
    errors = cross_field_diagnostics(context)
    incompat = [e for e in errors if "incompatible" in e.message.lower()]
    assert len(incompat) >= 1, (
        f"expected incompatible-pair error, got: {[e.message for e in errors]}"
    )


def test_solver_coupling_allows_bidomain_with_monodomain1D():
    context = _coupling_context(
        "bidomain",
        purkinje="monodomain1DSolver",
        coupler="reactionDiffusionPvjCoupler",
    )
    errors = cross_field_diagnostics(context)
    bidomain_errors = [
        e for e in errors
        if "bidomain" in e.message.lower() and "purkinje" in e.message.lower()
    ]
    assert len(bidomain_errors) == 0


def test_solver_coupling_flags_wrong_coupler_for_valid_pair():
    """The error cites the pair's required_coupler."""
    context = _coupling_context(
        "monodomain",
        purkinje="monodomain1DSolver",
        coupler="eikonalPvjCoupler",   # wrong; should be reactionDiffusionPvjCoupler
    )
    errors = cross_field_diagnostics(context)
    coupler_errors = [
        e for e in errors
        if "reactiondiffusionpvjcoupler" in e.message.lower()
    ]
    assert len(coupler_errors) >= 1, (
        f"expected error citing reactionDiffusionPvjCoupler, got: "
        f"{[e.message for e in errors]}"
    )


def _named_coupling_context():
    return {
        "myocardiumModel": "monodomain",
        f"{_NETWORKS}a.conductionSystemSolver": "monodomain1DSolver",
        f"{_NETWORKS}b.conductionSystemSolver": "eikonalSolver1D",
        f"{_NETWORKS}a.coupling.type": "reactionDiffusionPvjCoupler",
        f"{_NETWORKS}b.coupling.type": "eikonalMonodomainPvjCoupler",
    }


def test_solver_coupling_resolves_each_named_network_independent_of_order():
    from omnidriver.cardiacfoam.validation import _evaluate_solver_coupling

    context = _named_coupling_context()
    assert _evaluate_solver_coupling(context) == []
    assert _evaluate_solver_coupling(dict(reversed(list(context.items())))) == []


def test_solver_coupling_attributes_only_wrong_named_network_independent_of_order():
    from omnidriver.cardiacfoam.validation import _evaluate_solver_coupling

    context = _named_coupling_context()
    context[f"{_NETWORKS}b.coupling.type"] = "reactionDiffusionPvjCoupler"
    errors = _evaluate_solver_coupling(context)
    assert errors == _evaluate_solver_coupling(dict(reversed(list(context.items()))))
    assert len(errors) == 1
    assert errors[0].field == "b.coupling.type"
    assert errors[0].level == "error"
    assert "eikonalMonodomainPvjCoupler" in errors[0].message


def test_solver_coupling_uncovered_pair_is_explicit_warning_through_cross_field_diagnostics():
    context = _coupling_context(
        "monodomain", purkinje="unreviewedNetworkSolver",
        coupler="reactionDiffusionPvjCoupler",
    )
    warnings = [
        item for item in cross_field_diagnostics(context)
        if "compatibility is unknown" in item.message
    ]
    assert len(warnings) == 1
    assert warnings[0].level == "warning"
    assert warnings[0].field == "purkinjeNet.coupling.type"
    assert "unreviewedNetworkSolver" in warnings[0].message


def test_solver_coupling_judges_a_network_with_no_solver_as_the_default_not_as_its_sibling():
    from omnidriver.cardiacfoam.solver_coupling import DEFAULT_CONDUCTION_SOLVER
    from omnidriver.cardiacfoam.validation import _evaluate_solver_coupling

    context = {
        "myocardiumModel": "monodomain",
        f"{_NETWORKS}a.conductionSystemSolver": "eikonalSolver1D",
        f"{_NETWORKS}a.coupling.type": "eikonalMonodomainPvjCoupler",
        f"{_NETWORKS}b.coupling.type": "reactionDiffusionPvjCoupler",
    }
    assert DEFAULT_CONDUCTION_SOLVER == "monodomain1DSolver"
    assert _evaluate_solver_coupling(context) == []

    context[f"{_NETWORKS}b.coupling.type"] = "eikonalMonodomainPvjCoupler"
    (error,) = _evaluate_solver_coupling(context)
    assert (error.field, error.level) == ("b.coupling.type", "error")
    assert "conductionSystemSolver=monodomain1DSolver" in error.message


def test_solver_coupling_missing_coupler_type_is_scoped_to_its_network():
    from omnidriver.cardiacfoam.validation import _evaluate_solver_coupling

    context = _named_coupling_context()
    del context[f"{_NETWORKS}b.coupling.type"]
    context[f"{_NETWORKS}b.coupling.couplingMode"] = "unidirectional"
    errors = _evaluate_solver_coupling(context)
    assert len(errors) == 1
    assert errors[0].field == "b.coupling.type"
    assert "required" in errors[0].message


def test_solver_coupling_does_not_invent_a_coupling_for_an_uncoupled_network():
    from omnidriver.cardiacfoam.validation import _evaluate_solver_coupling

    context = _named_coupling_context()
    context = {key: value for key, value in context.items() if ".coupling." not in key}
    assert _evaluate_solver_coupling(context) == []


def test_dynamic_required_field_flags_missing_value_scoped_to_its_own_network():
    """purkinjeCV is required per network block: a sibling's solver neither satisfies nor triggers it."""
    context = {
        "myocardiumModel": "eikonal",
        # networkA intentionally omits purkinjeCV.
        "networkA.conductionSystemSolver": "eikonalSolver1D",
        # networkB never needs purkinjeCV under this solver.
        "networkB.conductionSystemSolver": "monodomain1DSolver",
    }
    errors = _judge("conductionSystemProperties", context)
    cv_errors = [e for e in errors if "purkinjeCV" in e.message]

    assert any("networkA" in e.message for e in cv_errors), (
        f"expected a missing-purkinjeCV error scoped to networkA, got: "
        f"{[e.message for e in errors]}"
    )
    assert not any("networkB" in e.message for e in cv_errors), (
        f"networkB must never be flagged for purkinjeCV -- it does not use "
        f"eikonalSolver1D: {[e.message for e in errors]}"
    )


# -------- Cross-fixture regression guard --------
#
# For each representative run, a case at the spec's myocardium and ionic model, every other required key a stub,
# case_diagnostics returns zero error-level violations; a warning is permitted. A failure is an over-restrictive
# structured constraint.


@pytest.mark.parametrize("spec_label", list(_RUNS))
def test_representative_run_has_no_validator_errors(spec_label: str, tmp_path):
    errors = _errors(_filled_case(tmp_path, _RUNS[spec_label]))
    assert errors == [], (
        f"spec='{spec_label}': expected no validator errors for representative run, "
        f"got:\n" + "\n".join(f"  [{e.source}] {e.field}: {e.message}" for e in errors)
    )


# -------- reactionDiffusionPvjCoupler's graph-aware rPvj requirement --------
#
# reactionDiffusionPvjCoupler uses the graph's non-empty "pvjResistances" list
# when present and never reads rPvj; otherwise it calls dict.get<scalar>("rPvj"),
# a FatalError when absent. The check needs the materialized graph, so it
# runs from case_diagnostics, which reads the case's files.

_FIXTURES = Path(__file__).parent / "fixtures"

#: An 11-node graph, kept as input.
_NATIVE_GRAPH = (
    _FIXTURES / "tutorials" / "manufacturedSolutions" / "monodomain" / "coupled1D3DCube" / "constant"
    / "purkinjeGraph.nodes011"
)

#: Native cases the PVJ cases start from, each with one ``purkinjeNetwork`` in its conductionSystemProperties: every
#: key a solver requires is the tutorial's own.
_PVJ_BASE = {
    "monodomain": _FIXTURES / "tutorials/electrophysiologyProtocols/purkinjeRestitution2D/monodomain/constant",
    "eikonal": _FIXTURES / "case_signature/eikonalPurkinje",
}
_NETWORK = "purkinjeNetwork"


def _set_leaves(path, leaves):
    """Sets each dotted key of the dictionary at ``path`` in place, and removes each one given ``None``."""
    from foamlib import FoamFile

    document = FoamFile(path)
    for dotted, value in leaves.items():
        *parents, leaf = dotted.split(".")
        node = document
        for name in parents:
            node = node[name]
        if value is None:
            if leaf in node:
                del node[leaf]
        else:
            node[leaf] = FoamFile.loads(f"v {value};")["v"]


def _pvj_diagnostics(case_root):
    return tuple(d for d in case_diagnostics(case_root) if d.code == "missing_rpvj")


def _build_pvj_case(tmp_path, *, coupler="reactionDiffusionPvjCoupler", myocardium="monodomain",
                    conduction_solver="monodomain1DSolver",
                    set_rpvj=False, graph_present=None, graph_has_resistances=False,
                    scheme=None, root_node="0", rpvj="150.0", pvj_radius=None,
                    mode="unidirectional", kernel="uniform"):
    """A native case's electro files with the network's solver, coupling and root stimulus the test states; a
    ``None`` ``scheme``, ``pvj_radius`` or unset ``rPvj`` is left out of the coupling."""
    constant = tmp_path / "constant"
    constant.mkdir()
    base = _PVJ_BASE[myocardium]
    for name in ("electroProperties", "myocardiumProperties", "ionicProperties", "conductionSystemProperties"):
        if (base / name).is_file():
            shutil.copy(base / name, constant / name)

    leaves = {
        "conductionSystemSolver": conduction_solver,
        "rootStimulus.node": root_node,
        "coupling.type": coupler,
        "coupling.couplingMode": mode,
        "coupling.pvjKernel": kernel,
        "coupling.pvjCouplingScheme": scheme,
        "coupling.rPvj": rpvj if set_rpvj else None,
        "coupling.pvjRadius": pvj_radius,
    }
    if mode == "bidirectional" and conduction_solver == "monodomain1DSolver":
        leaves["purkinjeFibreRadius"] = "1.7e-05"
    if conduction_solver == "eikonalSolver1D":
        leaves["purkinjeCV"] = "[0 1 -1 0 0 0 0] 4.2"
    _set_leaves(constant / "conductionSystemProperties", {f"{_NETWORK}.{key}": value for key, value in leaves.items()})

    if graph_present:
        graph_text = _NATIVE_GRAPH.read_text()
        if graph_has_resistances:
            graph_text += "pvjResistances (150.0 150.0);\n"
        (constant / "purkinjeGraph").write_text(graph_text)


def test_pvj_resistance_silent_when_rpvj_explicitly_set(tmp_path):
    """rPvj supplied directly -- valid regardless of graph/resistance state."""
    _build_pvj_case(tmp_path, set_rpvj=True, graph_present=False)
    diagnostics = _pvj_diagnostics(tmp_path)
    assert diagnostics == ()


def test_pvj_resistance_defers_when_graph_not_yet_materialized(tmp_path):
    """cond2cardiacFOAM generates the graph later, so a missing graph defers rather than errors."""
    _build_pvj_case(tmp_path, set_rpvj=False, graph_present=False)
    diagnostics = _pvj_diagnostics(tmp_path)
    assert diagnostics == ()


def test_pvj_resistance_silent_when_graph_provides_terminal_resistances(tmp_path):
    """The graph's pvjResistances take precedence over rPvj, as in reactionDiffusionPvjCoupler::terminalResistances."""
    _build_pvj_case(
        tmp_path, set_rpvj=False, graph_present=True, graph_has_resistances=True,
    )
    diagnostics = _pvj_diagnostics(tmp_path)
    assert diagnostics == ()


def test_pvj_resistance_errors_when_graph_materialized_without_resistances_and_no_rpvj(tmp_path):
    """With neither source, reactionDiffusionPvjCoupler's dict.get<scalar>("rPvj") would FatalError."""
    _build_pvj_case(
        tmp_path, set_rpvj=False, graph_present=True, graph_has_resistances=False,
    )
    diagnostics = _pvj_diagnostics(tmp_path)
    assert len(diagnostics) == 1
    assert diagnostics[0].level == "error"
    assert "rPvj" in diagnostics[0].message
    assert "purkinjeNetwork" in diagnostics[0].message


def test_pvj_resistance_irrelevant_for_a_different_coupler(tmp_path):
    """eikonalPvjCoupler never reads rPvj, so the check never fires for it."""
    _build_pvj_case(
        tmp_path, coupler="eikonalPvjCoupler",
        myocardium="eikonal", conduction_solver="eikonalSolver1D",
        set_rpvj=False, graph_present=False,
    )
    diagnostics = _pvj_diagnostics(tmp_path)
    assert diagnostics == ()


# -------- the graph file a conduction network names --------
#
# conductionGraph::readFromDict and conductionSystemDomain::readGraphFile stop
# the solver on each of these breaks; case_diagnostics names them before it runs.

def _graph_diagnostics(tmp_path, graph_text, **case):
    _build_pvj_case(tmp_path, set_rpvj=True, **case)
    (tmp_path / "constant" / "purkinjeGraph").write_text(graph_text)
    return [
        (item.code, item.field, item.message) for item in case_diagnostics(tmp_path)
        if item.source == "constant/purkinjeGraph"
    ]


def test_the_native_graph_passes(tmp_path):
    assert _graph_diagnostics(tmp_path, _NATIVE_GRAPH.read_text()) == []


@pytest.mark.parametrize("old,new,field,reason", [
    ("(9 10 0.1 1)", "(9 10 0.1)", "conductionEdges", "entry 9 has 3 values"),
    ("(9 10 0.1 1)", "(9 10 0.1 1)\n    (10 0 0.1 1)", "conductionEdges", "11 edges over 11 nodes"),
    ("(4 5 0.1 1)", "(5 5 0.1 1)", "conductionEdges", "node 0 reaches 10 of 11 nodes"),
    ("(4 5 0.1 1)", "(4 1e400 0.1 1)", "conductionEdges", "entry 4 names a node that is no number"),
    ("(4 5 0.1 1)", "(nan 5 0.1 1)", "conductionEdges", "entry 4 names a node that is no number"),
    ("rootNode\n0;", "rootNode\n11;", "rootNode", "rootNode 11 is outside"),
    ("(5 10);", "(5 11);", "pvjNodes", "[11] are outside"),
    ("    (1 0.166666666667 0.333333333333)\n);\n\nconductionEdges", ");\n\nconductionEdges", "pvjLocations", "1 values for 2"),
    ("    (0.9 0.166666666667 0.333333333333)\n", "", "points", "10 positions for 11 nodes"),
])
def test_a_graph_break_the_solver_stops_on_is_named(tmp_path, old, new, field, reason):
    text = _NATIVE_GRAPH.read_text()
    assert old in text
    found = _graph_diagnostics(tmp_path, text.replace(old, new, 1))
    assert [(code, name) for code, name, _ in found] == [("conduction_graph_invalid", field)]
    assert reason in found[0][2]


@pytest.mark.parametrize("resistances,case,refused", [
    ("(150)", {}, True),
    ("(150 150 150)", {}, False),
    ("(150 150 150)", {"scheme": "implicit"}, True),
    ("(150)", {"coupler": "eikonalMonodomainPvjCoupler", "conduction_solver": "restitutionEikonalSolver1D"}, True),
    ("(150 150 150)", {"coupler": "eikonalMonodomainPvjCoupler", "conduction_solver": "restitutionEikonalSolver1D"}, False),
    ("(150)", {"coupler": "eikonalPvjCoupler", "myocardium": "eikonal", "conduction_solver": "eikonalSolver1D"}, False),
])
def test_a_resistance_list_of_the_wrong_length_is_refused_where_a_coupler_reads_past_it(tmp_path, resistances, case, refused):
    text = _NATIVE_GRAPH.read_text() + f"pvjResistances {resistances};\n"
    found = [(code, field) for code, field, _ in _graph_diagnostics(tmp_path, text, **case)]
    assert found == ([("conduction_graph_invalid", "pvjResistances")] if refused else [])


@pytest.mark.parametrize("old,new,reason", [
    ("(2 3 0.1 1)", "(2 3 0 1)", "1 edge whose length is not above 0, which the solvers divide by or sort on: entry 2 has 0"),
    ("(2 3 0.1 1)", "(2 3 -0.1 1)", "1 edge whose length is not above 0, which the solvers divide by or sort on: entry 2 has -0.1"),
    ("(2 3 0.1 1)", "(2 3 nan 1)", "1 edge whose length is not above 0, which the solvers divide by or sort on: entry 2 has nan"),
    ("(2 3 0.1 1)", "(2 3 0.1 -1)", "1 edge whose conductance is not 0 or more, 0 being a blocked edge: entry 2 has -1"),
    ("(2 3 0.1 1)", "(2 3 0.1 nan)", "1 edge whose conductance is not 0 or more, 0 being a blocked edge: entry 2 has nan"),
    ("(2 3 0.1 1)", "(2 3.5 0.1 1)", "entry 2 names node 2 and 3.5; the solver truncates"),
    ("(2 3 0.1 1)", "(2 -3 0.1 1)", "names a negative node index"),
])
def test_an_edge_the_solvers_divide_by_or_truncate_is_named(tmp_path, old, new, reason):
    text = _NATIVE_GRAPH.read_text()
    assert old in text
    found = _graph_diagnostics(tmp_path, text.replace(old, new, 1))
    assert [(code, name) for code, name, _ in found] == [("conduction_graph_invalid", "conductionEdges")]
    assert reason in found[0][2]


def test_a_blocked_edge_is_no_break(tmp_path):
    """conductionBlock severs a bundle branch by zeroing an edge's conductance."""
    text = _NATIVE_GRAPH.read_text()
    assert _graph_diagnostics(tmp_path, text.replace("(2 3 0.1 1)", "(2 3 0.1 0)", 1)) == []


def test_every_bad_edge_is_counted_and_the_first_few_shown(tmp_path):
    text = _NATIVE_GRAPH.read_text()
    for edge in ("(0 1 0.1 1)", "(1 2 0.1 1)", "(2 3 0.1 1)"):
        text = text.replace(edge, edge.replace("0.1", "0", 1), 1)
    (_, _, message), = _graph_diagnostics(tmp_path, text)
    assert "holds 3 edges whose length is not above 0, which the solvers divide by or sort on: entry 0 has 0, entry 1 has 0, entry 2 has 0" in message


@pytest.mark.parametrize("resistances,reason", [
    ("(150 0)", "1 junction whose resistance is not above 0, which a junction current is divided by: entry 1 has 0"),
    ("(-150 150)", "entry 0 has -150"),
    ("(150 nan)", "entry 1 has nan"),
])
def test_a_junction_resistance_that_is_not_positive_is_named(tmp_path, resistances, reason):
    found = _graph_diagnostics(tmp_path, _NATIVE_GRAPH.read_text() + f"pvjResistances {resistances};\n")
    assert [(code, name) for code, name, _ in found] == [("conduction_graph_invalid", "pvjResistances")]
    assert reason in found[0][2]


# -------- the graph against the rest of the case --------
#
# conductionSystemDomain::readRootStimulus and pvjMapper accept what the graph and the mesh
# hold beside them without a message; the checks below name it before the run.

_ROOT_NODE = "purkinjeNetwork.rootStimulus.node"


def _case_findings(tmp_path, *, graph_text=None, mesh=None, **case):
    """``(level, code, field, message)`` of every finding of a case holding the native graph, and the unit-cube mesh
    in the points layout ``mesh`` names unless it is ``None``, bar the catalogue's own rules."""
    _build_pvj_case(tmp_path, **{"set_rpvj": True, **case})
    (tmp_path / "constant" / "purkinjeGraph").write_text(graph_text or _NATIVE_GRAPH.read_text())
    if mesh is not None:
        (tmp_path / "constant" / "polyMesh").mkdir()
        (tmp_path / "constant" / "polyMesh" / "points").write_text(_CUBE_POINTS.replace("LAYOUT", mesh))
    return [
        (item.level, item.code, item.field, item.message) for item in case_diagnostics(tmp_path)
        if item.code != "catalog_rule"
    ]


@pytest.mark.parametrize("node,refused", [("0", False), ("10", False), ("11", True), ("100000", True)])
def test_a_root_stimulus_node_past_the_graph_is_refused(tmp_path, node, refused):
    found = _case_findings(tmp_path, root_node=node)
    assert [(level, code, field) for level, code, field, _ in found] == (
        [("error", "conduction_graph_invalid", _ROOT_NODE)] if refused else []
    )
    if refused:
        assert f"is {node}, outside the nodes 0 to 10 of constant/purkinjeGraph" in found[0][3]


def test_a_negative_root_stimulus_node_breaks_the_catalogue_bound(tmp_path):
    _build_pvj_case(tmp_path, set_rpvj=True, graph_present=True, root_node="-1")
    assert [(item.code, item.field) for item in case_diagnostics(tmp_path)] == [("catalog_rule", _ROOT_NODE)]


@pytest.mark.parametrize("rpvj,refused", [("150.0", False), ("0", True), ("-10", True)])
def test_a_coupling_resistance_that_is_not_positive_breaks_the_catalogue_bound(tmp_path, rpvj, refused):
    _build_pvj_case(tmp_path, set_rpvj=True, rpvj=rpvj)
    assert [item.field for item in case_diagnostics(tmp_path)] == (["purkinjeNetwork.coupling.rPvj"] if refused else [])


#: blockMesh's points for the cube mesh of monodomain/coupled1D3DCube (system/blockMeshDict.3D), as OpenFOAM lays out the file.
_CUBE_POINTS = (
    "FoamFile\n{\n    version 2.0;\n    format LAYOUT;\n    class vectorField;\n    object points;\n}\n\n8\n(\n"
    "(0 0 0)\n(1 0 0)\n(1 1 0)\n(0 1 0)\n(0 0 1)\n(1 0 1)\n(1 1 1)\n(0 1 1)\n)\n"
)


def _graph_with_second_junction_moved(dx=0.0, dy=0.0):
    """The native graph with its second pvjLocation, the one at the mesh's x = 1 face, moved; its node stays."""
    old = "    (1 0.166666666667 0.333333333333)\n)"
    assert old in _NATIVE_GRAPH.read_text()
    return _NATIVE_GRAPH.read_text().replace(old, f"    ({1 + dx!r} {0.166666666667 + dy!r} 0.333333333333)\n)", 1)


def test_the_native_graph_in_its_own_mesh_is_judged_and_passes(tmp_path):
    assert _case_findings(tmp_path, mesh="ascii") == []


def test_a_graph_in_millimetres_against_a_mesh_in_metres_is_refused(tmp_path):
    """pvjMapper then couples every junction to the nearest cell without a message."""
    text = _NATIVE_GRAPH.read_text().replace(
        "    (0 0.166666666667 0.333333333333)\n    (1 0.166666666667 0.333333333333)\n",
        "    (0 166.666666667 333.333333333)\n    (1000 166.666666667 333.333333333)\n",
    )
    found = _case_findings(tmp_path, graph_text=text, mesh="ascii")
    assert [(level, code) for level, code, _, _ in found] == [("error", "conduction_graph_invalid")]
    assert "2 of 2 pvjLocations lie more than purkinjeNetwork.coupling's pvjRadius (0.0005 m) outside the mesh's bounding box (0 0 0) to (1 1 1)" in found[0][3]
    assert "junction 0 at (0 166.667 333.333) is 371.337 m outside it" in found[0][3]


@pytest.mark.parametrize("radius,distance,refused", [(None, 0.0004, False), (None, 0.0006, True), ("0.11", 0.1, False), ("0.11", 0.12, True)])
def test_a_junction_beyond_the_pvj_radius_of_the_mesh_is_refused(tmp_path, radius, distance, refused):
    found = _case_findings(tmp_path, graph_text=_graph_with_second_junction_moved(dx=distance), pvj_radius=radius, mesh="ascii")
    assert [(level, code, field) for level, code, field, _ in found if level == "error"] == (
        [("error", "conduction_graph_invalid", "pvjLocations")] if refused else []
    )


def test_a_location_away_from_its_nodes_position_is_left_to_the_solver(tmp_path):
    """A surface-grown junction need not sit on its node's points position; the solver couples at the location."""
    assert _case_findings(tmp_path, graph_text=_graph_with_second_junction_moved(dy=0.01)) == []


def test_an_unreadable_mesh_leaves_the_junctions_to_the_solver(tmp_path):
    found = _case_findings(tmp_path, mesh="compressed")
    assert [(level, code, field) for level, code, field, _ in found] == [("info", "conduction_graph_unjudged", "pvjLocations")]
    assert "no ascii or binary list of points" in found[0][3]


def test_a_case_without_a_mesh_is_judged_against_none(tmp_path):
    """A junction far outside any mesh the case has yet to make is the mesh step's to meet, not a break."""
    assert _case_findings(tmp_path, graph_text=_graph_with_second_junction_moved(dx=50.0)) == []
