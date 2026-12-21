"""The files cardiacFOAM's electro model reads, and when: ``electroDictionaries`` opens the root
``electroProperties`` and the topic files its switches and ``myocardiumProperties``' model declare."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = "electroProperties"
MYOCARDIUM = "myocardiumProperties"
IONIC = "ionicProperties"
CONDUCTION_SYSTEM = "conductionSystemProperties"
TORSO = "torsoProperties"
ECG = "ecgProperties"
ACTIVE_TENSION = "activeTensionProperties"

ELECTRO_FILES: tuple[str, ...] = (ROOT, MYOCARDIUM, IONIC, CONDUCTION_SYSTEM, TORSO, ECG, ACTIVE_TENSION)

#: The keys that decide which files are read: the root's, then myocardiumProperties' model. Every file's rule context
#: holds them, so a catalogue condition in any file names them plainly.
SELECTORS: tuple[str, ...] = ("electroModel", "torsoCoupling", "conductionSystem", "ecg", "activeTension", "myocardiumModel")

#: The prefix each block-per-entry file's leaves carry in :func:`composed_context`; the cell model's leaves carry none.
COMPOSED_PREFIX: dict[str, str] = {
    CONDUCTION_SYSTEM: f"{CONDUCTION_SYSTEM}.", TORSO: f"{TORSO}.", ECG: f"{ECG}.",
}


def files_read(selectors: Mapping[str, Any], *, electromechanical: bool = False) -> tuple[str, ...]:
    """The files the C++ reads for ``selectors``, in :data:`ELECTRO_FILES` order. ionicProperties is read unless the
    myocardium model is eikonal; activeTensionProperties by ``electroDictionaries`` for a single cell with
    ``activeTension`` on, and by an ``electromechanical`` model always."""
    from omnidriver.openfoam.literals import switch_value

    tissue = selectors.get("electroModel") == "electrophysiology"
    read = {ROOT}
    if tissue:
        read.add(MYOCARDIUM)
        if switch_value(selectors.get("conductionSystem")):
            read.add(CONDUCTION_SYSTEM)
        if switch_value(selectors.get("ecg")):
            read.add(ECG)
        if selectors.get("torsoCoupling") not in (None, "none"):
            read.add(TORSO)
    elif switch_value(selectors.get("activeTension")):
        read.add(ACTIVE_TENSION)
    if electromechanical:
        read.add(ACTIVE_TENSION)
    if selectors.get("myocardiumModel") != "eikonal":
        read.add(IONIC)
    return tuple(name for name in ELECTRO_FILES if name in read)


def cell_model_owner(selectors: Mapping[str, Any]) -> str:
    """The file whose entries the cell model reads beside ionicProperties'."""
    return MYOCARDIUM if selectors.get("electroModel") == "electrophysiology" else ROOT


@dataclass(frozen=True)
class ElectroCase:
    """One case's electro files: where each sits, the leaves of each the C++ reads, and the selectors."""

    case_root: Path
    directory: Path
    selectors: Mapping[str, Any]
    leaves: Mapping[str, Mapping[str, Any]]

    @property
    def read(self) -> tuple[str, ...]:
        return tuple(self.leaves)

    def path(self, name: str) -> Path:
        """Where ``name`` sits: activeTensionProperties in ``constant/``, every other file in the electro region's."""
        return self.case_root / "constant" / name if name == ACTIVE_TENSION else self.directory / name

    def relpath(self, name: str) -> str:
        return self.path(name).relative_to(self.case_root).as_posix()

    def cell_model(self) -> dict[str, Any]:
        """What the cell model reads: the owner file's leaves with ionicProperties' over them; empty when no
        ionicProperties is read."""
        if IONIC not in self.leaves:
            return {}
        return {**self.leaves.get(cell_model_owner(self.selectors), {}), **self.leaves[IONIC]}

    def context(self, name: str) -> dict[str, Any]:
        """The rule context of file ``name``: its leaves (ionicProperties': the cell model's), the selectors where the
        file does not hold them, and the cell model's ``ionicModel``, with the virtual keys they imply."""
        from .validation import infer_virtual_presence

        own = self.cell_model() if name == IONIC else dict(self.leaves.get(name, {}))
        context = {**self.selectors, **own}
        ionic = self.cell_model().get("ionicModel")
        if ionic is not None:
            context.setdefault("ionicModel", ionic)
        infer_virtual_presence(context, empty_blocks=self.empty_blocks(name))
        return context

    def empty_blocks(self, name: str) -> frozenset[str]:
        # The C++ takes the stimulus boxes from externalStimulus whenever it is found, empty or not.
        if name != MYOCARDIUM:
            return frozenset()
        from foamlib import FoamFile

        return frozenset(
            block for block in ("externalStimulus",) if hasattr(FoamFile(self.path(MYOCARDIUM)).get(block), "keys")
        )


def read_electro_case(case_root: Path) -> ElectroCase | None:
    """The electro files of the case at ``case_root``, or ``None`` when a single-region case holds no root. Raises
    ``OSError``, ``ValueError`` or ``KeyError`` when a file the root declares cannot be read."""
    from omnidriver.openfoam.case_rules import read_leaves

    from .physics_layout import physics_type, region_of

    case_root = Path(case_root)
    region = region_of(case_root, "electro")
    root_path = case_root / "constant" / (region or "") / ROOT
    if region is None and not root_path.is_file():
        return None
    root = read_leaves(root_path)
    selectors = {key: root[key] for key in SELECTORS if key in root}
    leaves: dict[str, Mapping[str, Any]] = {ROOT: root}
    if selectors.get("electroModel") == "electrophysiology":
        myocardium = read_leaves(root_path.parent / MYOCARDIUM)
        leaves[MYOCARDIUM] = myocardium
        if "myocardiumModel" in myocardium:
            selectors["myocardiumModel"] = myocardium["myocardiumModel"]
    case = ElectroCase(case_root=case_root, directory=root_path.parent, selectors=selectors, leaves=leaves)
    electromechanical = (
        (case_root / "constant" / "physicsProperties").is_file() and physics_type(case_root) == "electroMechanicalModel"
    )
    for name in files_read(selectors, electromechanical=electromechanical):
        if name not in leaves:
            leaves[name] = read_leaves(case.path(name))
    return ElectroCase(
        case_root=case_root, directory=root_path.parent, selectors=selectors,
        leaves={name: leaves[name] for name in ELECTRO_FILES if name in leaves},
    )


def composed_context(case: ElectroCase) -> dict[str, Any]:
    """The cross-field rules' view of a case: the selectors, the cell model's leaves (myocardiumProperties' for an
    eikonal model) and each of the other files read, under its :data:`COMPOSED_PREFIX`."""
    context: dict[str, Any] = dict(case.selectors)
    context.update(case.cell_model() or case.leaves.get(MYOCARDIUM, {}))
    for name, prefix in COMPOSED_PREFIX.items():
        for key, value in case.leaves.get(name, {}).items():
            context[prefix + key] = value
    return context
