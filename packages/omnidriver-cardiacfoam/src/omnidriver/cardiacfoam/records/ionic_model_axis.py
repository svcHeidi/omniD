"""The ionic-model axis: ``ionic_model_axis(name, *, stimulus_document)`` maps an ionic-model name to its
``ionicProperties`` ``ionicModel`` and ``singleCellStimulus.stim_amplitude`` patches, both from the ionic model catalog.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.cardiacfoam.ionic_model_catalog import IONIC_MODEL_CATALOG
from omnidriver.core.tutorial_records import AxisContract, AxisPatch, AxisResult, TutorialRecordError

from .case_outputs import IONIC_PROPERTIES


def ionic_model_axis(name: str, *, stimulus_document: str, ionic_document: str = IONIC_PROPERTIES) -> AxisContract:
    """Build a named axis mapping an ionic model's name to its
    ``ionicModel``/``singleCellStimulus.stim_amplitude`` patches.

    ``ionicModel`` goes to ``ionic_document``; the stimulus to
    ``stimulus_document``, the file that holds the case's
    ``singleCellStimulus`` (a single cell's root).

    The amplitude is looked up, never study-supplied: it is a property of the
    model, so a second study value would restate the same fact.

    Refuses by name a model the ionic model catalog does not recognise, or
    one with no single-cell stimulus amplitude declared (every
    manufactured-tissue-only model).
    """

    menu = {"menu": sorted(model for model, entry in IONIC_MODEL_CATALOG.items() if entry.single_cell_stimulus_amplitude is not None)}

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        model_name = value
        entry = IONIC_MODEL_CATALOG.get(model_name)
        if entry is None:
            raise TutorialRecordError(
                f"{model_name!r} is not a model the ionic model catalog knows (models this axis takes: {menu['menu']})",
                code="axis_rule", rule=menu,
            )
        amplitude = entry.single_cell_stimulus_amplitude
        if amplitude is None:
            raise TutorialRecordError(
                f"{model_name!r} declares no single_cell_stimulus_amplitude in the ionic model catalog "
                "(typically a manufactured-only verification model, which has no single-cell case), so this "
                f"axis cannot derive its stimulus (models this axis takes: {menu['menu']})",
                code="axis_rule", rule=menu,
            )
        ionic_model_patch = AxisPatch(
            document=ionic_document,
            key_path=("ionicModel",),
            value=model_name,
            value_kind="word",
        )
        stim_amplitude_patch = AxisPatch(
            document=stimulus_document,
            key_path=("singleCellStimulus", "stim_amplitude"),
            value=amplitude,
            value_kind="scalar",
        )
        return AxisResult(patches=(ionic_model_patch, stim_amplitude_patch))

    return AxisContract(
        name=name, value_kind="word", unit=None, resolve=resolve,
        description=(
            "The ionic model (ionicProperties' ionicModel); singleCellStimulus.stim_amplitude "
            "is set to the model's own amplitude from the ionic model catalog."
        ),
    )
