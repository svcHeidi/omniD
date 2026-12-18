from __future__ import annotations

import unittest
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.artifacts_predictor import _exported_ionic_variables, _predict_monodomain
from omnidriver.cardiacfoam.dict_entries_catalog import ELECTRO_ENTRY_GROUPS
from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin
from omnidriver.cardiacfoam.active_tension_catalog import ACTIVE_TENSION_MODEL_CATALOG
from omnidriver.cardiacfoam.common_dict_entries import PHYSICS_PROPERTY_ENTRIES
from omnidriver.cardiacfoam.detection import (
    active_tension_export_list,
    active_tension_model_name,
    ionic_export_list,
    verification_model_type,
)
from omnidriver.cardiacfoam.electro_files import ELECTRO_FILES, ElectroCase, read_electro_case
from omnidriver.cardiacfoam.ionic_model_catalog import IONIC_MODEL_CATALOG
from omnidriver.core.plugin_interface import driver_context as _driver_context
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin
from cardiacfoam_assertions import assert_foam_entry

# Two adapters are installed side by side, so there is no ambient default.
_CTX = _driver_context(OpenFOAMEnvironmentPlugin(), CardiacFoamPlugin(), source="test:dict_entries_catalog")

VALID_PHASES = {"anatomy", "physics", "stimulus", "solver"}


class TestDictEntryCatalog(unittest.TestCase):
    def test_catalog_contains_core_physics_and_electro_paths(self) -> None:
        physics_paths = {entry.driver_path for entry in PHYSICS_PROPERTY_ENTRIES}
        self.assertEqual(physics_paths, {"type"})

        documented = {entry.driver_path for entry in _CTX.stack.call("get_dict_entries")}
        expected = {
            "electroModel",
            "myocardiumModel",
            "solutionAlgorithm",
            "$IONIC.ionicModel",
            "$IONIC.tissue",
            "$IONIC.dimension",
            "$IONIC.writeAfterTime",
            "$IONIC.utilities",
            "$IONIC.initSampleCell",
            "$IONIC.outputVariables.export",
            "$ACTIVE_TENSION.outputVariables.export",
            "$IONIC.singleCellStimulus.stim_period_S1",
            "externalStimulus.stimulusIntensity",
            "eikonalAdvectionDiffusionApproach",
            "$TORSO.cellZones",
            "<network>.conductionSystemSolver",
            "<domain>.ecgSolver",
            "$ACTIVE_TENSION.activeTensionModel",
            "$ACTIVE_TENSION.couplingSignal",
        }
        self.assertTrue(expected.issubset(documented))

    def test_the_catalogue_holds_one_group_per_electro_file(self) -> None:
        self.assertEqual(set(ELECTRO_ENTRY_GROUPS), set(ELECTRO_FILES))
        for name in ELECTRO_FILES:
            self.assertEqual(CardiacFoamPlugin.get_dictionary_catalog().entries_for(name), ELECTRO_ENTRY_GROUPS[name])

    def test_catalog_paths_are_unique(self) -> None:
        documented = [entry.driver_path for entry in _CTX.stack.call("get_dict_entries")]
        self.assertEqual(len(documented), len(set(documented)))

    def test_catalog_exposes_gui_value_hints_for_key_entries(self) -> None:
        type_entry = PHYSICS_PROPERTY_ENTRIES[0]
        self.assertEqual(type_entry.value_kind, "enum")
        self.assertIn("electroMechanicalModel", type_entry.enum_values)

        monodomain_entries = {
            entry.driver_path: entry for entry in ELECTRO_ENTRY_GROUPS["myocardiumProperties"]
        }
        self.assertEqual(
            monodomain_entries["externalStimulus.stimulusLocationMin"].value_kind,
            "vector3",
        )
        self.assertEqual(
            monodomain_entries["externalStimulus.stimulusIntensity"].value_kind,
            "dimensioned_scalar",
        )

        ecg_entries = {entry.driver_path: entry for entry in ELECTRO_ENTRY_GROUPS["ecgProperties"]}
        torso = ecg_entries["<domain>.torsoSurface"]
        self.assertEqual((torso.value_kind, torso.required), ("string", False))
        self.assertTrue(
            ecg_entries[
                "<domain>.electrodePositions.<electrode>"
            ].dynamic_path
        )

        active_tension = {
            entry.driver_path: entry
            for entry in ELECTRO_ENTRY_GROUPS["activeTensionProperties"]
        }
        self.assertIn(
            "LandNiedererTWorld",
            active_tension["$ACTIVE_TENSION.activeTensionModel"].enum_values,
        )
        self.assertIn(
            "LandNiedererTWorldBatched",
            active_tension["$ACTIVE_TENSION.activeTensionModel"].enum_values,
        )
        self.assertEqual(
            set(active_tension["$ACTIVE_TENSION.activeTensionModel"].enum_values),
            set(ACTIVE_TENSION_MODEL_CATALOG),
        )
        signal = active_tension["$ACTIVE_TENSION.couplingSignal"]
        self.assertEqual(signal.enum_values, ("Vm", "vm", "Cai", "cai"))
        self.assertEqual(
            set(signal.applicable_when["activeTensionModel"]),
            {"NashPanfilov", "NashPanfilovBatched", "LandNiedererBatched", "LandNiedererTWorldBatched"},
        )

    def test_each_recommended_export_is_a_name_the_model_offers(self):
        for name, model in ACTIVE_TENSION_MODEL_CATALOG.items():
            self.assertLessEqual(set(model.recommended_exports), set(model.output_variables), name)


class TestConductionSystemSchemaContract(unittest.TestCase):
    """Verifies that conductionSystemProperties' group uses the keys the C++ code actually reads: one entry per network."""

    def setUp(self):
        self.entries = {
            e.driver_path: e
            for e in ELECTRO_ENTRY_GROUPS["conductionSystemProperties"]
        }

    def test_conduction_domain_selector_key_is_conductionSystemDomain(self):
        self.assertIn("<network>.conductionSystemDomain", self.entries)

    def test_graph_file_is_documented_on_the_network(self):
        self.assertIn("<network>.graphFile", self.entries)
        self.assertNotIn("<network>.pvjNodes", self.entries)
        self.assertNotIn("<network>.pvjLocations", self.entries)

    def test_root_stimulus_sub_entries_documented(self):
        for sub in ("startTime", "startTimeList", "duration", "intensity", "node"):
            self.assertIn(f"<network>.rootStimulus.{sub}", self.entries, f"rootStimulus.{sub} not documented")

    def test_root_stimulus_start_time_list_matches_solver_fallback_semantics(self):
        prefix = "<network>.rootStimulus."
        start_time = self.entries[prefix + "startTime"]
        start_time_list = self.entries[prefix + "startTimeList"]

        self.assertEqual(start_time.value_kind, "scalar")
        self.assertEqual(start_time_list.value_kind, "scalar_list")
        self.assertEqual(start_time.unit, "s")
        self.assertEqual(start_time_list.unit, "s")
        self.assertIn(
            "src/electroModels/electroDomains/conductionSystemDomain/"
            "conductionSystemDomain.C",
            start_time_list.source_refs,
        )
        self.assertIn("fallback", start_time.notes)
        self.assertIn("takes precedence", start_time_list.description)

    def test_root_stimulus_start_time_list_source_fixture_parses(self):
        fixture = (
            Path(__file__).with_name("fixtures") / "tutorials" / "electrophysiologyProtocols"
            / "purkinjeRestitution2D" / "monodomain" / "constant" / "conductionSystemProperties"
        )
        assert_foam_entry(
            fixture,
            "startTimeList",
            "(0.01 0.3)",
            scope=("purkinjeNetwork", "rootStimulus"),
        )

    def test_personalized_templates_schema_and_source_fixture(self):
        ecg_entries = {
            entry.driver_path: entry
            for entry in ELECTRO_ENTRY_GROUPS["ecgProperties"]
        }
        prefix = (
            "<domain>.personalizedTemplates."
        )
        expected = {
            "ionicModelConfig.ionicModel",
            "ionicModelConfig.tissue",
            "ionicModelConfig.solver",
            "ionicModelConfig.absTol",
            "ionicModelConfig.relTol",
            "ionicModelConfig.batchedSubsteps",
            "ionicModelConfig.singleCellStimulus.stim_start",
            "ionicModelConfig.singleCellStimulus.stim_period_S1",
            "ionicModelConfig.singleCellStimulus.stim_duration",
            "ionicModelConfig.singleCellStimulus.stim_amplitude",
            "ionicModelConfig.singleCellStimulus.nstim1",
            "ionicModelConfig.singleCellStimulus.nstim2",
            "nBeats", "duration", "dt",
        }
        self.assertTrue({prefix + leaf for leaf in expected}.issubset(ecg_entries))
        self.assertEqual(ecg_entries[prefix + "duration"].unit, "s")
        self.assertEqual(
            ecg_entries[prefix + "ionicModelConfig.singleCellStimulus.stim_period_S1"].unit,
            "ms",
        )

    def test_nested_ecg_verification_model_is_a_supported_source_alias(self):
        entries = {
            entry.driver_path: entry
            for entry in ELECTRO_ENTRY_GROUPS["ecgProperties"]
        }
        prefix = "<domain>.verificationModel."
        for leaf in ("type", "enabled", "dimension", "referenceQuadratureOrder", "checkQuadratureOrders"):
            self.assertIn(prefix + leaf, entries)
        self.assertEqual(
            entries[prefix + "type"].enum_values,
            (
                "manufacturedPseudoECGVerifier",
                "manufacturedEikonalECGVerifier",
                "manufacturedLeadFieldECGVerifier",
                "manufacturedShellLeadFieldECGVerifier",
            ),
        )
        self.assertNotIn(prefix + "alpha", entries)
        self.assertEqual(entries[prefix + "k"].value_kind, "vector3")
        self.assertEqual(
            {leaf: (entries[prefix + leaf].enum_values, entries[prefix + leaf].default) for leaf in ("template", "domain")},
            {"template": (("singleEvent", "sine"), "singleEvent"), "domain": (("cube", "shell"), "cube")},
        )
        self.assertEqual(
            {leaf: (entries[prefix + leaf].value_kind, entries[prefix + leaf].default) for leaf in ("templateDuration", "templateRise")},
            {"templateDuration": ("scalar", "64"), "templateRise": ("scalar", "4")},
        )

    def test_network_chi_and_cm_documented(self):
        self.assertIn("<network>.chi", self.entries)
        self.assertIn("<network>.cm", self.entries)


class TestNetworkCouplingSchemaContract(unittest.TestCase):
    """Verifies that each network's ``coupling`` block, in conductionSystemProperties, owns the coupling schema."""

    def setUp(self):
        self.entries = {
            e.driver_path: e
            for e in ELECTRO_ENTRY_GROUPS["conductionSystemProperties"]
        }

    def test_coupler_selector_key_is_the_couplings_type(self):
        self.assertIn("<network>.coupling.type", self.entries)
        self.assertIn("reactionDiffusionPvjCoupler", self.entries["<network>.coupling.type"].enum_values)

    def test_coupling_helper_keys_documented(self):
        for key in ("rPvj", "pvjRadius", "pvjCouplingScheme", "couplingMode"):
            self.assertIn(f"<network>.coupling.{key}", self.entries)

    def test_myocardium_properties_owns_electrophysics_advance_scheme(self):
        myocardium_entries = {
            e.driver_path: e
            for e in ELECTRO_ENTRY_GROUPS["myocardiumProperties"]
        }
        self.assertEqual(
            myocardium_entries["electrophysicsAdvanceScheme"].enum_values,
            ("staggeredElectrophysicsAdvanceScheme",),
        )


def test_existing_entries_in_catalog_have_empty_defaults() -> None:
    """Structured-constraint fields default empty; adopting them is opt-in per entry."""
    all_entries = list(PHYSICS_PROPERTY_ENTRIES)
    for group in ELECTRO_ENTRY_GROUPS.values():
        all_entries.extend(group)
    assert len(all_entries) > 80
    for entry in all_entries:
        assert isinstance(entry.applicable_when, dict)
        assert isinstance(entry.forbidden_when, dict)
        assert isinstance(entry.required_when, dict)
        assert isinstance(entry.mutually_exclusive_with, tuple)


_HEADER = "FoamFile{ version 2.0; format ascii; class dictionary; object x; }\n"
_TISSUE_ROOT = "electroModel electrophysiology;\ntorsoCoupling none;\nconductionSystem no;\necg no;\n"
_SINGLE_CELL_ROOT = "electroModel singleCell;\nactiveTension yes;\n"


def _case(root: Path, **files: str) -> ElectroCase:
    (root / "constant").mkdir(parents=True)
    for name, text in files.items():
        (root / "constant" / name).write_text(_HEADER + text)
    case = read_electro_case(root)
    assert case is not None
    return case


def _monodomain(root: Path, ionic: str, myocardium: str = "") -> ElectroCase:
    return _case(
        root, electroProperties=_TISSUE_ROOT, myocardiumProperties="myocardiumModel monodomain;\n" + myocardium,
        ionicProperties=ionic,
    )


def _single_cell_with_tension(root: Path, tension: str, *, root_text: str = _SINGLE_CELL_ROOT) -> ElectroCase:
    return _case(
        root, electroProperties=root_text, ionicProperties="ionicModel TNNP;\n", activeTensionProperties=tension,
    )


def test_verification_model_type_is_myocardium_propertiess_type(tmp_path) -> None:
    case = _monodomain(
        tmp_path, "ionicModel monodomainFDAManufactured;\n",
        "verificationModel\n{\n    type manufacturedFDAMonodomainVerifier;\n}\n",
    )
    assert verification_model_type(case) == "manufacturedFDAMonodomainVerifier"


def test_verification_model_type_absent_returns_none(tmp_path) -> None:
    assert verification_model_type(_monodomain(tmp_path, "ionicModel TNNP;\n")) is None


@pytest.mark.parametrize("model", ["NashPanfilov", "GoktepeKuhl"])
def test_active_tension_model_name_is_activeTensionProperties_active_tension_model(tmp_path, model) -> None:
    case = _single_cell_with_tension(tmp_path, f"activeTensionModel {model};\n")
    assert active_tension_model_name(case) == model


def test_active_tension_model_name_is_none_when_the_file_names_none(tmp_path) -> None:
    case = _single_cell_with_tension(tmp_path, "outputVariables { export (Ta); }\n")
    assert active_tension_model_name(case) is None


def test_active_tension_is_not_read_when_the_single_cell_turns_it_off(tmp_path) -> None:
    case = _single_cell_with_tension(
        tmp_path, "activeTensionModel NashPanfilov;\n", root_text="electroModel singleCell;\nactiveTension no;\n",
    )
    assert active_tension_model_name(case) is None
    assert active_tension_export_list(case) is None


def test_detects_ta_export(tmp_path) -> None:
    case = _single_cell_with_tension(tmp_path, "activeTensionModel NashPanfilov;\noutputVariables { export ( Ta ); }\n")
    assert active_tension_export_list(case) == ("Ta",)


def test_active_tension_export_list_is_none_when_absent(tmp_path) -> None:
    assert active_tension_export_list(_single_cell_with_tension(tmp_path, "activeTensionModel NashPanfilov;\n")) is None


class TestEmptyExportListIsKnownEmpty:
    """An explicit ``export ()`` is known and empty; ``None`` means no ``export`` entry."""

    @staticmethod
    def _ionic(export: str, ionic_model: str = "AlievPanfilov") -> str:
        return f"ionicModel {ionic_model};\noutputVariables\n{{\n    export ( {export} );\n}}\n"

    def test_empty_ionic_export_detects_as_empty_tuple_not_none(self, tmp_path) -> None:
        declared = ionic_export_list(_monodomain(tmp_path, self._ionic("")))
        assert declared is not None, "empty export () must not be reported as unknown"
        assert declared == ()

    def test_empty_active_tension_export_detects_as_empty_tuple_not_none(self, tmp_path) -> None:
        case = _single_cell_with_tension(tmp_path, "activeTensionModel NashPanfilov;\noutputVariables { export (); }\n")
        declared = active_tension_export_list(case)
        assert declared is not None, "empty export () must not be reported as unknown"
        assert declared == ()

    def test_predictor_honours_empty_export_over_catalog_defaults(self, tmp_path) -> None:
        # The catalog must actually recommend something, or this test would
        # pass for the wrong reason.
        assert IONIC_MODEL_CATALOG["AlievPanfilov"].recommended_exports

        assert _exported_ionic_variables(_monodomain(tmp_path, self._ionic("")), "AlievPanfilov") == ()

    def test_predictor_exports_nothing_when_export_entry_absent(self, tmp_path) -> None:
        case = _monodomain(tmp_path, "ionicModel AlievPanfilov;\n")
        assert _exported_ionic_variables(case, "AlievPanfilov") == ()

    def test_predictor_export_filter_matches_every_ionic_catalog_entry(self, tmp_path) -> None:
        """The catalog, not a tutorial result, defines exportable field names."""
        unsupported = "notAnIonicCatalogSymbol"
        for model_name, entry in IONIC_MODEL_CATALOG.items():
            supported = next(iter(entry.states + entry.algebraic))
            assert unsupported not in entry.states + entry.algebraic
            case = _monodomain(tmp_path / model_name, self._ionic(f"Vm {supported} {unsupported}", model_name))

            assert _exported_ionic_variables(case, model_name) == ("Vm", supported), model_name
            predicted = _predict_monodomain(case, None, model_name)
            assert [artifact.artifact_id for artifact in predicted] == [
                "monodomain_vm_series", f"monodomain_{supported.lower()}_series",
            ], model_name


if __name__ == "__main__":
    unittest.main()


def _all_entries():
    yield from PHYSICS_PROPERTY_ENTRIES
    for group in ELECTRO_ENTRY_GROUPS.values():
        yield from group


def test_every_dict_entry_has_at_least_one_phase():
    unclassified = [e for e in _all_entries() if not e.phases]
    assert not unclassified, (
        f"{len(unclassified)} entries have no phases: "
        + ", ".join(e.driver_path for e in unclassified[:10])
    )


def test_every_phase_value_is_a_valid_literal():
    invalid = []
    for e in _all_entries():
        bad = [p for p in e.phases if p not in VALID_PHASES]
        if bad:
            invalid.append((e.driver_path, bad))
    assert not invalid, f"invalid phases: {invalid}"
