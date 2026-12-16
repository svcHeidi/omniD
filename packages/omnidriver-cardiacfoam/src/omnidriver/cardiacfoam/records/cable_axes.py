"""What the cable records share: the ``dx`` axis, and, for ``cable1DRestitution`` and ``cable1DCVConvergence``, the
monodomain cable case they run and its signature.
"""

from __future__ import annotations

from typing import Any

from omnidriver.core.tutorial_records import CaseSignature
from omnidriver.openfoam.axes import block_mesh_resolution_axis
from omnidriver.openfoam.case_planning import cell_counts_from_dx

from .case_outputs import ELECTRO_PROPERTIES, IONIC_PROPERTIES, MYOCARDIUM_PROPERTIES, electro_slot

BLOCK_MESH_DICT_DOCUMENT = "system/blockMeshDict"

MONODOMAIN_CABLE_CASE = "electrophysiologyProtocols/cableProtocol/monodomain1DCableCV"

#: The cable's own ionic model and tissue, which the case's studies restate rather than switch through an axis.
MONODOMAIN_CABLE_SIGNATURE = CaseSignature(selections={
    electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
    electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "monodomain",
    electro_slot(IONIC_PROPERTIES, "ionicModel"): "Stewart",
    electro_slot(IONIC_PROPERTIES, "tissue"): "myocyte",
})


def _dx_to_hex_cell_counts(
    dx_m: Any, current: tuple[int, int, int],
    extents: tuple[float, float, float] | None,
) -> tuple[int, int, int]:
    """A direction whose cell count is 1 stays 1; the others come from ``dx`` (metres) over that direction's extent."""
    if extents is None:
        raise ValueError(
            f"{BLOCK_MESH_DICT_DOCUMENT!r} has no parseable vertices/scale "
            "to read a physical extent from"
        )
    dx = float(dx_m)
    return tuple(
        cell_counts_from_dx(dx, (extents[i],))[0] if current[i] != 1 else 1
        for i in range(3)
    )


def cable_dx_axis(name: str):
    """A named ``dx`` axis (metres) over the cable's own
    ``system/blockMeshDict``, shared by both cable tutorials."""
    return block_mesh_resolution_axis(
        name, documents=(BLOCK_MESH_DICT_DOCUMENT,),
        resolution=_dx_to_hex_cell_counts, expected_blocks=1, value_kind="scalar",
        unit="m", exclusive_minimum=0,
        description=(
            "The cable's cell size: each blockMesh cell count not fixed at 1 is that direction's extent "
            "(system/blockMeshDict's vertices times its scale) over dx, which must divide it evenly."
        ),
    )
