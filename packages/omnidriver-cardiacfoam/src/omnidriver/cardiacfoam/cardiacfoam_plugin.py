"""The cardiacFoam implementation of the SolverPlugin interface."""

from __future__ import annotations

from typing import TYPE_CHECKING
from functools import lru_cache
from pathlib import Path

from omnidriver.cardiacfoam.dict_entries_catalog import ELECTRO_ENTRY_GROUPS
from omnidriver.cardiacfoam.common_dict_entries import (
    ELECTRO_MECHANICAL_PROPERTY_ENTRIES,
    PHYSICS_PROPERTY_ENTRIES,
    PRE_PACING_PROPERTY_ENTRIES,
    PURKINJE_GRAPH_DOCUMENT,
    PURKINJE_GRAPH_ENTRIES,
)
from omnidriver.core.contracts.dictionary_catalog import DictionaryCatalog

if TYPE_CHECKING:
    from omnidriver.core.runtime.models import TutorialSpec, DataArtifact


class CardiacFoamPlugin:
    """
    Plugin implementation for cardiacFoam.
    Provides domain-specific dictionaries, tutorials, and capabilities
    to the generic omnidriver engine.
    """
    
    @property
    def plugin_name(self) -> str:
        return "cardiacFoam"

    @property
    def plugin_id(self) -> str:
        return "org.cardiacfoam"

    @property
    def plugin_version(self) -> str:
        return "0.1.0"

    @property
    def plugin_api_version(self) -> str:
        return "3"

    @staticmethod
    @lru_cache(maxsize=1)
    def get_profile():
        from omnidriver.core.plugin_profile import load_plugin_profile

        return load_plugin_profile(Path(__file__).parent / "plugin.yaml")

    @staticmethod
    @lru_cache(maxsize=1)
    def get_dictionary_catalog() -> DictionaryCatalog:
        return DictionaryCatalog({
            **ELECTRO_ENTRY_GROUPS,
            "physicsProperties": PHYSICS_PROPERTY_ENTRIES,
            "prePacingProperties": PRE_PACING_PROPERTY_ENTRIES,
            PURKINJE_GRAPH_DOCUMENT: PURKINJE_GRAPH_ENTRIES,
            "electroMechanicalProperties": ELECTRO_MECHANICAL_PROPERTY_ENTRIES,
        })

    def resolve_case_models(self, case_root: Path) -> dict:
        """Best-effort ``{"solver", "ionic_model", "active_tension"}`` from a
        case's electro files. Never raises."""
        from omnidriver.cardiacfoam.case_introspection import (
            resolve_case_models,
        )

        return resolve_case_models(case_root)

    def get_samplable_fields(self, resolved: dict) -> dict:
        """Field names the resolved cardiac model exposes, by region."""
        from omnidriver.cardiacfoam.case_introspection import (
            samplable_fields,
        )

        return samplable_fields(resolved)

    def get_solve_step_commands(self) -> frozenset:
        """The solver commands: every command that runs the solver is one."""
        from omnidriver.cardiacfoam.command_authorization import solver_commands

        return solver_commands()

    def get_parallel_steps(self, steps, *, request, read_value, allocation, launcher):
        """The OpenFOAM layer's parallel form; a record's ``Allrun`` step, which the layer keeps once the count is
        checked, is given the ``parallel`` word the cardiacFOAM Allruns decompose and reconstruct on."""
        from omnidriver.cardiacfoam.records.allrun import STEP_ID
        from omnidriver.openfoam.parallel_execution import parallel_steps_for_record

        kept = parallel_steps_for_record(
            steps, request=request, read_value=read_value, allocation=allocation, launcher=launcher,
        )
        return [{**step, "args": [*step["args"], "parallel"]} if step["id"] == STEP_ID else step for step in kept]

    def get_extra_provenance_paths(self, case_root, *, env) -> tuple:
        """The solver binary on ``env``'s PATH; what the case loads is the OpenFOAM layer's."""
        del case_root
        from omnidriver.cardiacfoam.runtime_evidence import solver_dependencies

        return solver_dependencies(env)

    def get_regression_environment(self, *, native_case: Path) -> dict[str, str]:
        """``CARDIAC_REGRESSION_LIB``, the override a tutorial's ``regressionTest.sh`` reads, set to the
        ``regression/lib.sh`` its own lookup finds walking up from the native case."""
        for directory in (native_case, *native_case.parents):
            library = directory / "regression" / "lib.sh"
            if library.is_file():
                return {"CARDIAC_REGRESSION_LIB": str(library)}
        return {}

    def get_artifact_value_reader(self, artifact_format: str):
        """Reader for a cardiac artifact format, or None if unsupported."""
        from omnidriver.cardiacfoam.runtime_evidence import (
            artifact_value_reader,
        )

        return artifact_value_reader(artifact_format)

    def get_case_runtime_conventions(self):
        """OpenFOAM's generated paths, and the ``local/`` folder a tutorial's ``Allrun`` writes."""
        from omnidriver.cardiacfoam.case_provenance import case_runtime_conventions

        return case_runtime_conventions()

    def get_generated_output_globs(self, case_root, resolved_case) -> tuple:
        """Fixed mesh-diagnostic outputs nothing in src/ or applications/ reads."""
        from omnidriver.cardiacfoam.case_provenance import (
            generated_output_globs,
        )

        return generated_output_globs(case_root, resolved_case)

    @staticmethod
    def get_owned_documents() -> frozenset[str]:
        from omnidriver.cardiacfoam.electro_files import ELECTRO_FILES

        return frozenset({*ELECTRO_FILES, "physicsProperties", "prePacingProperties"})

    def get_named_catalogs(self) -> dict:
        """This plugin's own catalogs -- ionic models and active-tension
        models -- namespaced under introspection's generic
        ``plugin_catalogs`` key instead of core-hardcoded field names."""
        from omnidriver.cardiacfoam.named_catalogs import (
            named_catalogs,
        )

        return named_catalogs()

    def get_record_key_validator(self, *, driver_context):
        """See ``record_key_validation.py`` for the three rules it implements."""
        from omnidriver.cardiacfoam.record_key_validation import record_key_validator

        return record_key_validator

    def get_record_key_catalog(self, case_root, *, driver_context) -> tuple:
        """Every key a study may name for the case at ``case_root``: the
        same rules ``get_record_key_validator`` refuses by
        (``record_key_validation.record_key_catalog``; conformance C10)."""
        from omnidriver.cardiacfoam.record_key_validation import record_key_catalog

        return record_key_catalog(case_root)

    def partition_record_keys(self, partition, case_root):
        """``partition`` with the electro files' keys sorted by the case
        (``record_key_validation.partition_record_keys``)."""
        from omnidriver.cardiacfoam.record_key_validation import partition_record_keys

        return partition_record_keys(partition, case_root)

    def get_agent_guidance(self) -> tuple:
        """What no data surface tells an agent before it writes a study (``guidance.md``)."""
        from importlib import resources

        text = resources.files(__package__).joinpath("guidance.md").read_text()
        return ({"title": "cardiacFOAM: what omniD does that a reader would not guess", "text": text},)

    def get_tutorial_records(self) -> dict:
        from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS

        return TUTORIAL_RECORDS

    def validate_run_semantics(self, case_root, *, driver_context):
        """The catalogue's relations and cardiacFOAM's cross-field rules,
        over the electro files the resolved case's C++ reads."""
        from omnidriver.cardiacfoam.validation import case_diagnostics

        return case_diagnostics(case_root, mapping=self.get_profile().cxx_mapping)

    def get_plan_diagnostics(self, case_root, *, workflow_dag, env, scratch_root, driver_context):
        """A gmsh step's ``-setnumber`` names against the template they set, and, when the plan supplies the C++
        source, each quoted line of the catalogue's numerics claims against it."""
        del scratch_root, driver_context
        from omnidriver.cardiacfoam.gmsh_templates import undeclared_setnumber_diagnostics
        from omnidriver.cardiacfoam.numerics import excerpt_diagnostics

        source_root = self.get_profile().cxx_mapping.source_root(env)
        excerpts = excerpt_diagnostics(source_root) if source_root is not None and source_root.is_dir() else ()
        return undeclared_setnumber_diagnostics(case_root, workflow_dag) + excerpts

    def predict_data_artifacts(self, case_root: Path, spec: TutorialSpec) -> tuple[DataArtifact, ...]:
        from omnidriver.cardiacfoam.artifacts_predictor import predict_cardiac_artifacts
        return predict_cardiac_artifacts(case_root, spec)

    def get_solver_commands(self) -> frozenset[str]:
        """This plugin's artifact-producing solver commands."""
        from omnidriver.cardiacfoam.command_authorization import (
            solver_commands,
        )

        return solver_commands()

