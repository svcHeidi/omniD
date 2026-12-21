"""cardiacFoam-owned physicsProperties, prePacingProperties and Purkinje graph catalog entries."""

from __future__ import annotations

from dataclasses import replace
from typing import Final

from omnidriver.core.contracts.catalogue_paths import slot_key
from omnidriver.core.contracts.dictionary import DictEntry

from .dict_entries_catalog import CELL_MODEL_DOMAINS, ELECTRO_ENTRY_GROUPS, IONIC_MODEL_MENU, ode_solver_entries


PHYSICS_PROPERTY_ENTRIES: Final[tuple[DictEntry, ...]] = (
    DictEntry(
        driver_path="type",
        phases=frozenset({"physics"}),
        description=(
            "Top-level physics model selector. Cardiac tutorial values in this repository "
            "include electroModel and electroMechanicalModel."
        ),
        source_refs=(
            "modules/physicsModel/src/solids4FoamModels/physicsModel/physicsModel.C",
            "applications/utilities/listCellModelsVariables/listCellModelsVariables.C",
            "src/electroModels/core/electroModel.H",
        ),
        value_kind="enum",
        enum_values=("electroModel", "electroMechanicalModel"),
        required=True,
    ),
)


_PRE_PACING_SOURCE = ("src/genericWriter/prePacingIO.H",)
_PRE_PACING_SOLVERS = {"myocardiumModel": CELL_MODEL_DOMAINS}
_PRE_PACING_TOKEN = "$PRE_PACING."
_PRE_PACING_REGION = _PRE_PACING_TOKEN + "regions.<region_name>."


def _pre_pacing_entries(scope: str) -> tuple[DictEntry, ...]:
    """The keys ``prePacingIO::readEntries`` reads, at the file's root or in one ``regions.<region_name>`` block, by ``scope``."""
    bindings = {"<region_name>": None} if scope != _PRE_PACING_TOKEN else {}
    ionic = ("src/ionicModels/ionicModel/ionicModel.C",)
    prepacing = ("src/electroModels/electroDomains/myocardiumDomain/myocardiumPrePacing.C",)

    def entry(key: str, **fields) -> DictEntry:
        return DictEntry(
            driver_path=scope + key, phases=frozenset({"solver"}), allowed_bindings=bindings,
            applicable_when=_PRE_PACING_SOLVERS, **fields,
        )

    return (
        entry(
            "enabled", value_kind="boolean",
            description=(
                "Whether pre-pacing runs. The file's presence enables it, so the key is only needed to set "
                "false, which leaves the cells (at the root: the whole case) at their initial state."
            ),
            source_refs=(*_PRE_PACING_SOURCE, *prepacing),
            notes="Absent, it is true.",
            typical_value="true",
        ),
        entry(
            "tolerance", value_kind="scalar", typical_value="1e-4",
            description=(
                "Largest relative change of any ionic state variable between successive beats "
                "below which a pre-paced cell counts as converged. Pre-pacing stops after two "
                "consecutive converged beats."
            ),
            source_refs=(*_PRE_PACING_SOURCE, *ionic),
        ),
        entry(
            "absoluteTolerance", value_kind="scalar", default="1e-10",
            description=(
                "Absolute part of the convergence test: a state converges when it changes by at most "
                "absoluteTolerance + tolerance*max(|a|, |b|) between beats."
            ),
            source_refs=_PRE_PACING_SOURCE,
        ),
        entry(
            "minBeats", value_kind="integer", typical_value="10",
            description="Fewest beats to pace before the convergence test may stop pre-pacing.",
            source_refs=(*_PRE_PACING_SOURCE, *ionic),
        ),
        entry(
            "maxBeats", value_kind="integer", typical_value="3000",
            description=(
                "Most beats to pace; a cell that has not converged by then is a fatal error. "
                "It also sets the number of pulses of the pacing protocol (its nstim1)."
            ),
            source_refs=(*_PRE_PACING_SOURCE, *ionic, *prepacing),
        ),
        entry(
            "beatComparisonInterval", value_kind="scalar", unit="ms", typical_value="200",
            description=(
                "Time between ionic-state comparisons when the pacing protocol has no S1 period "
                "(stim_period_S1 unset or zero), for a self-beating model; with a S1 period the "
                "comparison is once per S1 cycle."
            ),
            source_refs=(*_PRE_PACING_SOURCE, *ionic, *prepacing),
            notes=(
                "Pre-pacing is refused when no pacing protocol exists: either a singleCellStimulus "
                "(in this file, else the cell model's) or this key must be present."
            ),
        ),
        entry(
            "singleCellIonicModel", value_kind="enum", enum_values=IONIC_MODEL_MENU,
            description=(
                "Ionic model that paces the single cell, in place of the tissue's own ionicModel; "
                "typically the batched twin of a model that is slow to pace. Left unset, the cell "
                "uses the tissue's model."
            ),
            source_refs=(*_PRE_PACING_SOURCE, *prepacing),
            constraints=(
                "Its state variables must match the tissue model's, in name and order, or "
                "pre-pacing is refused: the converged state seeds the tissue.",
            ),
        ),
        *ode_solver_entries(
            scope, slot_key(scope), "$ODESolver_present", True, allowed_bindings=bindings, applicable_when=_PRE_PACING_SOLVERS,
            source_refs=(*_PRE_PACING_SOURCE, *prepacing),
        ),
        entry(
            "deltaT", value_kind="scalar", unit="s",
            description=(
                "Time step of the single-cell pre-pacing integration. Unset or 0, the cell uses the case's deltaT."
            ),
            source_refs=(*_PRE_PACING_SOURCE, *prepacing),
        ),
    )


def _as(entry: DictEntry, original: str, qualifier: str = "") -> DictEntry:
    """``entry`` described by the path it copies, so its prose is stated once."""
    return replace(entry, description=f"As {original}{qualifier}.", notes="", constraints=())


def _pre_pacing_stimulus_entries(scope: str) -> tuple[DictEntry, ...]:
    """The pacing protocol, which ``myocardiumPrePacing`` hands to the same ``stimulusIO::loadStimulusProtocol`` as
    the cell model's ``singleCellStimulus``: that block's entries, re-rooted under ``scope`` and applying to the models
    that read the file, with the four protocol keys required together once any key of the block is set."""
    presence = slot_key(f"{scope}$singleCellStimulus_present")
    bindings = {"<region_name>": None} if scope != _PRE_PACING_TOKEN else {}
    prefix = "$IONIC.singleCellStimulus."
    return tuple(
        replace(
            _as(entry, entry.driver_path),
            driver_path=f"{scope}singleCellStimulus.{entry.driver_path.removeprefix(prefix)}",
            applicable_when=_PRE_PACING_SOLVERS, allowed_bindings=bindings, typical_value="",
            required=False, required_when={presence: True} if entry.required_when else {},
            source_refs=(*_PRE_PACING_SOURCE, *entry.source_refs),
            notes="Set to maxBeats whatever it says, so every beat is paced." if entry.driver_path.endswith(".nstim1") else "",
        )
        for entry in ELECTRO_ENTRY_GROUPS["ionicProperties"] if entry.driver_path.startswith(prefix)
    )


def _pre_pacing_region_entries() -> tuple[DictEntry, ...]:
    """The root entries again inside one ``regions.<region_name>`` block, which overrides each for one tissue region."""
    root = (*_pre_pacing_entries(_PRE_PACING_TOKEN), *_pre_pacing_stimulus_entries(_PRE_PACING_TOKEN))
    region = (*_pre_pacing_entries(_PRE_PACING_REGION), *_pre_pacing_stimulus_entries(_PRE_PACING_REGION))
    return tuple(
        _as(entry, original.driver_path, ", for one region; absent, the root's value")
        for original, entry in zip(root, region, strict=True)
    )


#: The opt-in ``constant/prePacingProperties``, whose paths carry the scope
#: token ``$PRE_PACING`` because ``deltaT`` is also a ``controlDict`` key: its absence disables pre-pacing,
#: and ``regions.<region_name>`` overrides each key above for one tissue region.
#: Monodomain and bidomain build the myocardium domain that reads it;
#: a single cell and the eikonal model do not.
PRE_PACING_PROPERTY_ENTRIES: Final[tuple[DictEntry, ...]] = (
    *_pre_pacing_entries(_PRE_PACING_TOKEN), *_pre_pacing_stimulus_entries(_PRE_PACING_TOKEN),
    *_pre_pacing_region_entries(),
)


_EM = "src/electroMechanicalModels/"
_EM_VERIFIER = "src/verificationModels/electromechanicsVerification/"
_EM_COEFFS = "$ELECTRO_MECHANICAL."
_EM_VERIFIER_APPLIES = {_EM_COEFFS + "verificationModel.type": "manufacturedElectromechanicsVerifier"}
_EM_TEMPLATES = {_EM_COEFFS + "activeTensionSignal": "templates"}


def _active_tension_template_entries() -> tuple[DictEntry, ...]:
    """``activeTensionTemplates``, which ``templateSignalProvider`` hands to the same ``ionicTemplates::generate`` as
    eikonalECG's ``personalizedTemplates``: that block's entries, re-rooted in electroMechanicalProperties and
    applying when ``activeTensionSignal`` is ``templates``."""
    ecg = "<domain>."
    block = ecg + "personalizedTemplates."
    here = _EM_COEFFS + "activeTensionTemplates."

    def moved(path: str) -> str:
        return here + path.removeprefix(block)

    return tuple(
        replace(
            _as(entry, entry.driver_path),
            driver_path=moved(entry.driver_path), allowed_bindings={},
            applicable_when={
                **_EM_TEMPLATES,
                **{moved(key): value for key, value in entry.applicable_when.items() if key.startswith(block)},
            },
            forbidden_when={moved(key): value for key, value in entry.forbidden_when.items()},
            required_when={
                ("$activeTensionTemplates_shared" if key == ecg + "$personalizedTemplates_present" else moved(key)): value
                for key, value in entry.required_when.items()
            },
            source_refs=(_EM + "sequentialElectroMechanical/sequentialElectroMechanical.C", *entry.source_refs),
        )
        for entry in ELECTRO_ENTRY_GROUPS["ecgProperties"] if entry.driver_path.startswith(block)
    )


#: ``constant/electroMechanicalProperties``: ``electroMechanicalModel`` selects the model, whose settings sit beside
#: it. The token ``$ELECTRO_MECHANICAL`` keeps its ``verificationModel`` apart from myocardiumProperties' one.
ELECTRO_MECHANICAL_PROPERTY_ENTRIES: Final[tuple[DictEntry, ...]] = (
    DictEntry(
        driver_path="electroMechanicalModel", phases=frozenset({"physics"}), value_kind="enum",
        enum_values=("sequentialElectroMechanical",), required=True,
        description="Electromechanical model.",
        source_refs=(_EM + "electroMechanicalModel/electroMechanicalModel.C",),
    ),
    *(
        DictEntry(
            driver_path=f"{role}Region", phases=frozenset({"physics"}), value_kind="word", default=role,
            description=f"Mesh region of the {role} model, which holds its files in constant, system and 0.",
            source_refs=(_EM + "electroMechanicalModel/electroMechanicalModel.C",),
        )
        for role in ("electro", "solid")
    ),
    DictEntry(
        driver_path=_EM_COEFFS + "activeTensionSignal", phases=frozenset({"physics"}), value_kind="enum",
        enum_values=("electro", "templates"), default="electro",
        menu_when={"myocardiumModel": {"eikonalIonic": ("electro",)}},
        description=(
            "Where the active-tension model reads Vm and Cai. electro: the electrophysiology's ionic model. templates: "
            "one single-cell template per ionicHeterogeneity region (activeTensionTemplates), evaluated at "
            "t - activationTime in each cell."
        ),
        source_refs=(_EM + "sequentialElectroMechanical/sequentialElectroMechanical.C",),
        notes=(
            "With templates and an eikonal electrophysiology, the activation is solved once in the first step and the "
            "controlDict deltaT drives the run. The templates need an activationTime field and an ionicHeterogeneity "
            "block in the electro region's myocardiumProperties."
        ),
    ),
    *_active_tension_template_entries(),
    DictEntry(
        driver_path=_EM_COEFFS + "batchSize", phases=frozenset({"solver"}), value_kind="integer",
        description="Cells per batch of the shared ionic and active-tension cell system.",
        notes="Defaults to 128 for batched models and 1 for scalar ones.",
        source_refs=("src/electroModels/core/cellModelAssembly.C", "src/electroModels/core/cellReaction.C"),
        applicable_when={_EM_COEFFS + "activeTensionSignal": "electro"},
    ),
    DictEntry(
        driver_path=_EM_COEFFS + "TaScale", phases=frozenset({"physics"}), value_kind="scalar", typical_value="1e3",
        description="Factor from the active-tension model's units to the active tension Ta in Pa.",
        source_refs=(_EM + "sequentialElectroMechanical/sequentialElectroMechanical.C",),
        notes="The manufactured electromechanics verifier reads the same key.",
    ),
    DictEntry(
        driver_path=_EM_COEFFS + "verificationModel.type", phases=frozenset({"physics"}), value_kind="enum",
        enum_values=("manufacturedElectromechanicsVerifier",),
        description="Electromechanical verification model; the verifier is built only when the verificationModel sub-dictionary exists.",
        source_refs=(_EM_VERIFIER + "electromechanicalVerificationModel.C", _EM_VERIFIER + "manufacturedElectromechanicsVerifier.C"),
    ),
    DictEntry(
        driver_path=_EM_COEFFS + "verificationModel.amplitude", phases=frozenset({"physics"}), value_kind="vector3",
        typical_value="(0.02 0.02 0.02)",
        description="Amplitude of the manufactured displacement D = amplitude * (x^2 y, y^2 z, z^2 x) * sin(t).",
        source_refs=(_EM_VERIFIER + "manufacturedElectromechanicsVerifier.C", _EM_VERIFIER + "manufacturedElectromechanicsReference.H"),
        notes=(
            "The verifier reads it with this default. manufacturedElectromechanicsAmplitude in the reference header "
            "reads it with no default, but nothing in the source calls that function."
        ),
        applicable_when=_EM_VERIFIER_APPLIES,
    ),
    DictEntry(
        driver_path=_EM_COEFFS + "verificationModel.initializeFields", phases=frozenset({"physics"}),
        value_kind="boolean", typical_value="true",
        description="Whether the verifier sets Vm and D to the manufactured solution at initialisation.",
        source_refs=(_EM_VERIFIER + "manufacturedElectromechanicsVerifier.C",),
        applicable_when=_EM_VERIFIER_APPLIES,
    ),
    *(
        DictEntry(
            driver_path=_EM_COEFFS + "verificationModel." + key, phases=frozenset({"physics"}),
            value_kind="scalar", typical_value=default, description=description,
            source_refs=(_EM_VERIFIER + "manufacturedElectromechanicsVerifier.C",),
            notes=(
                f"With a constants sub-dictionary in activeTensionProperties, {key} is read from it, and from this "
                "block only when that one lacks it."
            ) if key != "TaScale" else (
                "Read from the file's top level first and from this block only when that lacks it."
            ),
            applicable_when=_EM_VERIFIER_APPLIES,
        )
        for key, default, description in (
            ("Tmax", "1.0", "Factor of the manufactured active tension Ta = Tmax*TaScale*Vm^2/(V0^2 + Vm^2)*(1 + gamma*(lambda - 1))."),
            ("V0", "1.0", "The Vm at which Vm^2/(V0^2 + Vm^2), the voltage factor of the manufactured active tension, is one half; the verifier stops unless it is above 0."),
            ("gamma", "1.0", "Weight of the stretch factor (1 + gamma*(lambda - 1)) of the manufactured active tension."),
            ("TaScale", "1e3", "Factor from the active-tension model's units to Pa in the manufactured active tension."),
        )
    ),
)

_DOMAIN = "src/electroModels/electroDomains/conductionSystemDomain/"
_GRAPH_READER = _DOMAIN + "conductionSystemDomain.C"
_GRAPH_TOPOLOGY = _DOMAIN + "conductionGraph.H"
_SOLVERS = "src/electroModels/conductionSystemModels/"
_COUPLERS = "src/electroModels/electroCouplers/pvjCoupler/"
_GRAPH_WRITER = "applications/utilities/1DgraphToFoam/1DgraphToFoam.C"

#: The graph dictionary ``conductionSystemDomain::readGraphFile`` opens as ``constant/<graphFile>``, named by
#: ``conductionSystemProperties``' ``<network>.graphFile`` (1DgraphToFoam writes ``purkinjeGraph``).
#: A graph tool's output, not a study's dictionary: a study selects a graph through graphFile and never edits
#: one, so the record-key validator does not address it; ``validation.case_diagnostics`` judges a case's
#: graph against these entries and the tree the C++ requires. The other keys 1DgraphToFoam writes
#: (``edges``, ``edgeLength``, ``pointFields`` and the rest) are its provenance, read by no solver.
PURKINJE_GRAPH_DOCUMENT = "purkinjeGraph"

PURKINJE_GRAPH_ENTRIES: Final[tuple[DictEntry, ...]] = (
    DictEntry(
        driver_path="conductionEdges", phases=frozenset({"anatomy"}), value_kind="scalar_list_list", required=True,
        description=(
            "The edges of the conduction tree, one (nodeA nodeB length conductance) entry each. Node indices "
            "count from 0, and the graph has one node more than the largest index. length is the edge length "
            "in metres: monodomain1DSolver couples the two nodes by sigma/length and gives each node half of "
            "every incident length as its control length, and the eikonal solvers take length over the "
            "conduction velocity as the edge's travel time. conductance is a dimensionless factor (0 blocks the "
            "edge; every native graph writes 1) that multiplies purkinjeConductivity (in S/m), and the product is the "
            "edge conductivity sigma of the cable equation, in S/m; restitutionEikonalSolver1D scales the "
            "edge's velocity by the square root of it over referenceConductance, and eikonalSolver1D ignores it."
        ),
        source_refs=(
            _GRAPH_TOPOLOGY, _GRAPH_READER, _SOLVERS + "monodomain1DSolver/monodomain1DSolver.C",
            _SOLVERS + "eikonalSolver1D/eikonalSolver1D.C",
            _SOLVERS + "restitutionEikonalSolver1D/restitutionEikonalSolver1D.C", _GRAPH_WRITER,
        ),
        constraints=(
            "Each entry is a list of four numbers, the first two whole.",
            "A tree: one edge fewer than nodes, and every node reached from node 0.",
            "A length above 0: monodomain1DSolver divides by it and the eikonal solvers sort on it.",
            "A conductance of 0 or more; 0 blocks the edge in monodomain1DSolver and restitutionEikonalSolver1D.",
        ),
    ),
    DictEntry(
        driver_path="points", phases=frozenset({"anatomy"}), value_kind="vector3_list", unit="m", required=True,
        description=(
            "Position [m] of every graph node, in node order. It goes to the network's VTK output and to the "
            "graph verifier; the solvers take edge lengths from conductionEdges, not from these positions."
        ),
        source_refs=(_GRAPH_READER, _GRAPH_WRITER),
        constraints=("One position per graph node.",),
    ),
    DictEntry(
        driver_path="rootNode", phases=frozenset({"anatomy"}), value_kind="integer", minimum=0, required=True,
        description=(
            "The network's root: the node rootStimulus drives, and where the eikonal solvers start the "
            "activation at the earliest rootStimulus start time. rootStimulus.node, when given, replaces it. "
            "monodomain1DSolver orders the tree from node 0 whatever the root."
        ),
        source_refs=(_GRAPH_READER, _GRAPH_TOPOLOGY, _SOLVERS + "eikonalSolver1D/eikonalSolver1D.C", _GRAPH_WRITER),
        constraints=("A node index of conductionEdges.",),
    ),
    DictEntry(
        driver_path="pvjNodes", phases=frozenset({"anatomy"}), value_kind="integer_list", required=True,
        description=(
            "The graph nodes coupled to the myocardium, one per Purkinje-ventricular junction (PVJ). A coupler "
            "reads the network's Vm or activation time at these nodes and, in bidirectional coupling, returns "
            "the junction current or the tissue's activation time to them. Any node may be one; 1DgraphToFoam "
            "takes the nodes marked terminal, else the endpoints other than the root."
        ),
        source_refs=(_GRAPH_READER, _COUPLERS + "reactionDiffusion/reactionDiffusionPvjCoupler.C", _GRAPH_WRITER),
        constraints=("Node indices of conductionEdges.", "One per pvjLocations entry, in the same order."),
    ),
    DictEntry(
        driver_path="pvjLocations", phases=frozenset({"anatomy"}), value_kind="vector3_list", unit="m",
        required=True,
        description=(
            "Position [m] of each PVJ in the myocardium mesh's coordinates, in pvjNodes order: pvjMapper "
            "couples the junction to the myocardium cells within pvjRadius of it. The C++ does not compare it "
            "with the points entry of the same node, and 1DgraphToFoam writes that position, so omniD warns of a "
            "location more than the coupling's pvjRadius from it."
        ),
        source_refs=(_GRAPH_READER, _COUPLERS + "pvjMapper.C", _GRAPH_WRITER),
        constraints=(
            "Within pvjRadius of the myocardium mesh's bounding box: a junction with no cell centre in its sphere "
            "is silently coupled to the nearest cell, however far.",
        ),
    ),
    DictEntry(
        driver_path="pvjResistances", phases=frozenset({"physics"}), value_kind="scalar_list", unit="Ω",
        description=(
            "Resistance [Ω] of each PVJ, in pvjNodes order, in place of the coupling's single rPvj: the junction "
            "current is (Vm of the network node - Vm of the junction tissue) / resistance, in A, which the tissue "
            "receives and, in a bidirectional coupling, the network node loses from its volume. "
            "With it, reactionDiffusionPvjCoupler never reads rPvj; eikonalMonodomainPvjCoupler still requires "
            "rPvj and then uses these. An empty list counts as absent."
        ),
        source_refs=(
            _GRAPH_TOPOLOGY, _DOMAIN + "conductionSystemDomain.H",
            _COUPLERS + "reactionDiffusion/reactionDiffusionPvjCoupler.C",
            _COUPLERS + "eikonalMonodomain/eikonalMonodomainPvjCoupler.C",
        ),
        constraints=(
            "One per pvjNodes entry where a coupler reads them: the implicit scheme stops on any other length, "
            "and the explicit couplers read past the end of a shorter list.",
            "Each above 0: a junction current is divided by its resistance.",
        ),
    ),
)
