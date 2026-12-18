"""Cross-domain solver coupling rules: which ``myocardiumModel`` x ``conductionSystemSolver`` x ``required_coupler`` combinations are valid, and why the invalid ones are forbidden.

Kept apart from ``ionic_model_catalog.py`` because the rules concern solver compatibility, not any ionic model."""
from __future__ import annotations

from typing import Final


#: The network solver ``conductionSystemDomain`` builds when ``conductionSystemSolver`` is absent.
DEFAULT_CONDUCTION_SOLVER: Final = "monodomain1DSolver"

SOLVER_COMPATIBILITY_RULES: Final[tuple[dict, ...]] = (
    {
        "myocardium_model": "monodomain",
        "purkinje_solver": "monodomain1DSolver",
        "required_coupler": "reactionDiffusionPvjCoupler",
        "valid": True,
    },
    {
        "myocardium_model": "eikonal",
        "purkinje_solver": "eikonalSolver1D",
        "required_coupler": "eikonalPvjCoupler",
        "valid": True,
    },
    {
        "myocardium_model": "eikonal",
        "purkinje_solver": "restitutionEikonalSolver1D",
        "required_coupler": "eikonalPvjCoupler",
        "valid": True,
    },
    {
        "myocardium_model": "monodomain",
        "purkinje_solver": "eikonalSolver",
        "required_coupler": None,
        "valid": False,
        "reason": "Incompatible physics: reaction-diffusion myocardium cannot couple to eikonal Purkinje",
    },
    {
        "myocardium_model": "monodomain",
        "purkinje_solver": "eikonalSolver1D",
        "required_coupler": "eikonalMonodomainPvjCoupler",
        "valid": True,
    },
    {
        "myocardium_model": "monodomain",
        "purkinje_solver": "restitutionEikonalSolver1D",
        "required_coupler": "eikonalMonodomainPvjCoupler",
        "valid": True,
    },
    {
        "myocardium_model": "eikonal",
        "purkinje_solver": "monodomain1DSolver",
        "required_coupler": None,
        "valid": False,
        "reason": "Incompatible physics: eikonal myocardium cannot couple to reaction-diffusion Purkinje",
    },
    {
        "myocardium_model": "bidomain",
        "purkinje_solver": "monodomain1DSolver",
        "required_coupler": "reactionDiffusionPvjCoupler",
        "valid": True,
    },
    {
        "myocardium_model": "bidomain",
        "purkinje_solver": "*",
        "required_coupler": None,
        "valid": False,
        "reason": "bidomain only supports reaction-diffusion coupling",
    },
)
