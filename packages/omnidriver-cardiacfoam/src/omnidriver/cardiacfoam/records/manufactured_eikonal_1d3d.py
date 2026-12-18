"""``manufacturedEikonal1D3DSphere``, the eikonal Purkinje-graph junction on gmsh tetrahedra of a sealed sphere,
against the exact radial solution."""

from __future__ import annotations

from omnidriver.core.tutorial_records import CaseSignature

from .allrun import allrun_record
from .case_outputs import ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES, electro_slot

SIGNATURE = CaseSignature(
    selections={
        electro_slot(ELECTRO_PROPERTIES, "electroModel"): "electrophysiology",
        electro_slot(MYOCARDIUM_PROPERTIES, "myocardiumModel"): "eikonal",
        electro_slot(MYOCARDIUM_PROPERTIES, "verificationModel.type"): "manufacturedRadialEikonalVerifier",
    },
    regression=True,
)

RECORD = allrun_record(
    "manufacturedEikonal1D3DSphere", "manufacturedSolutions/eikonal/coupled1D3DSphere",
    signature=SIGNATURE,
    options=(
        ("numberCells", "-N", "integer"),
        ("seed", "-seed", "integer"),
        ("PeL", "-PeL", "scalar"),
        ("ballRatio", "-ballRatio", "scalar"),
        ("seedProfile", "-seedProfile", "enum"),
        ("axes", "-axes", "vector3"),
        ("convection", "-convection", "enum"),
        ("gradient", "-gradient", "enum"),
        ("upstream", "-upstream", "enum"),
        ("conormalStabilisation", "-conormalStabilisation", "boolean"),
    ),
    produces=("postProcessing/radial_errors.dat",),
    parallel=False,
)
