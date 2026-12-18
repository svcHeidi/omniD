"""``ionicHeterogeneity``, the transmural-heterogeneity probe record.
One meshless utility, no ``cardiacFoam`` solve.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import CaseSignature, TutorialRecord, WorkflowStep

from .case_outputs import ELECTRO_PROPERTIES, IONIC_PROPERTIES, electro_slot
from .variant_axis import variant, variant_axis

_PROBE_DICT = "constant/ionicHeterogeneityProbe"
_OUTPUT_DIR = "postProcessing/ionicHeterogeneityProbe"

SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "singleCell",
        electro_slot(IONIC_PROPERTIES, "ionicHeterogeneity.mode"): "namedRegions",
    },
    regression=True,
)

RECORD = TutorialRecord(
    name="ionicHeterogeneity",
    native_case_relpath="electrophysiologyProtocols/ionicHeterogeneity",
    signature=SIGNATURE,
    axes=(
        variant_axis(
            "variant", variants=("default", "overrides"),
            description=(
                "The probe's cell models (Allrun [overrides]), ionicProperties.<variant>: default, the "
                "endocardial/M/epicardial probe; overrides, the same probe with ionicConstantOverrides added."
            ),
        ),
    ),
    variant_links=lambda stated: variant(IONIC_PROPERTIES, stated.get("variant", "default")),
    workflow_steps=(
        WorkflowStep(
            step_id="probe",
            command=("ionicHeterogeneityProbe",),
            consumes=("system/controlDict", ELECTRO_PROPERTIES, IONIC_PROPERTIES, _PROBE_DICT),
            produces=tuple(
                f"{_OUTPUT_DIR}/{name}.csv"
                for name in ("Vm_traces", "AP_metrics", "smoothness_report", "APD_envelope_report")
            ),
        ),
    ),
    serial_only=True,
)
