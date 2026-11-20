"""Static catalogue of active tension models: the variables each exposes, so an agent can plan output without running the solver.

The names are those each model's ``io*Names()`` accessors return; ``scripts/regenerate-model-catalogs.py --check``
compares them with a supplied C++ source."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class ActiveTensionModelEntry:
    """Metadata for a single active tension model."""

    states: tuple[str, ...]
    """State variables."""

    algebraic: tuple[str, ...]
    """Algebraic variables."""

    # Only the user-facing, dict-overridable constants: those a model derives at
    # ``initConsts`` (e.g. Land-Niederer's ``AC_k_uw``, ``AC_cds``, ``AC_A``) are
    # omitted, since the solver recomputes them; override the constant they derive from.
    constants: tuple[str, ...]
    """Constant parameters."""

    recommended_exports: tuple[str, ...]
    """Minimum useful export set."""

    description: str
    """Human-readable description."""

    drive_signal: str
    """The ionic-model signal the model needs, ``Vm`` or ``Cai``: what its C++ ``requirements()`` sets."""

    notes: str = ""
    """Additional notes or warnings."""

    aliases: tuple[str, ...] = ()
    """Alternative names for this model."""

    @property
    def output_variables(self) -> tuple[str, ...]:
        """The names ``outputVariables.activeTension`` may list: the states, the algebraic variables and
        ``RATES_<state>``, spelled exactly, as ``activeTensionIO`` matches them."""
        return (*self.states, *self.algebraic, *(f"RATES_{state}" for state in self.states))


ACTIVE_TENSION_MODEL_CATALOG: Final[dict[str, ActiveTensionModelEntry]] = {
    "NashPanfilov": ActiveTensionModelEntry(
        drive_signal="Vm",
        states=("Ta",),
        algebraic=("AV_u", "AV_e"),
        constants=("AC_Vp", "AC_Vr", "AC_Vth", "AC_e0", "AC_kTa"),
        recommended_exports=("Ta",),
        description="Nash-Panfilov active tension model (2004).",
        aliases=("Nash-Panfilov", "phenomenological active stress"),
    ),
    "NashPanfilovBatched": ActiveTensionModelEntry(
        drive_signal="Vm",
        states=("Ta",),
        algebraic=("AV_u", "AV_e"),
        constants=("AC_Vp", "AC_Vr", "AC_Vth", "AC_e0", "AC_kTa"),
        recommended_exports=("Ta",),
        description="Nash-Panfilov active tension model (2004) - GPU batched implementation.",
        aliases=("Nash-Panfilov GPU",),
    ),
    "LandNiederer": ActiveTensionModelEntry(
        drive_signal="Cai",
        states=("XS", "XW", "TRPN", "TmBlocked", "ZETAS", "ZETAW", "Cd"),
        algebraic=(
            "AV_XU", "AV_gamma_rate", "AV_gamma_rate_w", "AV_xb_uw", "AV_xb_ws",
            "AV_xb_su", "AV_xb_wu", "AV_xb_su_gamma", "AV_xb_wu_gamma", "AV_ca50",
            "AV_Lfac", "AV_dCd_dt", "AV_Fd", "AV_F1", "AV_Ta", "AV_Tp", "AV_T",
            "AV_Cai", "AV_lambda", "AV_lambda_rate",
        ),
        constants=(
            "AC_perm50", "AC_TRPN_n", "AC_koff", "AC_dr", "AC_wfrac", "AC_TOT_A",
            "AC_ktm_unblock", "AC_beta_1", "AC_beta_0", "AC_gamma", "AC_gamma_wu",
            "AC_phi", "AC_nperm", "AC_ca50_ref", "AC_Tref", "AC_nu", "AC_mu",
            "AC_par_k", "AC_b", "AC_eta_l", "AC_eta_s", "AC_passive_a",
        ),
        recommended_exports=("AV_Ta",),
        description=(
            "Land-Niederer myofilament contraction model (2017): 7-state "
            "crossbridge/tropomyosin system driven by intracellular Ca and "
            "sarcomere stretch."
        ),
        notes=(
            "Length- and velocity-dependent active tension (Frank-Starling); "
            "requires AV_Cai, AV_lambda, AV_lambda_rate to be supplied by the "
            "caller. Dict also accepts 'preconditioningTime' (default 1000 ms)."
        ),
        aliases=("Land-Niederer", "Land2017"),
    ),
    "LandNiedererBatched": ActiveTensionModelEntry(
        drive_signal="Cai",
        states=("XS", "XW", "TRPN", "TmBlocked", "ZETAS", "ZETAW", "Cd"),
        algebraic=(
            "AV_XU", "AV_gamma_rate", "AV_gamma_rate_w", "AV_xb_uw", "AV_xb_ws",
            "AV_xb_su", "AV_xb_wu", "AV_xb_su_gamma", "AV_xb_wu_gamma", "AV_ca50",
            "AV_Lfac", "AV_dCd_dt", "AV_Fd", "AV_F1", "AV_Ta", "AV_Tp", "AV_T",
            "AV_Cai", "AV_lambda", "AV_lambda_rate",
        ),
        constants=(
            "AC_perm50", "AC_TRPN_n", "AC_koff", "AC_dr", "AC_wfrac", "AC_TOT_A",
            "AC_ktm_unblock", "AC_beta_1", "AC_beta_0", "AC_gamma", "AC_gamma_wu",
            "AC_phi", "AC_nperm", "AC_ca50_ref", "AC_Tref", "AC_nu", "AC_mu",
            "AC_par_k", "AC_b", "AC_eta_l", "AC_eta_s", "AC_passive_a",
        ),
        recommended_exports=("AV_Ta",),
        description=(
            "Land-Niederer myofilament contraction model (2017) - GPU batched "
            "implementation."
        ),
        notes=(
            "GPU batched variant of LandNiederer; same states/constants. Dict "
            "also accepts 'preconditioningTime' (default 1000 ms)."
        ),
        aliases=("Land-Niederer GPU", "Land2017 GPU"),
    ),
    "LandNiedererTWorld": ActiveTensionModelEntry(
        drive_signal="Cai",
        states=("Ca_TRPN", "TmBlocked", "XW", "XS", "ZETAS", "ZETAW"),
        algebraic=(
            "AV_XU", "AV_gamma_rate", "AV_gamma_rate_w", "AV_xb_uw", "AV_xb_ws",
            "AV_xb_su", "AV_xb_wu", "AV_xb_su_gamma", "AV_xb_wu_gamma", "AV_Ta",
            "AV_d_Ca_TRPN", "AV_Cai", "AV_lambda", "AV_lambda_rate", "AV_Lfac",
            "AV_ca50",
        ),
        constants=(
            "AC_TOT_A", "AC_TRPN_n", "AC_Tref", "AC_beta_0", "AC_beta_1", "AC_dr",
            "AC_fracTnIpo", "AC_contraction_gamma", "AC_gamma_wu", "AC_koff",
            "AC_ktm_unblock", "AC_lambda_max", "AC_lambda_min", "AC_mu", "AC_nperm",
            "AC_nu", "AC_perm50", "AC_phi", "AC_wfrac", "AC_fMyBPC_PKA", "AC_fTnI_PKA",
        ),
        recommended_exports=("AV_Ta",),
        description=(
            "T-World 2025 six-state Land-style contraction subsystem, driven by "
            "intracellular calcium and sarcomere stretch."
        ),
        notes=(
            "Twelve derived constants are deliberately omitted because the "
            "constructor recomputes them after overrides. "
            "Requires Cai and lambda; preconditioningTime defaults to 1000 ms."
        ),
        aliases=("Land-Niederer TWorld", "TWorld contraction subsystem"),
    ),
    "LandNiedererTWorldBatched": ActiveTensionModelEntry(
        drive_signal="Cai",
        states=("Ca_TRPN", "TmBlocked", "XW", "XS", "ZETAS", "ZETAW"),
        algebraic=(
            "AV_XU", "AV_gamma_rate", "AV_gamma_rate_w", "AV_xb_uw", "AV_xb_ws",
            "AV_xb_su", "AV_xb_wu", "AV_xb_su_gamma", "AV_xb_wu_gamma", "AV_Ta",
            "AV_d_Ca_TRPN", "AV_Cai", "AV_lambda", "AV_lambda_rate", "AV_Lfac",
            "AV_ca50",
        ),
        constants=(
            "AC_TOT_A", "AC_TRPN_n", "AC_Tref", "AC_beta_0", "AC_beta_1", "AC_dr",
            "AC_fracTnIpo", "AC_contraction_gamma", "AC_gamma_wu", "AC_koff",
            "AC_ktm_unblock", "AC_lambda_max", "AC_lambda_min", "AC_mu", "AC_nperm",
            "AC_nu", "AC_perm50", "AC_phi", "AC_wfrac", "AC_fMyBPC_PKA", "AC_fTnI_PKA",
        ),
        recommended_exports=("AV_Ta",),
        description=(
            "GPU-batched T-World 2025 six-state Land-style contraction subsystem."
        ),
        notes=(
            "Same state and user-facing constant contract as LandNiedererTWorld. "
            "The batched constructor accepts couplingSignal Cai (or cai) and "
            "preconditioningTime defaults to 1000 ms."
        ),
        aliases=("Land-Niederer TWorld GPU", "TWorld contraction subsystem GPU"),
    ),
    "ManufacturedElectromechanics": ActiveTensionModelEntry(
        drive_signal="Vm",
        states=("Ta",),
        algebraic=("Vm", "lambda", "voltageActivation", "lengthFactor"),
        constants=("Tmax", "V0", "gamma"),
        recommended_exports=("Ta",),
        description="Manufactured active-tension model for electromechanics verification.",
        notes="Verification-only model used by the total-Lagrangian electromechanics MMS.",
    ),
}
