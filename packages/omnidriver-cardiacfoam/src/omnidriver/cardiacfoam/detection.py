"""What a case's electro files select, read as the C++ reads them (``electro_files.ElectroCase``)."""

from __future__ import annotations

from typing import Any

from .electro_files import ACTIVE_TENSION, MYOCARDIUM, ElectroCase


def _names(value: Any) -> tuple[str, ...]:
    return (value,) if isinstance(value, str) else tuple(str(item) for item in value)


def model_of(case: ElectroCase) -> str | None:
    """``singleCell``, or the myocardium model of an electrophysiology case; ``None`` when the files name neither."""
    if case.selectors.get("electroModel") == "singleCell":
        return "singleCell"
    model = case.selectors.get("myocardiumModel")
    return None if model is None else str(model)


def ionic_model_names(case: ElectroCase) -> tuple[str, ...]:
    """The cell model's ``ionicModel``, or each ``ionicModels`` block's in order; empty when no cell model is read."""
    cell_model = case.cell_model()
    if "ionicModel" in cell_model:
        return (str(cell_model["ionicModel"]),)
    blocks = [key.split(".")[1] for key in cell_model if key.startswith("ionicModels.") and key.endswith(".ionicModel")]
    return tuple(str(cell_model[f"ionicModels.{block}.ionicModel"]) for block in dict.fromkeys(blocks))


def ionic_export_list(case: ElectroCase) -> tuple[str, ...] | None:
    """The names the cell model's ``outputVariables.export`` lists, or ``None`` when it lists none."""
    export = case.cell_model().get("outputVariables.export")
    return None if export is None else _names(export)


def active_tension_model_name(case: ElectroCase) -> str | None:
    """activeTensionProperties' ``activeTensionModel`` when the C++ reads the file."""
    model = case.leaves.get(ACTIVE_TENSION, {}).get("activeTensionModel")
    return None if model is None else str(model)


def active_tension_export_list(case: ElectroCase) -> tuple[str, ...] | None:
    export = case.leaves.get(ACTIVE_TENSION, {}).get("outputVariables.export")
    return None if export is None else _names(export)


def verification_model_type(case: ElectroCase) -> str | None:
    """myocardiumProperties' ``verificationModel.type``."""
    verifier = case.leaves.get(MYOCARDIUM, {}).get("verificationModel.type")
    return None if verifier is None else str(verifier)
