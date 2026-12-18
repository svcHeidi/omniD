"""What the cardiacFOAM stack predicts a case will write: the artifacts each solver, export list,
ECG, Purkinje, verification and active-tension block declare, and the utility steps of a DAG."""
from __future__ import annotations

import fnmatch
import shutil
import tempfile
import unittest
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.artifacts_predictor import _predict_verification, predict_cardiac_artifacts
from omnidriver.cardiacfoam.electro_files import ElectroCase, read_electro_case
from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.runtime.artifacts import predict_data_artifacts as _predict
from utility_tree import with_utilities
from omnidriver.core.runtime.models import (
    DataArtifact,
    TutorialSpec,
)


def predict_data_artifacts(case_root, spec, *, driver_context=None):
    """What the stack predicts beyond the driver's own state and log records."""
    predicted = _predict(case_root, spec, driver_context=driver_context or load_plugin_context("cardiacfoam"))
    return tuple(a for a in predicted if a.produced_by != "omnidriver")


def _make_spec(
    case_root: Path,
    *,
    expected_artifacts: tuple[DataArtifact, ...] = (),
) -> TutorialSpec:
    metadata: dict[str, object] = {
        "setup_root": str(case_root),
        "output_dir": str(case_root / "output"),
    }
    if expected_artifacts:
        metadata["expected_artifacts"] = expected_artifacts
    return TutorialSpec(
        name="fixture",
        case_root=case_root,
        metadata=metadata,
    )


_HEADER = "FoamFile{ version 2.0; format ascii; class dictionary; object x; }\n"


def _write(case_root: Path, *, region: str | None = None, **files: str) -> Path:
    """Write each ``name=text`` into ``constant/`` (or ``constant/<region>/``): the electro files a case declares."""
    constant = case_root / "constant" / region if region else case_root / "constant"
    constant.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (constant / name).write_text(_HEADER + text)
    return case_root


def _ionic_text(ionic_model: str, *, tissue: str | None = None, export_list: tuple[str, ...] | None = None) -> str:
    tissue_line = "" if tissue is None else f"tissue {tissue};\n"
    export = "" if export_list is None else f"outputVariables {{ export ({' '.join(export_list)}); }}\n"
    return f"ionicModel {ionic_model};\n{tissue_line}{export}"


def _write_single_cell_electro_properties(
    case_root: Path,
    *,
    ionic_model: str = "AlievPanfilov",
    tissue: str = "myocyte",
    export_list: tuple[str, ...] | None = None,
) -> None:
    """Synthesize the minimum-viable single-cell case: the root and ionicProperties."""
    _write(
        case_root,
        electroProperties="electroModel singleCell;\nactiveTension no;\n",
        ionicProperties=_ionic_text(ionic_model, tissue=tissue, export_list=export_list),
    )


class TestPredictorSingleCell(unittest.TestCase):
    def test_emits_artifact_with_the_variables_the_case_exports(self) -> None:
        """The case's export list names the variables; the ionic model catalog says which of them the model can export."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_single_cell_electro_properties(
                case_root, ionic_model="AlievPanfilov", export_list=("u", "recovery_r")
            )
            spec = _make_spec(case_root)

            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            trace = next(a for a in artifacts if a.artifact_id == "single_cell_trace")
            self.assertEqual(trace.produced_by, "singleCellSolver")
            self.assertEqual(
                trace.path_pattern,
                "postProcessing/*.txt",
            )
            self.assertIn("u", trace.variables)
            self.assertIn("recovery_r", trace.variables)

    def test_variables_change_with_ionic_model(self) -> None:
        """Convergence guard: the predictor must return different variables for different ionic models."""
        with tempfile.TemporaryDirectory() as temp_a, tempfile.TemporaryDirectory() as temp_b:
            case_a = Path(temp_a) / "case"
            case_b = Path(temp_b) / "case"
            case_a.mkdir()
            case_b.mkdir()
            _write_single_cell_electro_properties(case_a, ionic_model="TNNP", export_list=("V", "Ca_i"))
            _write_single_cell_electro_properties(case_b, ionic_model="AlievPanfilov", export_list=("u", "Ca_i"))

            artifacts_tnnp = predict_data_artifacts(case_a, _make_spec(case_a))
            artifacts_ap = predict_data_artifacts(case_b, _make_spec(case_b))

            trace_tnnp = next(a for a in artifacts_tnnp if a.artifact_id == "single_cell_trace")
            trace_ap = next(a for a in artifacts_ap if a.artifact_id == "single_cell_trace")

            self.assertNotEqual(
                set(trace_tnnp.variables), set(trace_ap.variables),
                "predictor returned identical variables for two different "
                "ionic models — catalog consultation is broken",
            )
            # The same request names a calcium state TNNP has and AlievPanfilov lacks.
            self.assertIn("Ca_i", trace_tnnp.variables)
            self.assertNotIn("Ca_i", trace_ap.variables)


    def test_unknown_ionic_model_returns_only_vm_and_empty_trace(self) -> None:
        """The predictor must not raise on a model name absent from the catalog — agents may mutate dicts to an as-yet-undefined model."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_single_cell_electro_properties(
                case_root, ionic_model="NotARealModel"
            )
            spec = _make_spec(case_root)

            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            self.assertIn("single_cell_trace", ids)
            trace = next(a for a in artifacts if a.artifact_id == "single_cell_trace")
            self.assertEqual(trace.variables, ())


class TestPredictorMergesStaticOverride(unittest.TestCase):
    def test_static_expected_artifacts_passed_through(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_single_cell_electro_properties(case_root)
            static = DataArtifact(
                artifact_id="exact_error_norm",
                path_pattern="postProcessing/exact_error.json",
                format="json_summary",
                description="L2 error vs analytic solution",
            )
            spec = _make_spec(case_root, expected_artifacts=(static,))

            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            self.assertIn("exact_error_norm", ids)

    def test_static_wins_on_artifact_id_collision(self) -> None:
        """spec.metadata['expected_artifacts'] is the authoring escape hatch."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_single_cell_electro_properties(case_root)

            # Discover what the derived artifact_ids are, then collide on one.
            derived = predict_data_artifacts(case_root, _make_spec(case_root))
            self.assertGreater(len(derived), 0)
            colliding_id = derived[0].artifact_id

            static = DataArtifact(
                artifact_id=colliding_id,
                path_pattern="custom/path",
                format="csv_probe",
                description="hand-authored override",
            )
            spec = _make_spec(case_root, expected_artifacts=(static,))

            artifacts = predict_data_artifacts(case_root, spec)
            by_id = {a.artifact_id: a for a in artifacts}
            self.assertEqual(by_id[colliding_id].description, "hand-authored override")
            self.assertEqual(by_id[colliding_id].path_pattern, "custom/path")


def _root_text(*, ecg: bool = False, conduction_system: bool = False) -> str:
    return (
        "electroModel electrophysiology;\ntorsoCoupling none;\n"
        f"conductionSystem {'yes' if conduction_system else 'no'};\necg {'yes' if ecg else 'no'};\n"
    )


def _write_pde_electro_properties(
    case_root: Path,
    *,
    model: str,
    ionic_model: str = "TNNP",
    export_list: tuple[str, ...] | None = None,
    region: str | None = None,
    **files: str,
) -> None:
    """Synthesize a monodomain/bidomain case: the root, myocardiumProperties and ionicProperties. ``files`` replace
    or add a file by name."""
    _write(case_root, region=region, **{
        "electroProperties": _root_text(),
        "myocardiumProperties": f"myocardiumModel {model};\nsolutionAlgorithm implicit;\n",
        "ionicProperties": _ionic_text(ionic_model, export_list=export_list),
        **files,
    })


def _write_eikonal_electro_properties(case_root: Path) -> None:
    """An eikonal tissue reads no ionicProperties; the predictor must not require one."""
    _write(
        case_root,
        electroProperties=_root_text(),
        myocardiumProperties="myocardiumModel eikonal;\nconductivity (1 0 0  0 1 0  0 0 1);\n",
    )


class TestPredictorMonodomain(unittest.TestCase):
    def test_emits_time_series_with_catalog_variables(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root, model="monodomain", ionic_model="TNNP", export_list=("V", "Ca_i")
            )
            spec = _make_spec(case_root)

            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            self.assertIn("monodomain_vm_series", ids)
            self.assertIn("monodomain_ca_i_series", ids)
            for a in artifacts:
                self.assertTrue(a.instance_indexed, f"{a.artifact_id} not time-indexed")
                self.assertEqual(a.produced_by, "monodomainSolver")
                self.assertEqual(a.format, "openfoam_time_dirs")

    def test_pattern_uses_time_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root, model="monodomain", ionic_model="AlievPanfilov"
            )
            spec = _make_spec(case_root)
            artifacts = predict_data_artifacts(case_root, spec)
            for a in artifacts:
                self.assertTrue(
                    a.path_pattern.startswith("{instance}/"),
                    f"{a.artifact_id}: {a.path_pattern}",
                )


class TestPredictorBidomain(unittest.TestCase):
    def test_emits_phi_e_and_phi_i_in_variables(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root, model="bidomain", ionic_model="TNNP", export_list=("V", "Ca_i")
            )
            spec = _make_spec(case_root)
            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            self.assertIn("bidomain_vm_series", ids)
            self.assertIn("bidomain_phie_series", ids)
            self.assertIn("bidomain_phii_series", ids)
            self.assertIn("bidomain_ca_i_series", ids)
            for a in artifacts:
                self.assertEqual(a.produced_by, "bidomainSolver")
                self.assertTrue(a.path_pattern.startswith("{instance}/"))


class TestPredictorEikonal(unittest.TestCase):
    def test_emits_activationTime_field(self) -> None:
        """Eikonal cases do not declare ionicModel — the predictor must produce exactly activationTime per-variable artifacts."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_eikonal_electro_properties(case_root)
            spec = _make_spec(case_root)

            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            self.assertEqual(ids, {"eikonal_activationtime_series"})
            for a in artifacts:
                self.assertEqual(a.produced_by, "eikonalSolver")
                self.assertTrue(a.path_pattern.startswith("{instance}/"))


class TestPredictorExportListFiltering(unittest.TestCase):
    """Predictor must report what will actually be on disk, not the catalog superset."""

    def test_export_list_overrides_catalog_states_for_monodomain(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root,
                model="monodomain",
                ionic_model="monodomainFDAManufactured",
                export_list=("u1", "u2", "u3"),
            )
            spec = _make_spec(case_root)
            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            # Per-variable: Vm always + each declared export.
            self.assertIn("monodomain_vm_series", ids)
            self.assertIn("monodomain_u1_series", ids)
            self.assertIn("monodomain_u2_series", ids)
            self.assertIn("monodomain_u3_series", ids)

    def test_export_list_overrides_catalog_states_for_bidomain(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root,
                model="bidomain",
                ionic_model="TNNP",
                export_list=("V", "Ca_i"),
            )
            spec = _make_spec(case_root)
            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            self.assertIn("bidomain_vm_series", ids)
            self.assertIn("bidomain_phie_series", ids)
            self.assertIn("bidomain_phii_series", ids)
            self.assertIn("bidomain_v_series", ids)
            self.assertIn("bidomain_ca_i_series", ids)

    def test_export_list_overrides_catalog_for_single_cell(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_single_cell_electro_properties(
                case_root, ionic_model="AlievPanfilov", export_list=("Vm", "u", "notAState")
            )
            spec = _make_spec(case_root)
            artifacts = predict_data_artifacts(case_root, spec)
            trace = next(a for a in artifacts if a.artifact_id == "single_cell_trace")
            # A token the model cannot export is no output evidence (ionicModelIO::exportedFieldNamesRef).
            self.assertEqual(trace.variables, ("Vm", "u"))

    def test_a_case_that_requests_no_export_predicts_no_ionic_variable(self) -> None:
        """The catalogue recommends exports for AlievPanfilov; the solver writes none unless the case lists them."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_single_cell_electro_properties(case_root, ionic_model="AlievPanfilov")
            trace = next(
                a for a in predict_data_artifacts(case_root, _make_spec(case_root)) if a.artifact_id == "single_cell_trace"
            )
            self.assertEqual(trace.variables, ())

    def test_a_monodomain_case_that_requests_no_export_predicts_only_vm(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(case_root, model="monodomain", ionic_model="TNNP")
            ids = {a.artifact_id for a in predict_data_artifacts(case_root, _make_spec(case_root))}
            self.assertEqual(ids, {"monodomain_vm_series"})

    def test_explicitly_empty_export_list_predicts_zero_ionic_exports(self) -> None:
        """``outputVariables.export ( );`` of ionicProperties is a real, deliberate declaration -- the solver will write no ionic fields at all."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root,
                model="monodomain",
                ionic_model="TNNP",
                export_list=(),
            )
            spec = _make_spec(case_root)
            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            # Vm is always predicted for monodomain; no per-ionic-variable
            # artifact should appear since the declared export list is empty.
            self.assertIn("monodomain_vm_series", ids)
            self.assertFalse(
                {a.artifact_id for a in artifacts if a.artifact_id != "monodomain_vm_series"},
                f"expected zero ionic-export artifacts beyond Vm, got {ids - {'monodomain_vm_series'}}",
            )


class TestPredictorManufacturedFdaRoundTrip(unittest.TestCase):
    """A verification tutorial declares analytic-error artifacts statically while the predictor still derives the field series."""

    def test_both_derived_and_static_present(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root,
                model="monodomain",
                ionic_model="monodomainFDAManufactured",
            )
            error_norm = DataArtifact(
                artifact_id="exact_error_norm",
                path_pattern="postProcessing/exact_error.json",
                format="json_summary",
                description="L2 error vs analytic manufactured solution",
                produced_by="manufacturedFDAMonodomainVerifier",
            )
            spec = _make_spec(case_root, expected_artifacts=(error_norm,))

            artifacts = predict_data_artifacts(case_root, spec)
            derived_ids = {a.artifact_id for a in artifacts}
            # Derived: per-variable artifacts named with the monodomain_ prefix.
            self.assertTrue(
                any(i.startswith("monodomain_") for i in derived_ids),
                f"expected at least one monodomain_* derived artifact, got: {derived_ids}",
            )
            self.assertIn("exact_error_norm", derived_ids)


class TestPredictorGracefulFallback(unittest.TestCase):
    def test_missing_electro_properties_returns_only_static(self) -> None:
        """Before a run mutates the case, its electro files may not yet exist (or live under setup/)."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            static = DataArtifact(
                artifact_id="placeholder",
                path_pattern="postProcessing/placeholder.csv",
                format="csv_probe",
            )
            spec = _make_spec(case_root, expected_artifacts=(static,))

            artifacts = predict_data_artifacts(case_root, spec)
            self.assertEqual(len(artifacts), 1)
            self.assertEqual(artifacts[0].artifact_id, "placeholder")

    def test_unknown_solver_returns_only_static(self) -> None:
        """Unhandled solvers (e.g., a future addition) must not error."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(case_root, model="totallyMadeUp")
            spec = _make_spec(case_root)

            artifacts = predict_data_artifacts(case_root, spec)
            self.assertEqual(artifacts, ())


class TestPredictorECG(unittest.TestCase):
    """With ``ecg`` on, the predictor adds an ECG time-series artifact pointing at the writer's output file (`postProcessing/{pseudoECG,torsoECG}.dat`) for each ``ecgSolver`` ecgProperties names."""

    def _predict(self, case_root: Path, ecg_solver: str) -> tuple[DataArtifact, ...]:
        _write_pde_electro_properties(
            case_root, model="bidomain", electroProperties=_root_text(ecg=True),
            ecgProperties=f"myECG\n{{\n    ecgSolver {ecg_solver};\n}}\n",
        )
        return predict_data_artifacts(case_root, _make_spec(case_root))

    def test_pseudo_ecg_is_predicted_when_ecg_is_on(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            artifacts = self._predict(Path(temp), "pseudoECG")
            self.assertIn("ecg_pseudo_ecg", {a.artifact_id for a in artifacts})
            ecg = next(a for a in artifacts if a.artifact_id == "ecg_pseudo_ecg")
            self.assertEqual(ecg.path_pattern, "postProcessing/pseudoECG.dat")
            self.assertEqual(ecg.format, "csv_probe")

    def test_torso_ecg_is_predicted_when_ecg_is_on(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            self.assertIn("ecg_torso_ecg", {a.artifact_id for a in self._predict(Path(temp), "torsoECG")})

    def test_each_ecg_solver_the_file_names_is_predicted(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp)
            _write_pde_electro_properties(
                case_root, model="bidomain", electroProperties=_root_text(ecg=True),
                ecgProperties="a { ecgSolver pseudoECG; }\nb { ecgSolver torsoECG; }\n",
            )
            ids = {a.artifact_id for a in predict_data_artifacts(case_root, _make_spec(case_root))}
            self.assertLessEqual({"ecg_pseudo_ecg", "ecg_torso_ecg"}, ids)

    def test_no_ecg_when_ecg_is_off(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            _write_pde_electro_properties(case_root, model="bidomain", ionic_model="TNNP")
            ids = {a.artifact_id for a in predict_data_artifacts(case_root, _make_spec(case_root))}
            self.assertNotIn("ecg_pseudo_ecg", ids)
            self.assertNotIn("ecg_torso_ecg", ids)

    def test_an_ecgProperties_the_root_does_not_enable_is_not_read(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            _write_pde_electro_properties(
                case_root, model="bidomain", ecgProperties="myECG\n{\n    ecgSolver pseudoECG;\n}\n",
            )
            ids = {a.artifact_id for a in predict_data_artifacts(case_root, _make_spec(case_root))}
            self.assertNotIn("ecg_pseudo_ecg", ids)


class TestPredictorPurkinje(unittest.TestCase):
    """The conduction network's outputs are predicted when the root turns ``conductionSystem`` on and
    conductionSystemProperties holds a network; the case files that do are the tutorials' own, in
    ``test_a_tutorials_conduction_network_is_predicted``."""

    def test_no_purkinje_when_conduction_system_is_off(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            _write_pde_electro_properties(
                case_root, model="monodomain", ionic_model="TNNP",
            )
            spec = _make_spec(case_root)
            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            self.assertNotIn("purkinje_network_time_series", ids)
            self.assertNotIn("purkinje_network_vtk_series", ids)

    def test_a_conductionSystemProperties_the_root_does_not_enable_is_not_read(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            _write_pde_electro_properties(
                case_root, model="monodomain",
                conductionSystemProperties="net\n{\n    graphFile g;\n    chi 1;\n    cm 1;\n}\n",
            )
            ids = {a.artifact_id for a in predict_data_artifacts(case_root, _make_spec(case_root))}
            self.assertNotIn("purkinje_network_time_series", ids)


class TestPredictorVerification(unittest.TestCase):
    """When myocardiumProperties declares a ``verificationModel.type``, predict the verifier's error-summary .dat output."""

    def test_manufactured_monodomain_verifier_is_predicted(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            _write_pde_electro_properties(
                case_root, model="monodomain", ionic_model="monodomainFDAManufactured",
                myocardiumProperties=(
                    "myocardiumModel monodomain;\n"
                    "verificationModel\n{\n    type manufacturedFDAMonodomainVerifier;\n}\n"
                ),
            )
            spec = _make_spec(case_root)
            artifacts = predict_data_artifacts(case_root, spec)
            ids = {a.artifact_id for a in artifacts}
            self.assertIn("verification_error_summary", ids)
            verify = next(
                a for a in artifacts
                if a.artifact_id == "verification_error_summary"
            )
            self.assertTrue(
                verify.path_pattern.startswith("postProcessing/")
                and verify.path_pattern.endswith(".dat"),
                verify.path_pattern,
            )
            self.assertIn("*", verify.path_pattern)

    def test_no_verification_when_block_absent(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            _write_pde_electro_properties(
                case_root, model="monodomain", ionic_model="TNNP",
            )
            spec = _make_spec(case_root)
            ids = {a.artifact_id for a in predict_data_artifacts(case_root, spec)}
            self.assertNotIn("verification_error_summary", ids)


class TestPredictorComposesUtilityProduces(unittest.TestCase):
    """When a spec's workflow_dag runs a utility of the supplied repository, the predictor adds the outputs its
    manifest names."""

    def test_workflow_dag_utility_step_contributes_produces(self) -> None:
        """A monodomain spec whose workflow_dag runs `setTorsoOrganConductivityField` carries the output its
        manifest names, optional and with no format."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root,
                model="monodomain",
                ionic_model="TNNP",
            )
            spec = _make_spec(case_root)
            context = with_utilities(
                load_plugin_context("cardiacfoam"), Path(temp) / "repository", "setTorsoOrganConductivityField",
                manifests={"setTorsoOrganConductivityField": (
                    'name = "setTorsoOrganConductivityField"\ndescription = "d"\n'
                    'outputs = ["0/bodyAndOrgansConductivity"]\n'
                )},
            )
            spec_with_dag = TutorialSpec(
                name=spec.name,
                case_root=spec.case_root,
                metadata={
                    "setup_root": spec.metadata["setup_root"],
                    "output_dir": spec.metadata["output_dir"],
                    "workflow_dag": {
                        "steps": [
                            {"id": "solve", "command": "cardiacFoam",
                             "depends_on": []},
                            {"id": "setConductivity",
                             "command": "setTorsoOrganConductivityField",
                             "depends_on": ["solve"]},
                        ],
                    },
                },
            )

            artifacts = predict_data_artifacts(case_root, spec_with_dag, driver_context=context)
            self.assertEqual(
                [(a.path_pattern, a.format, a.optional) for a in artifacts
                 if a.produced_by == "setTorsoOrganConductivityField"],
                [("0/bodyAndOrgansConductivity", "file", True)],
            )

    def test_unknown_utility_in_dag_is_silently_skipped(self) -> None:
        """If workflow_dag mentions a command the supplied repository does not build (e.g. `blockMesh`, which is an OpenFOAM built-in, not a cardiacFoam utility), the predictor proceeds without error."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root, model="monodomain", ionic_model="TNNP",
            )
            base = _make_spec(case_root)
            spec_with_dag = TutorialSpec(
                name=base.name,
                case_root=base.case_root,
                metadata={
                    "setup_root": base.metadata["setup_root"],
                    "output_dir": base.metadata["output_dir"],
                    "workflow_dag": {
                        "steps": [
                            {"id": "mesh", "command": "blockMesh",
                             "depends_on": []},
                            {"id": "solve", "command": "cardiacFoam",
                             "depends_on": ["mesh"]},
                        ],
                    },
                },
            )
            # Must not raise — predictor returns whatever the solver
            # handler produced, without any blockMesh contribution.
            artifacts = predict_data_artifacts(case_root, spec_with_dag)
            self.assertGreater(len(artifacts), 0)
            produced_by_blockmesh = [
                a for a in artifacts if a.produced_by == "blockMesh"
            ]
            self.assertEqual(produced_by_blockmesh, [])

    def test_no_workflow_dag_means_no_utility_artifacts(self) -> None:
        """Specs without workflow_dag (minimal) still work; the utility composition is a no-op."""
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(
                case_root, model="monodomain", ionic_model="TNNP",
            )
            spec = _make_spec(case_root)  # _make_spec gives no workflow_dag
            artifacts = predict_data_artifacts(case_root, spec)
            # All artifacts must be from the solver handler, none from
            # a utility.
            for a in artifacts:
                self.assertNotIn(
                    a.produced_by, ("setTorsoOrganConductivityField",
                                    "sweepCurrents", "ionicHeterogeneityProbe"),
                )


class TestPredictorFollowsTheSolverTheWorkflowRuns(unittest.TestCase):
    """A workflow that runs no solver predicts none of a solver's outputs, whatever solver its electro files name."""

    def _spec_running(self, case_root: Path, *commands: str | tuple[str, ...]) -> TutorialSpec:
        base = _make_spec(case_root)
        steps = [
            {"id": f"step{i}", "command": command[0], "args": list(command[1:]), "depends_on": []}
            for i, command in enumerate(c if isinstance(c, tuple) else (c,) for c in commands)
        ]
        return TutorialSpec(
            name=base.name, case_root=base.case_root,
            metadata={**base.metadata, "workflow_dag": {"steps": steps}},
        )

    def test_a_utility_only_workflow_predicts_no_solver_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_single_cell_electro_properties(case_root, ionic_model="BuenoOrovio")
            spec = self._spec_running(case_root, "ionicHeterogeneityProbe")
            self.assertEqual(predict_cardiac_artifacts(case_root, spec), ())

    def test_the_same_case_with_a_solve_step_predicts_the_solvers_trace(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_single_cell_electro_properties(case_root, ionic_model="BuenoOrovio")
            spec = self._spec_running(case_root, "cardiacFoam")
            self.assertIn("single_cell_trace", {a.artifact_id for a in predict_cardiac_artifacts(case_root, spec)})


    def test_a_parallel_solve_launched_by_mpirun_predicts_the_solvers_trace(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            case_root = Path(temp) / "case"
            case_root.mkdir()
            _write_pde_electro_properties(case_root, model="monodomain", ionic_model="TNNP")
            spec = self._spec_running(
                case_root, ("decomposePar", "-force"), ("mpirun", "-np", "6", "cardiacFoam", "-parallel"), "reconstructPar",
            )
            self.assertIn("monodomain_vm_series", {a.artifact_id for a in predict_cardiac_artifacts(case_root, spec)})


class TestPredictorActiveTension(unittest.TestCase):
    """_predict_active_tension fires for single-cell cases with ``activeTension`` on and for electromechanical ones, and is suppressed when activeTensionProperties is not read."""

    def _write_single_cell_with_at(self, tmp: Path, *, at_model: str, exports: str, active_tension: str = "yes") -> None:
        _write(
            tmp,
            electroProperties=f"electroModel singleCell;\nactiveTension {active_tension};\n",
            ionicProperties="ionicModel TNNP;\n",
            activeTensionProperties=(
                f"activeTensionModel {at_model};\noutputVariables\n{{\n    export ( {exports} );\n}}\n"
            ),
        )

    def _write_electromechanical_with_at(self, tmp: Path, *, at_text: str) -> None:
        _write(
            tmp,
            physicsProperties="type electroMechanicalModel;\n",
            electroMechanicalProperties=(
                "electroMechanicalModel sequentialElectroMechanical;\nelectroRegion electro;\nsolidRegion solid;\n"
            ),
            activeTensionProperties=at_text,
        )
        _write_pde_electro_properties(tmp, model="bidomain", ionic_model="TNNP", region="electro")

    def test_ta_artifact_included_in_single_cell_trace_for_nash_panfilov(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_single_cell_with_at(tmp, at_model="NashPanfilov", exports="Ta")
            spec = _make_spec(tmp)
            artifacts = predict_data_artifacts(tmp, spec)
            ids = [a.artifact_id for a in artifacts]
            self.assertNotIn("active_tension_Ta_series", ids)
            trace = next(a for a in artifacts if a.artifact_id == "single_cell_trace")
            self.assertIn("Ta", trace.variables)

    def test_ta_artifact_included_in_single_cell_trace_for_goktepe_kuhl(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_single_cell_with_at(tmp, at_model="GoktepeKuhl", exports="Ta")
            spec = _make_spec(tmp)
            artifacts = predict_data_artifacts(tmp, spec)
            ids = [a.artifact_id for a in artifacts]
            self.assertNotIn("active_tension_Ta_series", ids)
            trace = next(a for a in artifacts if a.artifact_id == "single_cell_trace")
            self.assertIn("Ta", trace.variables)

    def test_no_at_artifacts_when_active_tension_is_not_read(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_pde_electro_properties(tmp, model="monodomain", ionic_model="TNNP")
            artifacts = predict_data_artifacts(tmp, _make_spec(tmp))
            self.assertFalse(any("active_tension" in a.artifact_id for a in artifacts))

    def test_an_activeTensionProperties_a_single_cell_does_not_enable_is_not_read(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_single_cell_with_at(tmp, at_model="NashPanfilov", exports="Ta", active_tension="no")
            trace = next(
                a for a in predict_data_artifacts(tmp, _make_spec(tmp)) if a.artifact_id == "single_cell_trace"
            )
            self.assertNotIn("Ta", trace.variables)

    def test_at_artifact_uses_declared_export_list(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_single_cell_with_at(tmp, at_model="NashPanfilov", exports="Ta")
            spec = _make_spec(tmp)
            artifacts = predict_data_artifacts(tmp, spec)
            at_artifacts = [a for a in artifacts if "active_tension" in a.artifact_id]
            self.assertEqual(len(at_artifacts), 0)
            trace = next(a for a in artifacts if a.artifact_id == "single_cell_trace")
            self.assertIn("Ta", trace.variables)

    def test_an_active_tension_model_with_no_export_list_predicts_no_active_tension_series(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_electromechanical_with_at(tmp, at_text="activeTensionModel NashPanfilov;\n")
            ids = [a.artifact_id for a in predict_data_artifacts(tmp, _make_spec(tmp))]
            self.assertFalse(any("active_tension" in i for i in ids))

    def test_at_artifact_format_is_openfoam_time_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_electromechanical_with_at(
                tmp, at_text="activeTensionModel NashPanfilov;\noutputVariables { export ( Ta ); }\n",
            )
            spec = _make_spec(tmp)
            artifacts = predict_data_artifacts(tmp, spec)
            ta = next(a for a in artifacts if a.artifact_id == "active_tension_Ta_series")
            self.assertEqual(ta.format, "openfoam_time_dirs")
            self.assertTrue(ta.instance_indexed)


def _verification_case(case_root: Path, *, myocardium_model: str, verifier_type: str) -> ElectroCase:
    files = {
        "electroProperties": _root_text(),
        "myocardiumProperties": (
            f"myocardiumModel {myocardium_model};\nverificationModel\n{{\n    type {verifier_type};\n}}\n"
        ),
    }
    if myocardium_model != "eikonal":
        files["ionicProperties"] = "ionicModel TNNP;\n"
    _write(case_root, **files)
    case = read_electro_case(case_root)
    assert case is not None
    return case


# Every non-Eikonal manufactured verifier's OFstream writes "<...>_<N>_cells.dat",
# with no token between "cells" and the extension; the bath verifier writes no
# "bathBidomain_" prefix.
_CASES = (
    ("monodomain", "manufacturedFDAMonodomainVerifier", "3D_19_cells.dat"),
    (
        "monodomain",
        "manufacturedAnisotropicMonodomainVerifier",
        "rotatedAnisotropy_3D_19_cells.dat",
    ),
    ("bidomain", "manufacturedFDABidomainVerifier", "3D_19_cells.dat"),
    (
        "bidomain",
        "manufacturedFDABathBidomainVerifier",
        "3D_19_cells.dat",
    ),
)


def test_verification_artifact_pattern_matches_every_real_verifier_filename(tmp_path):
    for index, (myocardium_model, verifier_type, real_filename) in enumerate(_CASES):
        case = _verification_case(
            tmp_path / f"case{index}", myocardium_model=myocardium_model, verifier_type=verifier_type
        )

        artifacts = _predict_verification(case)
        assert len(artifacts) == 1
        pattern = artifacts[0].path_pattern

        assert fnmatch.fnmatch(f"postProcessing/{real_filename}", pattern), (
            f"{verifier_type}: pattern {pattern!r} does not match real "
            f"filename {real_filename!r}"
        )
        assert not fnmatch.fnmatch(
            f"postProcessing/{real_filename}", "postProcessing/*_*_cells_*.dat"
        )


def test_the_eikonal_verifier_summary_is_its_own_file_not_the_ecgs(tmp_path):
    """manufacturedEikonalVerifier writes manufacturedEikonalActivationTime.dat; the ECG summary exists only in 3D."""
    case = _verification_case(
        tmp_path / "eikonal", myocardium_model="eikonal", verifier_type="manufacturedEikonalVerifier",
    )

    artifacts = _predict_verification(case)
    assert artifacts[0].path_pattern == "postProcessing/manufacturedEikonalActivationTime.dat"


_FIXTURES = Path(__file__).parent / "fixtures"

# Each turns ``conductionSystem`` on in its root and declares a network in conductionSystemProperties.
_PURKINJE_TUTORIAL_CONSTANTS = (
    pytest.param(_FIXTURES / "tutorials" / "manufacturedSolutions" / "monodomain" / "coupled1D3DCube" / "constant", id="coupled1D3DCube"),
    pytest.param(
        _FIXTURES / "tutorials" / "electrophysiologyProtocols" / "purkinjeRestitution2D" / "antegrade" / "constant",
        id="purkinjeRestitution2D",
    ),
)


@pytest.mark.parametrize("tutorial_constant", _PURKINJE_TUTORIAL_CONSTANTS)
def test_a_tutorials_conduction_network_is_predicted(tmp_path, tutorial_constant):
    shutil.copytree(tutorial_constant, tmp_path / "constant")

    artifacts = {a.artifact_id: a for a in predict_data_artifacts(tmp_path, _make_spec(tmp_path))}

    assert artifacts["purkinje_network_time_series"].path_pattern == "postProcessing/purkinjeNetwork.dat"
    assert artifacts["purkinje_network_vtk_series"].path_pattern == "postProcessing/purkinjeNetworkVTK/purkinjeNetwork_*.vtk"


if __name__ == "__main__":
    unittest.main()
