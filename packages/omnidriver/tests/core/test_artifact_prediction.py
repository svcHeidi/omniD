from __future__ import annotations

import dataclasses
from pathlib import Path

from omnidriver.core.plugin_interface import driver_context
from omnidriver.core.runtime.artifacts import predict_data_artifacts
from omnidriver.core.runtime.models import DataArtifact, TutorialSpec
from omnidriver.core.repository import Repository
from omnidriver.core.utility_catalog import Utility
from plugins.toy import ToyStack


class _PluginWithUtility(ToyStack):
    def get_utilities(self, *, repository) -> dict:
        return {"makeField": Utility(name="makeField", outputs=("0/field", "{instance}/fieldState", "0/declared"))}


def _spec(case_root: Path, **metadata: object) -> TutorialSpec:
    return TutorialSpec(
        name="fixture",
        case_root=case_root,
        metadata={"output_dir": str(case_root / "output"), **metadata},
    )


def _predict(case_root: Path, spec: TutorialSpec, *, repository: bool = True) -> dict[str, DataArtifact]:
    context = driver_context(_PluginWithUtility(), source="test:artifacts")
    if repository:
        context = dataclasses.replace(context, repository=Repository(
            root=case_root, plugin="toy", tutorials=case_root, source=case_root, scripts=case_root,
        ))
    return {a.artifact_id: a for a in predict_data_artifacts(case_root, spec, driver_context=context)}


def test_every_run_predicts_the_drivers_own_records(tmp_path: Path) -> None:
    artifacts = _predict(tmp_path, _spec(tmp_path))
    assert artifacts["core.workflow_state"].path_pattern == "output/workflow_state.json"
    assert artifacts["core.workflow_logs"].optional


def test_an_output_dir_outside_the_case_predicts_no_driver_records(tmp_path: Path) -> None:
    spec = TutorialSpec(
        name="fixture", case_root=tmp_path / "case",
        metadata={"output_dir": str(tmp_path / "elsewhere")},
    )
    assert _predict(tmp_path / "case", spec) == {}


def test_a_static_artifact_wins_on_an_id_collision(tmp_path: Path) -> None:
    override = DataArtifact(
        artifact_id="core.workflow_state", path_pattern="custom/path",
        format="csv_probe", description="hand-authored",
    )
    extra = DataArtifact(artifact_id="exact_error", path_pattern="exact.json", format="json_summary")
    artifacts = _predict(tmp_path, _spec(tmp_path, expected_artifacts=(override, extra)))
    assert artifacts["core.workflow_state"].path_pattern == "custom/path"
    assert "exact_error" in artifacts


_DAG = {"steps": [
    {"id": "mesh", "command": "blockMesh", "depends_on": []},
    {"id": "field", "command": "makeField", "depends_on": ["mesh"]},
]}


def test_a_step_running_a_repository_utility_predicts_the_outputs_no_step_declares(tmp_path: Path) -> None:
    declared = DataArtifact(artifact_id="record.field.0", path_pattern="0/declared", format="file", produced_by="field")
    artifacts = _predict(tmp_path, _spec(tmp_path, workflow_dag=_DAG, expected_artifacts=(declared,)))
    from_utility = {a.path_pattern: a for a in artifacts.values() if a.produced_by == "makeField"}
    assert set(from_utility) == {"0/field", "{instance}/fieldState"}
    assert all(a.optional and a.format == "file" for a in from_utility.values())
    assert from_utility["{instance}/fieldState"].instance_indexed
    assert not [a for a in artifacts.values() if a.produced_by == "blockMesh"]


def test_without_a_repository_no_utility_output_is_predicted(tmp_path: Path) -> None:
    artifacts = _predict(tmp_path, _spec(tmp_path, workflow_dag=_DAG), repository=False)
    assert not [a for a in artifacts.values() if a.produced_by == "makeField"]
