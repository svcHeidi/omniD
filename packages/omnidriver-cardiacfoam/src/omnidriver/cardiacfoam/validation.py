from __future__ import annotations

import dataclasses
import math
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from omnidriver.cardiacfoam.dict_entries_catalog import HETEROGENEITY_MODELS
from omnidriver.cardiacfoam.electro_files import (
    ACTIVE_TENSION, CONDUCTION_SYSTEM, ECG, ELECTRO_FILES, IONIC, MYOCARDIUM, TORSO,
)
from omnidriver.cardiacfoam.solver_coupling import DEFAULT_CONDUCTION_SOLVER as _DEFAULT_CONDUCTION_SOLVER
from omnidriver.cardiacfoam.solver_coupling import SOLVER_COMPATIBILITY_RULES
from omnidriver.core.planning_types import diagnostic
from omnidriver.openfoam.literals import switch_value

if TYPE_CHECKING:
    from omnidriver.core.planning_types import StrictDiagnostic


def _diagnostic_from_phase(phase: str, field: str, message: str, level: str) -> "StrictDiagnostic":
    """A ``run_validation`` diagnostic from the ``(phase, field, message, level)`` call shape."""
    return diagnostic(level, "run_validation", message, source=phase, field=field)


def _catalogued(driver_path: str, value: Any) -> bool:
    """Whether the catalogue lists ``value``; a name it lacks may be one the scan registered, so a rule never refuses it."""
    from .record_key_validation import ELECTRO_ENTRIES_BY_PATH

    entry = ELECTRO_ENTRIES_BY_PATH.get(driver_path)
    return entry is not None and value in entry.enum_values


# Block-presence virtual keys: a catalogue entry gated on `$..._present`
# applies only to a context that holds a leaf under the block.
_VIRTUAL_PRESENCE_TRIGGERS: tuple[tuple[str, str], ...] = (
    # A single-cell run with no stimulus is legal: stimulusIO returns a
    # no-op protocol when the sub-dict is absent. Gating the stimulus family
    # on presence keeps a case that asked for none from being refused for
    # its stim_amplitude/nstim1.
    ("singleCellStimulus.", "$singleCellStimulus_present"),
    ("externalStimulus.", "$externalStimulus_present"),
)

#: Set true or false, never left out: the cell model reads ionicModel and its siblings, or ionicModels' blocks.
_IONIC_MODELS_PRESENT = "$ionicModels_present"

_HETEROGENEITY_SUPPORTED = "$ionicHeterogeneity_supported"

#: What a study writes to set each virtual key a catalogue predicate names: the block whose presence sets it, or the
#: real key whose values do (a model set by the record is not one a study can change).
VIRTUAL_KEY_SOURCES: dict[str, dict[str, Any]] = {
    **{virtual_key: {"block": prefix.removesuffix(".")} for prefix, virtual_key in _VIRTUAL_PRESENCE_TRIGGERS},
    _IONIC_MODELS_PRESENT: {"block": "ionicModels"},
    _HETEROGENEITY_SUPPORTED: {"ionicModel": sorted(HETEROGENEITY_MODELS)},
}

_PERSONALIZED_TEMPLATES_SUFFIX = ".personalizedTemplates."


def infer_virtual_presence(ctx: dict[str, Any], *, empty_blocks: "frozenset[str]" = frozenset()) -> None:
    """Set, in place, the virtual keys that a leaf of `ctx` under a block
    implies, ``$ionicModels_present``, and for each ECG domain holding ``personalizedTemplates`` the
    domain's own ``$personalizedTemplates_present`` and the block's
    ``$regionStates_present``, false without regionStates. Templates with ``ionicModels`` blocks require no shared key,
    since the C++ merges what each block lacks. A block named in
    ``empty_blocks`` (the file holds it with no leaf) counts as present. Idempotent."""
    for prefix, virtual_key in _VIRTUAL_PRESENCE_TRIGGERS:
        if virtual_key in ctx:
            continue
        if prefix.removesuffix(".") in empty_blocks or any(key.startswith(prefix) for key in ctx):
            ctx[virtual_key] = True
    ctx.setdefault(_IONIC_MODELS_PRESENT, any(key.startswith("ionicModels.") for key in ctx))
    for existing_key in [key for key in ctx if key.startswith("regions.") and ".singleCellStimulus." in key]:
        ctx[existing_key.split(".singleCellStimulus.")[0] + ".$singleCellStimulus_present"] = True
    for existing_key in [key for key in ctx if _PERSONALIZED_TEMPLATES_SUFFIX in key and not key.startswith("$")]:
        domain = existing_key.split(_PERSONALIZED_TEMPLATES_SUFFIX)[0]
        templates = domain + _PERSONALIZED_TEMPLATES_SUFFIX
        blocks = any(key.startswith(templates + "ionicModels.") for key in ctx)
        ctx[domain + ".$personalizedTemplates_present"] = not blocks
        ctx[templates + "$regionStates_present"] = blocks or templates + "regionStates" in ctx
    if ctx.get("activeTensionSignal") == "templates":
        ctx["$activeTensionTemplates_shared"] = not any(key.startswith("activeTensionTemplates.ionicModels.") for key in ctx)

    if ctx.get("myocardiumModel") == "eikonal" or ctx.get("ionicModel") in HETEROGENEITY_MODELS:
        ctx[_HETEROGENEITY_SUPPORTED] = True


_NETWORKS = CONDUCTION_SYSTEM + "."
_ECG = ECG + "."
_CONDUCTION_SOLVER = ".conductionSystemSolver"
_COUPLING = ".coupling."


def _networks(context: dict[str, Any]) -> list[str]:
    """The conduction networks with a leaf in ``context``."""
    return sorted({key[len(_NETWORKS):].split(".", 1)[0] for key in context if key.startswith(_NETWORKS)})


def _couplings(context: dict[str, Any]) -> list[tuple[str, str]]:
    """``(network, prefix of its coupling's keys)`` for each network holding a ``coupling`` block."""
    return [
        (network, f"{_NETWORKS}{network}{_COUPLING}") for network in _networks(context)
        if any(key.startswith(f"{_NETWORKS}{network}{_COUPLING}") for key in context)
    ]


def _evaluate_solver_coupling(context: dict[str, Any]) -> list["StrictDiagnostic"]:
    """Check each network's coupling against the network's solver and the myocardium model, as the C++ system builder
    resolves it."""
    errors: list["StrictDiagnostic"] = []
    myocardium = context.get("myocardiumModel")
    if myocardium is None:
        return errors
    for network, coupling in _couplings(context):
        purkinje = context.get(f"{_NETWORKS}{network}{_CONDUCTION_SOLVER}", _DEFAULT_CONDUCTION_SOLVER)
        field = f"{network}.coupling.type"
        actual = context.get(coupling + "type")
        rule = next((
            candidate for candidate in SOLVER_COMPATIBILITY_RULES
            if candidate["myocardium_model"] == myocardium and candidate["purkinje_solver"] in (purkinje, "*")
        ), None)
        if rule is None:
            errors.append(_diagnostic_from_phase(
                phase="physics", field=field, level="warning",
                message=(
                    f"Solver coupling compatibility is unknown for network {network!r}: myocardiumModel={myocardium}, "
                    f"conductionSystemSolver={purkinje!r}. No applicable compatibility rule is available."
                ),
            ))
            continue
        if not rule["valid"]:
            errors.append(_diagnostic_from_phase(
                phase="physics", field=field, level="error",
                message=(
                    f"Incompatible solver pair for network {network!r}: myocardiumModel={myocardium} with "
                    f"conductionSystemSolver={purkinje}. {rule.get('reason', '')}"
                ).strip(),
            ))
            continue
        required = rule.get("required_coupler")
        if required is None:
            continue
        if actual is None:
            errors.append(_diagnostic_from_phase(
                phase="physics", field=field, level="error",
                message=(
                    f"{field} is required: myocardiumModel={myocardium} + conductionSystemSolver={purkinje}; "
                    f"expected {required}."
                ),
            ))
        elif actual != required:
            errors.append(_diagnostic_from_phase(
                phase="physics", field=field, level="error",
                message=(
                    f"{field}={actual!r} is incompatible with myocardiumModel={myocardium} + "
                    f"conductionSystemSolver={purkinje}; expected {required}."
                ),
            ))
    return errors


def _evaluate_pvj_delay(context: dict[str, Any]) -> list["StrictDiagnostic"]:
    """reactionDiffusionPvjCoupler refuses a non-zero pvjDelay; the catalogue bounds it below."""
    return [
        _diagnostic_from_phase(
            phase="physics", field=f"{network}.coupling.pvjDelay",
            message=(
                f"{network}.coupling.pvjDelay: reactionDiffusionPvjCoupler refuses a non-zero pvjDelay; its junction "
                "delay comes from rPvj and the junction load."
            ),
            level="error",
        )
        for network, coupling in _couplings(context)
        if context.get(coupling + "type") == _RPVJ_COUPLER
        and (delay := _scalar(context.get(coupling + "pvjDelay"))) is not None and delay > 0
    ]


_HETEROGENEITY_PREFIX = "ionicHeterogeneity."
# 'gradientAxes' is a dynamic-name dictionary of named axes (e.g.
# 'apicobasal'), so the check below groups by axis name instead of assuming
# a single block. endoMInterface/mEpiInterface and the transmuralBands mode
# are not accepted, so there is no ordering check between them.
_GRADIENT_AXES_PREFIX = "ionicHeterogeneity.gradientAxes."


def _evaluate_heterogeneity(context: dict[str, Any]) -> list["StrictDiagnostic"]:
    errors: list["StrictDiagnostic"] = []
    het_keys = [k for k in context if k.startswith(_HETEROGENEITY_PREFIX)]
    if not het_keys:
        return errors

    from omnidriver.cardiacfoam.ionic_model_catalog import IONIC_MODEL_CATALOG

    transmural_keys = [k for k in het_keys if not k.startswith(_GRADIENT_AXES_PREFIX)]
    ga_keys = [k for k in het_keys if k.startswith(_GRADIENT_AXES_PREFIX)]

    model = context.get("ionicModel")
    entry = IONIC_MODEL_CATALOG.get(model) if model is not None else None

    if transmural_keys and entry is not None and not getattr(entry, "supports_heterogeneity", False):
        capable_models = sorted(
            n for n, e in IONIC_MODEL_CATALOG.items()
            if getattr(e, "supports_heterogeneity", False)
            and not n.endswith("compactBatched")
        )
        errors.append(_diagnostic_from_phase(
            phase="physics",
            field="ionicHeterogeneity",
            message=(
                f"ionicHeterogeneity is configured but ionicModel "
                f"{model!r} does not support transmural heterogeneity. "
                f"Supported models: {', '.join(capable_models)} "
                f"(and their compactBatched variants where available)."
            ),
            level="error",
        ))

    mode = context.get("ionicHeterogeneity.mode")
    if mode == "namedRegions":
        ranges = []
        for k, v in context.items():
            if k.startswith("ionicHeterogeneity.regions.") and k.endswith(".range"):
                region_name = k.split(".")[2]
                try:
                    if isinstance(v, str):
                        clean_v = v.strip("()[] ")
                        parts = clean_v.split()
                        min_v, max_v = float(parts[0]), float(parts[1])
                    else:
                        min_v, max_v = float(v[0]), float(v[1])
                    ranges.append((min_v, max_v, region_name, k))
                except (ValueError, TypeError, IndexError):
                    pass

        ranges.sort(key=lambda x: x[0])

        for i in range(len(ranges)):
            min_v, max_v, name, k = ranges[i]
            if min_v >= max_v:
                errors.append(_diagnostic_from_phase(
                    phase="physics",
                    field=k,
                    message=f"Region '{name}' range [{min_v}, {max_v}] must be strictly increasing.",
                    level="error",
                ))
            if min_v < 0.0 or max_v > 1.0:
                errors.append(_diagnostic_from_phase(
                    phase="physics",
                    field=k,
                    message=f"Region '{name}' range [{min_v}, {max_v}] must be within [0, 1].",
                    level="error",
                ))
            if i > 0:
                prev_min, prev_max, prev_name, prev_k = ranges[i - 1]
                if min_v < prev_max:
                    errors.append(_diagnostic_from_phase(
                        phase="physics",
                        field=k,
                        message=f"Region '{name}' range [{min_v}, {max_v}] overlaps with region '{prev_name}' [{prev_min}, {prev_max}].",
                        level="error",
                    ))

    if ga_keys:
        if entry is not None and not getattr(entry, "supports_gradient_axis_heterogeneity", False):
            capable_models = sorted(
                n for n, e in IONIC_MODEL_CATALOG.items()
                if getattr(e, "supports_gradient_axis_heterogeneity", False)
                and not n.endswith("compactBatched")
            )
            errors.append(_diagnostic_from_phase(
                phase="physics",
                field="ionicHeterogeneity.gradientAxes",
                message=(
                    f"ionicHeterogeneity.gradientAxes is configured but ionicModel "
                    f"{model!r} does not support gradient-axis heterogeneity. "
                    f"Supported models: {', '.join(capable_models)} "
                    f"(and their compactBatched variants where available)."
                ),
                level="error",
            ))

        # gradientAxes is a dynamic-name dictionary: more than one named axis
        # (e.g. apicobasal, longitudinal) can compose on the same run, each
        # validated independently.
        axis_names = sorted({
            k[len(_GRADIENT_AXES_PREFIX):].split(".", 1)[0]
            for k in ga_keys
            if "." in k[len(_GRADIENT_AXES_PREFIX):]
        })
        for axis in axis_names:
            prefix = f"{_GRADIENT_AXES_PREFIX}{axis}."

            # Mirrors ionicHeterogeneity::validateGradientAxisConfig exactly:
            # 0 < scalingMin <= scalingMax. beta carries no native constraint
            # (apexBaseScale accepts any value, positive or negative) and is
            # deliberately not checked here.
            scaling_min = context.get(prefix + "scalingMin")
            scaling_max = context.get(prefix + "scalingMax")
            if scaling_min is not None:
                try:
                    if float(scaling_min) <= 0:
                        errors.append(_diagnostic_from_phase(
                            phase="physics",
                            field=f"{prefix}scalingMin",
                            message=f"gradientAxes.{axis}.scalingMin ({scaling_min}) must be > 0.",
                            level="error",
                        ))
                except (TypeError, ValueError):
                    pass
            if scaling_max is not None:
                try:
                    if float(scaling_max) <= 0:
                        errors.append(_diagnostic_from_phase(
                            phase="physics",
                            field=f"{prefix}scalingMax",
                            message=f"gradientAxes.{axis}.scalingMax ({scaling_max}) must be > 0.",
                            level="error",
                        ))
                except (TypeError, ValueError):
                    pass
            if scaling_min is not None and scaling_max is not None:
                try:
                    if float(scaling_max) < float(scaling_min):
                        errors.append(_diagnostic_from_phase(
                            phase="physics",
                            field=f"{prefix}scalingMin",
                            message=(
                                f"gradientAxes.{axis}.scalingMax ({scaling_max}) must be >= "
                                f"scalingMin ({scaling_min})."
                            ),
                            level="error",
                        ))
                except (TypeError, ValueError):
                    pass

            # validateGradientAxisConfig also fatals on an empty 'variables'
            # list (ionicHeterogeneity.C).
            variables = context.get(prefix + "variables")
            if variables is not None:
                if isinstance(variables, str):
                    is_empty = not variables.strip("()[] ").strip()
                elif isinstance(variables, (list, tuple)):
                    is_empty = len(variables) == 0
                else:
                    is_empty = False
                if is_empty:
                    errors.append(_diagnostic_from_phase(
                        phase="physics",
                        field=f"{prefix}variables",
                        message=f"gradientAxes.{axis}.variables must not be empty.",
                        level="error",
                    ))

    return errors


def _evaluate_tissue_compatibility(context: dict[str, Any]) -> list["StrictDiagnostic"]:
    errors: list["StrictDiagnostic"] = []
    model = context.get("ionicModel")
    tissue = context.get("tissue")
    if model is None or tissue is None:
        return errors

    from omnidriver.cardiacfoam.ionic_model_catalog import IONIC_MODEL_CATALOG

    entry = IONIC_MODEL_CATALOG.get(model)
    if entry is None or not entry.compatible_tissues:
        return errors
    if not any(tissue in known.compatible_tissues for known in IONIC_MODEL_CATALOG.values()):
        return errors
    if "manufactured" in entry.compatible_tissues:
        return errors
    # ionicSelector::selectTissue accepts only the model's supportedTissueTypes(); the approximate labels are reached
    # through a myocyte region and ionicConstantOverrides, never through tissue.
    supported = entry.native_tissue_labels or entry.compatible_tissues
    if tissue not in supported:
        errors.append(_diagnostic_from_phase(
            phase="physics",
            field="tissue",
            message=(
                f"tissue {tissue!r} is not one ionicModel {model!r} supports (supportedTissueTypes): {list(supported)}."
            ),
            level="error",
        ))

    return errors


def _evaluate_personalized_templates(context: dict[str, Any]) -> list["StrictDiagnostic"]:
    """Value checks of the optional eikonalECG template-generation block; its required keys are the catalogue's ``required_when``."""
    errors: list["StrictDiagnostic"] = []
    domains = {
        key[len(_ECG):].split(".", 1)[0]
        for key in context
        if key.startswith(_ECG)
        and _PERSONALIZED_TEMPLATES_SUFFIX in key
    }
    for domain in sorted(domains):
        prefix = f"{_ECG}{domain}."
        template_prefix = prefix + "personalizedTemplates."
        field = f"{domain}.personalizedTemplates"
        ecg_solver = context.get(prefix + "ecgSolver")
        if ecg_solver != "eikonalECG":
            if not _catalogued("<domain>.ecgSolver", ecg_solver):
                continue
            errors.append(_diagnostic_from_phase(
                phase="physics", field=field,
                message="personalizedTemplates is supported only by ecgSolver=eikonalECG.",
                level="error",
            ))
            continue

        manufactured = (
            context.get(prefix + "ecgVerificationModel") == "manufacturedEikonalECGVerifier"
            or context.get(prefix + "verificationModel.type") == "manufacturedEikonalECGVerifier"
        )
        if manufactured:
            errors.append(_diagnostic_from_phase(
                phase="physics", field=field,
                message=("personalizedTemplates cannot be combined with a manufactured "
                         "eikonal ECG verification configuration."),
                level="error",
            ))

        def number(suffix: str) -> float | None:
            try:
                return float(context[template_prefix + suffix])
            except (KeyError, TypeError, ValueError):
                return None

        n_beats = number("nBeats")
        duration = number("duration")
        dt = number("dt")
        period = number("ionicModelConfig.singleCellStimulus.stim_period_S1")
        nstim2 = number("ionicModelConfig.singleCellStimulus.nstim2")
        if n_beats is not None and n_beats < 1:
            errors.append(_diagnostic_from_phase("physics", template_prefix + "nBeats", "personalizedTemplates.nBeats must be at least 1.", "error"))
        if duration is not None and duration <= 0:
            errors.append(_diagnostic_from_phase("physics", template_prefix + "duration", "personalizedTemplates.duration must be positive.", "error"))
        if dt is not None and dt <= 0:
            errors.append(_diagnostic_from_phase("physics", template_prefix + "dt", "personalizedTemplates.dt must be positive.", "error"))
        if duration is not None and period is not None and duration > 1e-3 * period:
            errors.append(_diagnostic_from_phase("physics", template_prefix + "duration", "personalizedTemplates.duration must not exceed one S1 period.", "error"))
        if nstim2 is not None and nstim2 != 0:
            errors.append(_diagnostic_from_phase("physics", template_prefix + "ionicModelConfig.singleCellStimulus.nstim2", "personalizedTemplates does not support non-zero nstim2.", "error"))
        if not any(key.startswith(("ionicHeterogeneity.", template_prefix + "ionicModels.")) for key in context):
            errors.append(_diagnostic_from_phase("physics", "ionicHeterogeneity", "personalizedTemplates requires an ionicHeterogeneity block.", "error"))

    return errors


_TISSUE_ANISOTROPIC_VERIFIER = "manufacturedAnisotropicMonodomainVerifier"
_ECG_PSEUDO_VERIFIER = "manufacturedPseudoECGVerifier"


def _as_switch_bool(value: Any) -> bool:
    """An OpenFOAM ``Switch``-shaped value as a bool; a missing one reads as the native default, false."""
    return bool(switch_value(value))


def _evaluate_ecg_anisotropic_consistency(context: dict[str, Any]) -> list["StrictDiagnostic"]:
    """An ECG domain's ``verificationModel.anisotropic`` is yes exactly when the tissue verifier is the anisotropic one."""
    # A mismatch silently checks the pseudo-ECG samples against the wrong reference field.
    errors: list["StrictDiagnostic"] = []
    tissue_verifier = context.get("verificationModel.type")
    if tissue_verifier is not None and not _catalogued(
        "verificationModel.type", tissue_verifier,
    ):
        return errors
    tissue_is_anisotropic = tissue_verifier == _TISSUE_ANISOTROPIC_VERIFIER

    domains = {
        key[len(_ECG):].split(".", 1)[0]
        for key in context
        if key.startswith(_ECG)
    }
    for domain in sorted(domains):
        prefix = f"{_ECG}{domain}."
        # Only manufacturedPseudoECGVerifier reads `anisotropic`.
        if context.get(prefix + "verificationModel.type") != _ECG_PSEUDO_VERIFIER:
            continue

        field = f"{domain}.verificationModel.anisotropic"
        anisotropic = _as_switch_bool(context.get(prefix + "verificationModel.anisotropic"))
        if anisotropic == tissue_is_anisotropic:
            continue

        tissue_type = context.get("verificationModel.type")
        if anisotropic:
            message = (
                f"{ECG}:{field} is yes, but {MYOCARDIUM}:verificationModel.type "
                f"is {tissue_type!r}, not {_TISSUE_ANISOTROPIC_VERIFIER!r}. "
                "anisotropic must match the tissue verifier actually driving the solve."
            )
        else:
            message = (
                f"{ECG}:{field} is no (or unset), but "
                f"{MYOCARDIUM}:verificationModel.type is "
                f"{_TISSUE_ANISOTROPIC_VERIFIER!r}. anisotropic must be yes "
                f"when the tissue verifier is {_TISSUE_ANISOTROPIC_VERIFIER!r}."
            )
        errors.append(_diagnostic_from_phase(
            phase="physics", field=field, message=message, level="error",
        ))
    return errors


def _evaluate_anisotropic_verifier_dimension(context: dict[str, Any]) -> list["StrictDiagnostic"]:
    """The anisotropic tissue verifier is 3D only: ``validateConfiguration`` in
    ``src/verificationModels/monodomainVerification/manufacturedAnisotropicMonodomainVerifier.C`` stops on any
    geometric dimension but 3, as ``Allrun -field anisotropic`` refuses ``-dim`` 1 or 2."""
    if context.get("verificationModel.type") != _TISSUE_ANISOTROPIC_VERIFIER:
        return []
    dimension = str(context.get("dimension", "")).strip('"')
    if dimension in ("", "3D"):
        return []
    return [_diagnostic_from_phase(
        phase="physics", field="dimension", level="error",
        message=(
            f"dimension is {dimension}, but {MYOCARDIUM}:verificationModel.type is "
            f"{_TISSUE_ANISOTROPIC_VERIFIER!r}, whose sin^2 field is 3D only; run it in 3D, or take the FDA field "
            "(the pseudo-ECG record's field axis, fda)."
        ),
    )]


_RPVJ_COUPLER = "reactionDiffusionPvjCoupler"



class _Graph(NamedTuple):
    """What a graph file says: its catalogued keys, the ways they break the C++, and the facts other documents are judged against."""

    raw: dict[str, str]
    breaks: tuple[tuple[str, str, str], ...]
    nodes: int | None
    locations: tuple[tuple[float, float, float], ...] | None


@lru_cache(maxsize=8)
def _read_graph(path: str, stamp: tuple[int, int]) -> _Graph:
    """A graph file once per file version: a plan judges the case twice."""
    from omnidriver.openfoam.dictionary_reader import read_foam_entries

    from .common_dict_entries import PURKINJE_GRAPH_ENTRIES

    return _parse_graph(read_foam_entries(Path(path), [entry.driver_path for entry in PURKINJE_GRAPH_ENTRIES]))


def _materialized_graphs(case_root: Path, context: dict[str, Any]) -> dict[str, tuple[str, _Graph]]:
    """Each network's graph file the case holds: its case-relative path and what it says."""
    graphs: dict[str, tuple[str, _Graph]] = {}
    for network in _networks(context):
        name = context.get(f"{_NETWORKS}{network}.graphFile")
        if name is None:
            continue
        relpath = f"constant/{name}"
        path = case_root / relpath
        if not path.is_file():
            continue
        status = path.stat()
        graphs[network] = (
            relpath, _read_graph(str(path.resolve()), (status.st_mtime_ns, status.st_size)),
        )
    return graphs


def _tree_break(pairs: list[tuple[int, int]], nodes: int) -> str | None:
    """Why ``pairs`` over ``nodes`` nodes is not the tree ``conductionGraph::buildTreeTopology`` requires, or ``None``."""
    if len(pairs) != nodes - 1:
        return (
            f"conductionEdges has {len(pairs)} edges over {nodes} nodes; the tree "
            f"conductionGraph::buildTreeTopology requires has {nodes - 1}"
        )
    neighbours: dict[int, list[int]] = {}
    for a, b in pairs:
        neighbours.setdefault(a, []).append(b)
        neighbours.setdefault(b, []).append(a)
    reached, frontier = {0}, [0]
    while frontier:
        for neighbour in neighbours.get(frontier.pop(), ()):
            if neighbour not in reached:
                reached.add(neighbour)
                frontier.append(neighbour)
    if len(reached) != nodes:
        return f"conductionEdges is not connected: node 0 reaches {len(reached)} of {nodes} nodes"
    return None


def _parse_graph(raw: dict[str, str]) -> _Graph:
    """A graph's catalogued keys read once. Its breaks are, as ``(level, key, reason)``, each way the text breaks
    what ``conductionGraph::readFromDict`` and ``conductionSystemDomain::readGraphFile`` require or what a solver
    then divides by or sorts on, an error, and each key it sets that omniD cannot read, a note that leaves it to
    the solver; a key the file lacks is the catalogue's to report."""
    from omnidriver.openfoam.literals import list_elements, parse_scalar_list_literal, parse_vector3_literal

    breaks: list[tuple[str, str, str]] = []

    def unread(key: str, why: str) -> None:
        breaks.append(("info", key, f"{key} is not judged, since omniD cannot read it ({why}); the solver will"))

    def elements(key: str) -> list[str] | None:
        try:
            return list_elements(raw[key]) if key in raw else None
        except ValueError as exc:
            unread(key, str(exc))
            return None

    def labels(key: str, values: list[str]) -> list[int] | None:
        try:
            return [int(value) for value in values]
        except ValueError:
            unread(key, "a value is not a node index")
            return None

    def scalars(key: str, values: list[str]) -> list[float] | None:
        try:
            return [float(value) for value in values]
        except ValueError:
            unread(key, "a value is not a number")
            return None

    def positions(key: str, values: list[str]) -> list[tuple[float, float, float]] | None:
        try:
            return [parse_vector3_literal(value) for value in values]
        except ValueError as exc:
            unread(key, str(exc))
            return None

    def invalid(key: str, noun: str, rule: str, entries: list[tuple[int, float]]) -> None:
        shown = ", ".join(f"entry {index} has {value:g}" for index, value in entries[:5])
        breaks.append(("error", key, f"{key} holds {len(entries)} {noun}{'' if len(entries) == 1 else 's'} {rule}: {shown}"))

    nodes = None
    edges = elements("conductionEdges")
    if edges is not None:
        pairs = []
        lengths: list[tuple[int, float]] = []
        conductances: list[tuple[int, float]] = []
        for index, text in enumerate(edges):
            try:
                values = parse_scalar_list_literal(text)
            except ValueError as exc:
                unread("conductionEdges", f"entry {index}: {exc}")
                break
            if len(values) != 4:
                breaks.append((
                    "error", "conductionEdges",
                    f"conductionEdges entry {index} has {len(values)} values, not (nodeA nodeB length conductance)",
                ))
                break
            if not all(math.isfinite(value) for value in values[:2]):
                breaks.append(("error", "conductionEdges", f"conductionEdges entry {index} names a node that is no number"))
                break
            if values[0] != int(values[0]) or values[1] != int(values[1]):
                breaks.append((
                    "error", "conductionEdges",
                    f"conductionEdges entry {index} names node {values[0]:g} and {values[1]:g}; the solver truncates a "
                    "node index to a whole number",
                ))
                break
            pairs.append((int(values[0]), int(values[1])))
            if not (math.isfinite(values[2]) and values[2] > 0):
                lengths.append((index, values[2]))
            if not (math.isfinite(values[3]) and values[3] >= 0):
                conductances.append((index, values[3]))
        else:
            if any(node < 0 for pair in pairs for node in pair):
                breaks.append(("error", "conductionEdges", "conductionEdges names a negative node index; nodes count from 0"))
            else:
                nodes = max([0, *(node for pair in pairs for node in pair)]) + 1
                if (reason := _tree_break(pairs, nodes)) is not None:
                    breaks.append(("error", "conductionEdges", reason))
            if lengths:
                invalid("conductionEdges", "edge", "whose length is not above 0, which the solvers divide by or sort on", lengths)
            if conductances:
                invalid("conductionEdges", "edge", "whose conductance is not 0 or more, 0 being a blocked edge", conductances)
    pvj = elements("pvjNodes")
    pvj_nodes = labels("pvjNodes", pvj) if pvj is not None else None
    points = elements("points") if nodes is not None else None
    if nodes is not None:
        root = labels("rootNode", [raw["rootNode"]]) if "rootNode" in raw else None
        if root is not None and not 0 <= root[0] < nodes:
            breaks.append(("error", "rootNode", f"rootNode {root[0]} is outside the graph's nodes 0 to {nodes - 1}"))
        outside = [node for node in pvj_nodes or () if not 0 <= node < nodes]
        if outside:
            breaks.append(("error", "pvjNodes", f"pvjNodes {outside[:5]} are outside the graph's nodes 0 to {nodes - 1}"))
        if points is not None and len(points) != nodes:
            breaks.append(("error", "points", f"points holds {len(points)} positions for {nodes} nodes"))
    locations = elements("pvjLocations")
    if pvj_nodes is not None and locations is not None and len(locations) != len(pvj_nodes):
        breaks.append(("error", "pvjLocations", f"pvjLocations holds {len(locations)} values for {len(pvj_nodes)} pvjNodes"))
    resistances = elements("pvjResistances")
    values = scalars("pvjResistances", resistances) if resistances is not None else None
    if values is not None and (bad := [(i, v) for i, v in enumerate(values) if not (math.isfinite(v) and v > 0)]):
        invalid("pvjResistances", "junction", "whose resistance is not above 0, which a junction current is divided by", bad)
    located = positions("pvjLocations", locations) if locations is not None else None
    return _Graph(raw, tuple(breaks), nodes, tuple(located) if located is not None else None)


def _evaluate_conduction_graphs(graphs: dict[str, tuple[str, _Graph]]) -> list["StrictDiagnostic"]:
    """The catalogue's rules and the tree the C++ requires, over each network's graph file."""
    from omnidriver.openfoam.case_rules import rule_diagnostics

    from .common_dict_entries import PURKINJE_GRAPH_ENTRIES

    found: list["StrictDiagnostic"] = []
    for relpath, graph in graphs.values():
        found += rule_diagnostics(PURKINJE_GRAPH_ENTRIES, graph.raw, document=relpath)
        found += [
            diagnostic(
                level, "conduction_graph_invalid" if level == "error" else "conduction_graph_unjudged",
                f"{relpath}: {reason}.", source=relpath, field=key,
            )
            for level, key, reason in graph.breaks
        ]
    return found


_RESISTANCE_READERS = (_RPVJ_COUPLER, "eikonalMonodomainPvjCoupler")


def _evaluate_pvj_resistance_lengths(
    context: dict[str, Any], graphs: dict[str, tuple[str, _Graph]],
) -> list["StrictDiagnostic"]:
    """A graph's ``pvjResistances`` of the wrong length, where a coupling of its network reads it: the implicit
    scheme stops on any other length than one per junction (``pvjMapper::depositImplicitCoupling``), and the
    explicit couplers index one per junction, past the end of a shorter list. A longer one is harmless there."""
    from omnidriver.openfoam.literals import list_elements

    found: list["StrictDiagnostic"] = []
    for network, coupling in _couplings(context):
        coupler = context.get(coupling + "type")
        if coupler not in _RESISTANCE_READERS:
            continue
        block = f"{network}.coupling"
        if network not in graphs or "pvjResistances" not in graphs[network][1].raw:
            continue
        relpath, graph = graphs[network]
        raw = graph.raw
        try:
            resistances, junctions = len(list_elements(raw["pvjResistances"])), len(list_elements(raw["pvjNodes"]))
        except (KeyError, ValueError):
            continue
        implicit = coupler == _RPVJ_COUPLER and context.get(coupling + "pvjCouplingScheme") == "implicit"
        if resistances == 0 or resistances == junctions or (resistances > junctions and not implicit):
            continue
        reader = (
            "the implicit scheme (pvjMapper::depositImplicitCoupling) stops on any other length" if implicit
            else f"{coupler} reads one per junction, past the list's end"
        )
        found.append(diagnostic(
            "error", "conduction_graph_invalid",
            f"{relpath}: pvjResistances holds {resistances} values for {junctions} pvjNodes, and {block} "
            f"couples the network; {reader}.",
            source=relpath, field="pvjResistances",
        ))
    return found


def _evaluate_pvj_resistance_requirement(
    context: dict[str, Any], graphs: dict[str, tuple[str, _Graph]], document: str,
) -> list["StrictDiagnostic"]:
    """``rPvj`` is required only when the materialized graph has no ``pvjResistances``, which a ``required_when`` cannot see; an absent graph defers."""
    from omnidriver.openfoam.literals import list_elements

    found: list["StrictDiagnostic"] = []
    for network, coupling in _couplings(context):
        if context.get(coupling + "type") != _RPVJ_COUPLER:
            continue
        rpvj_key = f"{network}.coupling.rPvj"
        if coupling + "rPvj" in context or network not in graphs:
            continue
        relpath, graph = graphs[network]
        raw = graph.raw
        try:
            if "pvjResistances" in raw and list_elements(raw["pvjResistances"]):
                continue
        except ValueError:
            continue
        found.append(diagnostic(
            "error", "missing_rpvj",
            (
                f"network {network!r} is coupled via {_RPVJ_COUPLER} "
                f"but neither rPvj nor a graph-provided pvjResistances list is available: the "
                f"materialized graph file {relpath!r} has no pvjResistances, and rPvj is not "
                f"set. reactionDiffusionPvjCoupler.C will FatalError on dict.get<scalar>(\"rPvj\")."
            ),
            source=document, field=rpvj_key,
        ))
    return found


_PVJ_RADIUS_PATH = "<network>.coupling.pvjRadius"


def _vector(point: tuple[float, ...]) -> str:
    return "(" + " ".join(f"{component:g}" for component in point) + ")"


def _distance_outside(point: tuple[float, ...], low: tuple[float, ...], high: tuple[float, ...]) -> float:
    return math.sqrt(sum(max(floor - x, x - ceiling, 0.0) ** 2 for x, floor, ceiling in zip(point, low, high)))


def _evaluate_graph_placement(
    context: dict[str, Any], graphs: dict[str, tuple[str, _Graph]], document: str, mesh: Path,
) -> list["StrictDiagnostic"]:
    """What the case's ``conductionSystemProperties`` and mesh say about each network's graph.

    ``rootStimulus.node`` past the graph's last node is an error: ``conductionSystemDomain::readRootStimulus``
    range-checks only the graph's own ``rootNode``, and the stimulus is then added past the end of the applied-current
    buffer. ``pvjMapper`` couples a junction with no cell centre in its sphere to the nearest cell, which is how a
    tree grown on the endocardial surface meets the mesh; only a location more than ``pvjRadius`` beyond the mesh's
    bounding box, which no surface-grown junction is, is an error (a graph in other units than its mesh)."""
    from omnidriver.openfoam.polymesh import points_bounds

    from .record_key_validation import ELECTRO_ENTRIES_BY_PATH

    found: list["StrictDiagnostic"] = []
    for network, (relpath, graph) in graphs.items():
        key = f"{network}.rootStimulus.node"
        node = context.get(_NETWORKS + key)
        if graph.nodes is not None and isinstance(node, int) and node >= graph.nodes:
            found.append(diagnostic(
                "error", "conduction_graph_invalid",
                f"{document}: {key} is {node}, outside the nodes 0 to {graph.nodes - 1} of {relpath}; the solver "
                "adds the stimulus past the end of the network's buffers without a message.",
                source=document, field=key,
            ))
    default_radius = float(ELECTRO_ENTRIES_BY_PATH[_PVJ_RADIUS_PATH].default)
    points_file = mesh / "points"
    extent: tuple[tuple[float, ...], tuple[float, ...]] | None = None
    unreadable = False
    for network, coupling in _couplings(context):
        if network not in graphs:
            continue
        block = f"{network}.coupling"
        radius = context.get(coupling + "pvjRadius", default_radius)
        if isinstance(radius, bool) or not isinstance(radius, (int, float)):
            continue
        relpath, graph = graphs[network]
        if graph.locations is None:
            continue
        if extent is None and not unreadable:
            try:
                extent = points_bounds(points_file)
            except ValueError as exc:
                unreadable = True
                found.append(diagnostic(
                    "info", "conduction_graph_unjudged",
                    f"{relpath}: pvjLocations are not judged against the mesh, since omniD cannot read its extent ({exc}); "
                    "the solver will not judge them either.",
                    source=relpath, field="pvjLocations",
                ))
        if extent is None:
            continue
        outside = [(i, d) for i, location in enumerate(graph.locations) if (d := _distance_outside(location, *extent)) > radius]
        if outside:
            i, distance = outside[0]
            found.append(diagnostic(
                "error", "conduction_graph_invalid",
                f"{relpath}: {len(outside)} of {len(graph.locations)} pvjLocations lie more than {block}'s pvjRadius "
                f"({radius:g} m) outside the mesh's bounding box {_vector(extent[0])} to {_vector(extent[1])}; "
                f"junction {i} at {_vector(graph.locations[i])} is {distance:g} m outside it. pvjMapper couples such "
                "a junction to the nearest cell, however far, without a message. Do the graph and the mesh use the "
                "same unit?",
                source=relpath, field="pvjLocations",
            ))
    return found


def _scalar(value: Any) -> float | None:
    try:
        return float(getattr(value, "value", value))
    except (TypeError, ValueError):
        return None


_PVJ_COUPLERS = (_RPVJ_COUPLER, "eikonalMonodomainPvjCoupler")


def _sphere(around: Any, radius: float, kernel: str) -> list[tuple[int, float, float]]:
    """``(cell, weight, volume)`` of the cells ``pvjMapper`` gathers for a junction: those with a centre within
    ``radius``, weighted by the kernel, or the nearest cell alone with weight 1 when none is."""
    if not around.within:
        return [(around.nearest.label, 1.0, around.nearest.volume)] if around.nearest is not None else []
    if kernel == "gaussian":
        return [(c.label, math.exp(-4.5 * c.distance ** 2 / (radius * radius)), c.volume) for c in around.within]
    if kernel == "linear":
        return [(c.label, 1.0 - c.distance / radius, c.volume) for c in around.within]
    return [(c.label, 1.0, c.volume) for c in around.within]


def _groups(spheres: list[list[tuple[int, float, float]]]) -> list[list[int]]:
    """The junctions whose cell sets overlap, transitively, as lists of junction indices."""
    parent = list(range(len(spheres)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict[int, int] = {}
    for junction, cells in enumerate(spheres):
        for cell, _, _ in cells:
            parent[find(junction)] = find(owner.setdefault(cell, junction))
    groups: dict[int, list[int]] = {}
    for junction in range(len(spheres)):
        groups.setdefault(find(junction), []).append(junction)
    return list(groups.values())


def _decay_rate(members: list[tuple[float, list[tuple[int, float, float]]]]) -> float:
    """The largest decay rate, in 1/(ohm m^3), of the explicit junction terms of ``members``, each a resistance and
    its ``(cell, weight, volume)``. Junction ``k`` gives its cells ``w_ck / (R_k V_k)`` times the difference of the
    network voltage and ``<V>_k = sum_j w_jk V_j Vm_j / V_k``, ``V_k = sum(w V)``: a sum of rank-one operators
    ``a_k b_k^T`` whose non-zero eigenvalues are those of ``N_lk = sum_j w_lj w_kj V_j / (V_l V_k R_k)``. That is
    similar to the symmetric ``D^(1/2) P P^T D^(1/2)``, ``D = diag(1/R)``, ``P_lj = w_lj sqrt(V_j) / V_l``, whose
    largest eigenvalue the power iteration finds."""
    scaled = []
    for resistance, cells in members:
        total = sum(w * v for _, w, v in cells)
        scaled.append((resistance ** -0.5, [(cell, w * v ** 0.5 / total) for cell, w, v in cells]))
    x = [1.0] * len(scaled)
    rate = 0.0
    for _ in range(1000):
        along: dict[int, float] = {}
        for (d, row), xk in zip(scaled, x):
            for cell, p in row:
                along[cell] = along.get(cell, 0.0) + d * xk * p
        y = [d * sum(p * along[cell] for cell, p in row) for d, row in scaled]
        norm = math.sqrt(sum(value * value for value in y))
        if norm == 0.0:
            return 0.0
        previous, rate = rate, sum(a * b for a, b in zip(x, y)) / sum(a * a for a in x)
        x = [value / norm for value in y]
        if abs(rate - previous) <= 1e-9 * rate:
            break
    return rate


def _evaluate_pvj_stability(
    context: dict[str, Any], graphs: dict[str, tuple[str, _Graph]], case_root: Path, document: str, mesh: Path,
) -> list["StrictDiagnostic"]:
    """A junction resistance below the bound under which the tissue's Vm near the junction alternates in sign and grows.

    A junction term the tissue receives explicitly (``pvjCouplingScheme explicit``, or absent) spreads
    ``w (Vn - <V>) / (R V_s)`` over each junction's cells, ``<V>`` being the old mean of their Vm, ``V_s = sum(w V)``.
    ``reactionDiffusionPvjCoupler`` does so only when ``couplingMode`` is ``unidirectional``: in ``bidirectional``
    mode its tissue receives the current the network solved, whatever the scheme, and is stable at every
    resistance. ``eikonalMonodomainPvjCoupler`` does so in either mode, its network being a prescribed template.
    That is a rank-one operator per junction, and the junctions whose cells overlap form one
    operator: its largest decay rate ``k`` is the largest eigenvalue of ``N_lk = sum_j w_lj w_kj V_j / (V_l V_k R_k chi cm)``
    (for a junction alone, ``sum(w^2 V) / (R chi cm V_s^2)``). The tissue's ``ddtSchemes`` operator keeps it stable
    while ``k dt`` stays below the scheme's bound, the OpenFOAM layer's ddt stability attribute
    (``fv_schemes.ddt_stability_limits``), and decays it with an alternating ripple above half of that. The inputs are ``deltaT``, ``ddtSchemes``, the tissue's ``chi`` and ``cm``, the resistances and
    the weights, volumes and labels of the cells ``pvjMapper`` gathers. The cells need the mesh, so a case without
    one is reported as not judged."""
    from foamlib import FoamFile

    from omnidriver.openfoam.fv_schemes import ddt_stability_limits
    from omnidriver.openfoam.literals import list_elements
    from omnidriver.openfoam.polymesh import cells_around

    from .record_key_validation import ELECTRO_ENTRIES_BY_PATH

    blocks = [
        (network, coupling) for network, coupling in _couplings(context)
        if (coupler := context.get(coupling + "type")) in _PVJ_COUPLERS
        and context.get(coupling + "pvjCouplingScheme", "explicit") == "explicit"
        and (coupler != _RPVJ_COUPLER or context.get(coupling + "couplingMode") == "unidirectional")
        and network in graphs
    ]
    if not blocks or context.get("myocardiumModel") not in ("monodomain", "bidomain") or (
        context.get("torsoCoupling") == "bath"
    ):
        return []
    try:
        dt = _scalar(FoamFile(case_root / "system" / "controlDict")["deltaT"])
        ddt = FoamFile(case_root / "system" / "fvSchemes")["ddtSchemes"]
        written = ddt.get("ddt(Vm)", ddt["default"])
        scheme = str(written.split()[0] if isinstance(written, str) else written[0] if isinstance(written, (tuple, list)) else written)
    except (OSError, ValueError, KeyError):
        return []
    chi, cm = _scalar(context.get("chi")), _scalar(context.get("cm"))
    if dt is None or chi is None or cm is None or not (dt > 0 and chi * cm > 0):
        return []
    stability_limits = ddt_stability_limits()
    if scheme not in stability_limits:
        return [diagnostic(
            "info", "pvj_stability_unjudged",
            f"{document}: the junction resistance is not judged against a stability bound, since ddtSchemes {scheme!r} "
            f"is not one whose limit omniD knows ({', '.join(stability_limits)}).",
            source=document, field="ddtSchemes",
        )]
    limit = stability_limits[scheme]
    scale = dt / (chi * cm)
    default_radius = float(ELECTRO_ENTRIES_BY_PATH[_PVJ_RADIUS_PATH].default)
    form = (
        f"dt*sum(w^2 V)/(chi*cm*sum(w V)^2*A) for a junction sharing no cells, and for junctions that share cells "
        f"the largest eigenvalue of N_lk = sum_j(w_lj w_kj V_j)/(V_l V_k R_k) times dt/(chi*cm) must stay below "
        f"A (w the kernel weight, V the cell volume, V_l = sum(w V)); A = {limit:g} for ddtSchemes {scheme}"
    )
    capped = (
        " The explicit solver caps deltaT at maxCo*min(dx^2/D) (myocardiumDomain::applyModelTimeControls), which "
        "lowers the bound." if context.get("solutionAlgorithm") == "explicit" else ""
    )
    found: list["StrictDiagnostic"] = []
    for network, coupling in blocks:
        block = f"{network}.coupling"
        graph = graphs[network][1]
        locations = graph.locations or ()
        try:
            listed = [float(item) for item in list_elements(graph.raw["pvjResistances"])] if "pvjResistances" in graph.raw else []
        except ValueError:
            continue
        rpvj = _scalar(context.get(coupling + "rPvj"))
        resistances = listed if len(listed) >= len(locations) > 0 else [rpvj] * len(locations)
        radius = _scalar(context.get(coupling + "pvjRadius", default_radius))
        if not locations or None in resistances or radius is None or not radius > 0:
            continue
        surroundings, why = None, "before the mesh exists"
        try:
            surroundings = cells_around(mesh, locations, radius)
        except FileNotFoundError:
            pass
        except ValueError as exc:
            why = f"since omniD cannot read the mesh ({exc})"
        if surroundings is None:
            found.append(diagnostic(
                "info", "pvj_stability_unjudged",
                f"{document}: {block}'s junction resistance is not judged against a stability bound {why}. "
                f"an explicit junction term is stable only above R = {form}; dt/(chi*cm) is {scale:.4g} ohm m^3/A "
                f"(dt {dt:g} s, chi*cm {chi * cm:g} F/m^3).",
                source=document, field=block + ".rPvj",
            ))
            continue
        kernel = str(context.get(coupling + "pvjKernel", "uniform"))
        spheres = [_sphere(around, radius, kernel) for around in surroundings]
        keep = [i for i, cells in enumerate(spheres) if cells]
        spheres, resistances = [spheres[i] for i in keep], [resistances[i] for i in keep]
        judged = [
            (group, scale * _decay_rate([(resistances[i], spheres[i]) for i in group])) for group in _groups(spheres)
        ]
        unstable = [(rate / limit, group) for group, rate in judged if rate > limit]
        if unstable:
            worst, group = max(unstable)
            lowest = min(group, key=lambda i: resistances[i])
            found.append(diagnostic(
                "error", "pvj_resistance_below_stability_bound",
                f"{document}: {sum(len(g) for _, g in unstable)} junctions of {block}, in {len(unstable)} groups of "
                f"junctions that share cells, have resistances below the bound under which the tissue's Vm near the "
                f"junction alternates in sign and grows. With pvjCouplingScheme explicit the bound is R = {form}; "
                f"dt {dt:g} s, chi*cm {chi * cm:g} F/m^3, cells within pvjRadius {radius:g} m. The worst group has "
                f"{len(group)} junctions and a rate times dt of {worst * limit:.4g} against {limit:g}: its lowest "
                f"resistance, {resistances[lowest]:g} ohm, would have to be {resistances[lowest] * worst:.4g} ohm, "
                f"with the others raised alike. Raise the resistances, shorten deltaT, or set pvjCouplingScheme "
                f"implicit, which puts the junction term on the tissue's matrix diagonal, with no bound.{capped}",
                source=document, field=block + ".rPvj",
            ))
            continue
        rippling = [(rate / limit, group) for group, rate in judged if rate > limit / 2]
        if rippling:
            worst, group = max(rippling)
            found.append(diagnostic(
                "info", "pvj_stability_ripple",
                f"{document}: {len(rippling)} groups of junctions of {block} are stable but within a factor 2 of the "
                f"bound: the rate times dt of the worst, {len(group)} junctions, is {worst * limit:.4g} against "
                f"{limit:g}, so the tissue's Vm near them carries a decaying ripple that alternates in sign each step.",
                source=document, field=block + ".rPvj",
            ))
    return found


#: The uniform conductivity tensors, and where a tensor's diagonal sits in its six (symmetric) or nine components.
_CONDUCTIVITY_TENSORS = ("conductivity", "conductivityIntracellular", "conductivityExtracellular")
_DIAGONAL = {6: (0, 3, 5), 9: (0, 4, 8)}


def _evaluate_conductivity_diagonal(context: dict[str, Any], document: str) -> list["StrictDiagnostic"]:
    """A conductivity is never negative along an axis: every diagonal component of a uniform tensor is at least 0
    (0 along an axis is an insulating direction, as openCARP's g_* minimum 0 allows)."""
    errors: list["StrictDiagnostic"] = []
    for key in _CONDUCTIVITY_TENSORS:
        value = context.get(key)
        components = getattr(value, "value", value)
        try:
            components = [float(item) for item in components]
        except (TypeError, ValueError):
            continue
        indices = _DIAGONAL.get(len(components))
        if indices is None:
            continue
        diagonal = [components[i] for i in indices]
        if any(item < 0 for item in diagonal):
            errors.append(diagnostic(
                "error", "run_validation", f"{key} has diagonal {diagonal}; each diagonal component must be at least 0.",
                source=document, field=key, detail={"rule": {"diagonal_minimum": 0}},
            ))
    return errors


def cross_field_diagnostics(context: dict[str, Any], *, myocardium: str = MYOCARDIUM) -> list["StrictDiagnostic"]:
    """The rules between values that no single catalogue entry states, over ``context``, an
    ``electro_files.composed_context``; ``myocardium`` names the myocardiumProperties a finding is reported in."""
    return (
        _evaluate_solver_coupling(context)
        + _evaluate_pvj_delay(context)
        + _evaluate_heterogeneity(context)
        + _evaluate_personalized_templates(context)
        + _evaluate_tissue_compatibility(context)
        + _evaluate_ecg_anisotropic_consistency(context)
        + _evaluate_anisotropic_verifier_dimension(context)
        + _evaluate_conductivity_diagonal(context, myocardium)
    )


#: Why the C++ leaves each topic file unread when the root or myocardiumProperties does not declare it.
_UNREAD_BECAUSE: dict[str, str] = {
    MYOCARDIUM: "electroModel is not electrophysiology",
    IONIC: "myocardiumModel eikonal integrates no cell model",
    CONDUCTION_SYSTEM: "conductionSystem is off",
    TORSO: "torsoCoupling is none",
    ECG: "ecg is off",
    ACTIVE_TENSION: "activeTension is off, or the case is not a single cell",
}


def _entry_of(entries: tuple[Any, ...], key: str) -> Any:
    from omnidriver.core.contracts.catalogue_paths import slot_key
    from omnidriver.openfoam.case_rules import match_dynamic_entry

    exact = next((entry for entry in entries if slot_key(entry.driver_path) == key), None)
    if exact is not None:
        return exact
    match = match_dynamic_entry(key, entries)
    return None if match is None else match[0]


def file_diagnostics(case: Any, catalogue: Any) -> list["StrictDiagnostic"]:
    """What the C++'s reading of the files says of ``case`` (an ``electro_files.ElectroCase``) that no single file's
    rules can: a topic file it holds and the root does not declare, a key in a file the C++ does not read it from
    (naming the one it does), and a key of the cell model in both its files, where ionicProperties' entry wins."""
    from .electro_files import cell_model_owner

    found: list["StrictDiagnostic"] = []
    for name in ELECTRO_FILES:
        if name not in case.read and case.path(name).is_file() and name in _UNREAD_BECAUSE:
            # A case keeps the file a variant of its root reads (``Allrun -ecg``), so it is a note, not a warning.
            found.append(diagnostic(
                "info", "electro_file_not_read",
                f"{case.relpath(name)} is not read: {_UNREAD_BECAUSE[name]}.", source=case.relpath(name),
            ))
    owner = cell_model_owner(case.selectors) if IONIC in case.read else None
    documents = {name: catalogue.entries_for(name) for name in ELECTRO_FILES}
    # With no ionicProperties read, the C++ takes ionicHeterogeneity from myocardiumProperties.
    heterogeneity = () if IONIC in case.read else tuple(
        entry for entry in documents[IONIC] if ".ionicHeterogeneity." in f".{entry.driver_path}"
    )
    for name in case.read:
        accepted = documents[name] + (documents[IONIC] if name == owner else ()) + (
            heterogeneity if name == MYOCARDIUM else ()
        )
        for key in case.leaves[name]:
            if _entry_of(accepted, key) is not None or _entry_of(documents[name], key.rsplit(".", 1)[0]) is not None:
                continue
            elsewhere = [other for other in ELECTRO_FILES if other != name and _entry_of(documents[other], key)]
            if elsewhere:
                found.append(diagnostic(
                    "warning", "electro_key_misplaced",
                    f"{case.relpath(name)}: {key} is not read from this file; the catalogue places it in "
                    f"{' or '.join(elsewhere)}" + (
                        f", whose cell-model keys the C++ also reads from {owner}" if IONIC in elsewhere and owner else ""
                    ) + ".",
                    source=case.relpath(name), field=key,
                ))
    if owner is not None:
        def entries(name: str) -> set[str]:
            return {key.split(".", 1)[0] for key in case.leaves[name] if not key.startswith("#")}

        for entry in sorted(entries(owner) & entries(IONIC)):
            found.append(diagnostic(
                "warning", "cell_model_key_in_both",
                f"{entry} is in both {case.relpath(owner)} and {case.relpath(IONIC)}; the cell model reads "
                f"ionicProperties' entry and ignores the other.",
                source=case.relpath(owner), field=entry,
            ))
    return found


def _in_its_file(case: Any, found: "StrictDiagnostic") -> "StrictDiagnostic":
    """A cross-field finding, named by the file of ``case`` that holds its key: the file whose prefix the key
    carries in the composed context, else the first file read that sets the key or an entry beside it, else the
    file the cell model's keys go in."""
    from .electro_files import COMPOSED_PREFIX, cell_model_owner

    field = found.field or ""
    for name, prefix in COMPOSED_PREFIX.items():
        if field.startswith(prefix):
            return dataclasses.replace(found, source=case.relpath(name), field=field[len(prefix):])
    order = [IONIC, cell_model_owner(case.selectors), *ELECTRO_FILES]
    read = [name for name in dict.fromkeys(order) if name in case.read]
    block = field.split(".", 1)[0] + "."
    for holds in (lambda leaf: leaf == field or leaf.startswith(field + "."), lambda leaf: leaf.startswith(block)):
        for name in read:
            if any(holds(leaf) for leaf in case.leaves[name]):
                return dataclasses.replace(found, source=case.relpath(name))
    return dataclasses.replace(found, source=case.relpath(IONIC if IONIC in case.read else MYOCARDIUM))


def case_diagnostics(case_root: Path, *, mapping: Any = None) -> tuple["StrictDiagnostic", ...]:
    """Every rule the resolved case at ``case_root`` violates: the catalogue's relations over each electro file the
    C++ reads (ionicProperties judged as the cell model reads it, with its owner file's entries) and over
    ``prePacingProperties``, ``electroMechanicalProperties`` and the Purkinje graph each network names, the keys the
    supplied C++ (``mapping``) requires, the files' own placement (:func:`file_diagnostics`), and cardiacFOAM's
    cross-field rules. A single-region case with no ``electroProperties`` violates none. ``physicsProperties``' one
    key is judged by ``physics_layout``."""
    from omnidriver.openfoam.case_rules import read_leaves, rule_diagnostics

    from .cardiacfoam_plugin import CardiacFoamPlugin
    from .electro_files import composed_context, read_electro_case
    from .physics_layout import region_of
    from .record_key_validation import documents

    case_root = Path(case_root)
    try:
        case = read_electro_case(case_root)
    except (OSError, ValueError, KeyError) as exc:
        return (diagnostic(
            "error", "electro_file_unreadable",
            f"a file the case's electroProperties declares cannot be read: {exc!r}", source="constant/electroProperties",
        ),)
    if case is None:
        return ()
    catalogue = CardiacFoamPlugin.get_dictionary_catalog()
    found: list["StrictDiagnostic"] = []
    for name in case.read:
        found += rule_diagnostics(
            catalogue.entries_for(name), case.context(name), document=case.relpath(name), mapping=mapping,
            catalogue=catalogue,
        )
    found += file_diagnostics(case, catalogue)
    for name in ("prePacingProperties", "electroMechanicalProperties"):
        relative = documents(region_of(case_root, "electro"))[name]
        if not (case_root / relative).is_file():
            continue
        try:
            leaves = read_leaves(case_root / relative)
        except (OSError, ValueError, KeyError) as exc:
            found.append(diagnostic("error", "case_unreadable", f"{relative} cannot be read: {exc}", source=relative))
        else:
            held = {**case.selectors, **leaves}
            infer_virtual_presence(held)
            found += rule_diagnostics(
                catalogue.entries_for(name), held, document=relative, mapping=mapping, catalogue=catalogue,
            )
    context = composed_context(case)
    networks = case.relpath(CONDUCTION_SYSTEM)
    mesh = case.directory / "polyMesh"
    graphs = _materialized_graphs(case_root, context)
    return tuple(
        found
        + [
            _in_its_file(case, finding) if finding.source == "physics" else finding
            for finding in cross_field_diagnostics(context, myocardium=case.relpath(MYOCARDIUM))
        ]
        + _evaluate_conduction_graphs(graphs)
        + _evaluate_pvj_resistance_lengths(context, graphs)
        + _evaluate_pvj_resistance_requirement(context, graphs, networks)
        + _evaluate_graph_placement(context, graphs, networks, mesh)
        + _evaluate_pvj_stability(context, graphs, case_root, networks, mesh)
    )
