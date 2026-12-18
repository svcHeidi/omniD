"""The cubed sphere's cell count and the meshing routes of a ``sphericalShell`` record that states its own steps.

``scripts/check-case-writes.py`` scans this package: nothing here writes a case.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from omnidriver.core.tutorial_records import AxisContract, AxisResult, TutorialRecordError, WorkflowStep

from .manufactured_solution_axes import CONTROL_DICT_DOCUMENT, number_cells_axis
from .routes import block_mesh_step, gmsh_route

_BLOCK_MESH_DICT = "system/blockMeshDict"

#: What every shell ``Allrun`` meshes at when given no ``-N`` or ``-seed``.
_ALLRUN_N = 12
_ALLRUN_SEED = 1
_TEMPLATE = "shell.geo.template"
_MESH = "shell.msh"

def mesh_steps(*physical_volumes: str) -> tuple[WorkflowStep, ...]:
    """The two meshing routes of the shell cases: ``blockMesh`` (hex), and ``gmsh``, ``gmshToFoam`` and ``checkMesh``
    (tet) on ``shell.geo.template``, whose ``Physical Volume`` names are ``physical_volumes``."""
    return (
        block_mesh_step((_BLOCK_MESH_DICT, CONTROL_DICT_DOCUMENT)),
        *gmsh_route(_TEMPLATE, _MESH, *physical_volumes, allrun_n=_ALLRUN_N, allrun_seed=_ALLRUN_SEED),
    )


def variants(*after_fields: str) -> dict[str, tuple[str, ...]]:
    """The ``hex`` and ``tet`` workflow variants of a shell record: its mesh, ``setManufacturedFields``, then the steps
    ``after_fields``."""
    return {
        "hex": ("mesh", "checkMesh", "setManufacturedFields", *after_fields),
        "tet": ("gmsh", "gmshToFoam", "checkMesh", "setManufacturedFields", *after_fields),
    }


def shell_number_cells_axis(name: str) -> AxisContract:
    """``numberCells`` of the shell's cubed sphere: N in ``system/blockMeshDict``, a multiple of 4, since its
    ``#eval`` splits each layer into k = N/4 parts, as the Allrun refuses any other N on the hex route."""
    cells = number_cells_axis(name, documents=(_BLOCK_MESH_DICT,))

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value % 4:
            raise TutorialRecordError(
                f"numberCells axis {name!r}: the shell's hex mesh takes a multiple of 4, not {value}", code="axis_rule",
            )
        return cells.resolve(value, staged_case_root)

    return AxisContract(
        name=name, value_kind="integer", unit=None, exclusive_minimum=0, resolve=resolve,
        description=f"{cells.description} A multiple of 4: the cubed sphere has k = N/4 cells per layer part.",
    )

