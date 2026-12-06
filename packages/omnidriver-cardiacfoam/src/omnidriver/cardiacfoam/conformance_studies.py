"""How ``omnidriver check`` exercises each cardiacFOAM record briefly against the real binary: a
short run, a patch, a sweep, and for ``niederer2011`` the quantity C13 and C14 compare."""
from __future__ import annotations

from pathlib import Path

from omnidriver.cardiacfoam.activation_probes import ACTIVATION_PROBES_FORMAT
from omnidriver.cardiacfoam.ionic_catalog_verification import catalogue_probe
from omnidriver.core.conformance_study import ConformanceStudy, QuantityTarget, RankEvidence

#: The benchmark C13 and C14 compare against, found under ``--benchmarks``.
REFERENCE = Path("niederer2011.json")

#: The reference frame has its origin at P1, the stimulus corner, with a along the 20 mm fibre edge,
#: b along the 7 mm edge and c along the 3 mm edge, so x = a, y = c, z = 7 - b (mm) in cardiacFOAM's
#: frame. Native probe -> (its configured location in cardiacFOAM's frame, m; the reference label;
#: that label's reference coordinates, mm). ``system/Niedererpoints`` is the drift gate.
PROBES = {
    "0": ((0.0, 0.0, 0.007), "P1", (0, 0, 0)),
    "1": ((0.0, 0.0, 0.0), "P2", (0, 7, 0)),
    "2": ((0.019999, 0.0, 0.007), "P3", (20, 0, 0)),
    "3": ((0.019999, 0.0, 0.0), "P4", (20, 7, 0)),
    "4": ((0.0, 0.003, 0.007), "P5", (0, 0, 3)),
    "5": ((0.0, 0.003, 0.0), "P6", (0, 7, 3)),
    "6": ((0.019999, 0.003, 0.007), "P7", (20, 0, 3)),
    "7": ((0.019999, 0.003, 0.0), "P8", (20, 7, 3)),
    "8": ((0.01, 0.0015, 0.0035), "P9", (10, 3.5, 1.5)),
}

_CABLE_CONDUCTIVITY = {
    "value": [2.3, 0.0, 0.0, 2.3, 0.0, 2.3],
    "dimensions": [-1, -3, 3, 0, 0, 2, 0],
}
_COMMANDS = ("blockMesh", "cardiacFoam")
_PARALLEL = ("decomposePar", "reconstructPar", "mpirun")

_PURKINJE_COUPLING = "constant/electroProperties:monodomainSolverCoeffs.domainCouplings.purkinjeToMyocardium"


def _purkinje_restitution_2d_study(end_time: float, r_pvj: float) -> ConformanceStudy:
    """The variant's native run (2.45 s, 0.9 s, 0.32 s) cut to ``end_time``; ``r_pvj`` is its native junction resistance."""
    return ConformanceStudy(
        requires=_COMMANDS,
        base_study={"system/controlDict:endTime": end_time},
        # The variant's `electroProperties` is an overlay the checks that read the native folder never
        # see, so the patch and its sibling sit in documents the folder holds.
        patch=("system/blockMeshDict:hex_cell_counts", [75, 75, 1]),
        untouched=("system/fvSchemes", ("gradSchemes", "default")),
        sweep_name=f"{_PURKINJE_COUPLING}.rPvj",
        sweep_values=(r_pvj, 2 * r_pvj),
        unknown_name=f"{_PURKINJE_COUPLING}.rPv",
    )


def _idealized_heart_study(sweep_name: str, sweep_values: tuple) -> ConformanceStudy:
    """Two written steps of the idealized heart (native 40 ms and 0.7 s; eikonal solves its one steady problem
    regardless). The ``heartMesh`` input resolves only once ``prepareHeartMesh`` has written it."""
    return ConformanceStudy(
        requires=("setExprFields", "cardiacFoam"),
        base_study={"system/controlDict:endTime": 0.0004, "system/controlDict:writeInterval": 0.0002},
        # The variant's `electroProperties` is an overlay, so the patch and its sibling sit in documents the folder holds.
        patch=("system/controlDict:writePrecision", 8),
        untouched=("system/fvSchemes", ("gradSchemes", "default")),
        sweep_name=sweep_name,
        sweep_values=sweep_values,
        unknown_name="system/controlDict:writePrecisio",
    )


# One study per record, each cut short so a real run takes seconds.
STUDIES: dict[str, ConformanceStudy] = {
    "manufacturedEikonalShell": ConformanceStudy(
        # Hex route at numberCells 8, the coarsest of the case's own ladder.
        requires=("blockMesh", "checkMesh", "setManufacturedFields", "cardiacFoam"),
        base_study={"mesh": "hex", "numberCells": 8},
        # A catalogued boolean the native case sets `true`.
        patch=("constant/electroProperties:eikonalSolverCoeffs.useGraphPrePopulation", False),
        untouched=("constant/electroProperties", ("eikonalSolverCoeffs", "eikonalAdvectionDiffusionApproach")),
        sweep_name="numberCells",
        sweep_values=(8, 12),
        unknown_name="constant/electroProperties:eikonalSolverCoeffs.useGraphPrePopulatio",
    ),
    "manufacturedEikonalECG": ConformanceStudy(
        # Coarsest study resolution (numberCells 10); a real run takes ~13 s.
        requires=_COMMANDS,
        base_study={"numberCells": 10},
        # A catalogued boolean key the native case sets `false` by default.
        patch=("constant/electroProperties:eikonalSolverCoeffs.verificationModel.writeErrorField", True),
        untouched=("constant/electroProperties", ("eikonalSolverCoeffs", "eikonalAdvectionDiffusionApproach")),
        sweep_name="numberCells",
        sweep_values=(10, 20),
        unknown_name="constant/electroProperties:eikonalSolverCoeffs.verificationModel.writeErrorFiel",
    ),
    "singleCell": ConformanceStudy(
        # endTime 0.05 s, not the native 2 s (2e6 steps, ~25 s per real run).
        requires=(*_COMMANDS, "listCellModelsVariables"),
        probes={"ionic_catalogue_matches_built_solver": catalogue_probe},
        base_study={"system/controlDict:endTime": 0.05},
        patch=("constant/electroProperties:singleCellSolverCoeffs.tissue", "epicardialCells"),
        untouched=("constant/electroProperties", ("singleCellSolverCoeffs", "ionicModel")),
        sweep_name="ionicModel",
        # Not BuenoOrovio: the native case's activeTensionModel LandNiedererTWorld needs a Cai
        # signal BuenoOrovio does not supply, fatal at solve time. TNNP and TWorld both supply it.
        sweep_values=("TNNP", "TWorld"),
        unknown_name="constant/electroProperties:singleCellSolverCoeffs.tissu",
    ),
    "restitutionCurves": ConformanceStudy(
        # Coarsest mesh the native blockMeshDict documents (40x6x14); a real run takes seconds.
        requires=_COMMANDS,
        base_study={"blockMeshResolution": [40, 6, 14]},
        patch=("constant/electroProperties:singleCellSolverCoeffs.tissue", "endocardialCells"),
        untouched=("constant/electroProperties", ("singleCellSolverCoeffs", "ionicModel")),
        # The two coarsest resolutions the native blockMeshDict documents.
        sweep_name="blockMeshResolution",
        sweep_values=([40, 6, 14], [100, 15, 35]),
        unknown_name="constant/electroProperties:singleCellSolverCoeffs.tissu",
    ),
    "manufacturedBidomain": ConformanceStudy(
        # Hex route, 1D at numberCells 10; a real run takes well under a second.
        requires=_COMMANDS,
        base_study={"mesh": "hex", "dimension": "1D", "numberCells": 10},
        # A scalar manufacturedFDABidomainVerifier reads with no default (native 0).
        patch=("constant/electroProperties:bidomainSolverCoeffs.phiEReferenceValue", 0.001),
        untouched=("constant/electroProperties", ("bidomainSolverCoeffs", "verificationModel", "type")),
        sweep_name="numberCells",
        sweep_values=(10, 20),
        unknown_name="constant/electroProperties:bidomainSolverCoeffs.verificationModel.q",
    ),
    "manufacturedBidomainShell": ConformanceStudy(
        # Hex route at numberCells 8, the coarsest of the case's own ladder, to the Allrun's 0.2 s.
        requires=("blockMesh", "checkMesh", "setManufacturedFields", "cardiacFoam"),
        base_study={"mesh": "hex", "numberCells": 8},
        # The ODESolver's step cap (native 1e9), which a run this short never reaches.
        patch=("constant/electroProperties:bidomainSolverCoeffs.maxSteps", 100000000),
        untouched=("constant/electroProperties", ("bidomainSolverCoeffs", "ionicModel")),
        sweep_name="numberCells",
        sweep_values=(8, 12),
        unknown_name="constant/electroProperties:bidomainSolverCoeffs.maxStep",
    ),
    "manufacturedLeadFieldECG": ConformanceStudy(
        # Hex route at numberCells 10, two steps, as the case's studies run it.
        requires=(
            "blockMesh", "checkMesh", "topoSet", "setTorsoOrganConductivityField", "buildLeadFields", "cardiacFoam",
        ),
        base_study={"mesh": "hex", "numberCells": 10, "system/controlDict:endTime": 0.02, "system/controlDict:writeInterval": 0.02},
        # The ODESolver's step cap (native 1e9), which a run this short never reaches.
        patch=("constant/electroProperties:monodomainSolverCoeffs.maxSteps", 100000000),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="numberCells",
        sweep_values=(10, 20),
        unknown_name="constant/electroProperties:torso.conductivityFeld",
    ),
    "manufacturedLeadFieldECGShell": ConformanceStudy(
        # Hex route at numberCells 8, the case's one step.
        requires=("blockMesh", "checkMesh", "setManufacturedFields", "buildLeadFields", "cardiacFoam"),
        base_study={"mesh": "hex", "numberCells": 8},
        patch=("constant/electroProperties:bidomainSolverCoeffs.maxSteps", 100000000),
        untouched=("constant/electroProperties", ("bidomainSolverCoeffs", "ionicModel")),
        sweep_name="numberCells",
        sweep_values=(8, 12),
        unknown_name="constant/electroProperties:torso.cellZone",
    ),
    "manufacturedBathBidomainShell": ConformanceStudy(
        # Hex route at numberCells 8, the coarsest of the case's own ladder, to the Allrun's 0.2 s.
        requires=("blockMesh", "checkMesh", "setManufacturedFields", "cardiacFoam"),
        base_study={"mesh": "hex", "numberCells": 8},
        patch=("constant/electroProperties:bidomainSolverCoeffs.maxSteps", 100000000),
        untouched=("constant/electroProperties", ("bidomainSolverCoeffs", "ionicModel")),
        sweep_name="numberCells",
        sweep_values=(8, 12),
        unknown_name="constant/electroProperties:bidomainSolverCoeffs.maxStep",
    ),
    "manufacturedBathBidomain": ConformanceStudy(
        # Hex route, 1D N=10, endTime 0.02 at the native Allrun's step for N=10 (3 steps); a real run takes about a second.
        requires=(
            "blockMesh", "checkMesh", "topoSet", "setTorsoOrganConductivityField", "cardiacFoam",
            "bathBidomainInterfaceMetrics",
        ),
        base_study={
            "dimension": "1D", "numberCells": 10, "system/controlDict:endTime": 0.02,
            "system/controlDict:deltaT": 0.02 / 3, "system/controlDict:writeInterval": 0.02,
        },
        # A catalogued scalar the bath verifier reads (native 0.01).
        patch=("constant/electroProperties:bidomainSolverCoeffs.verificationModel.alpha", 0.02),
        untouched=("constant/electroProperties", ("bidomainSolverCoeffs", "verificationModel", "k")),
        sweep_name="numberCells",
        sweep_values=(10, 20),
        unknown_name="constant/electroProperties:bidomainSolverCoeffs.bathPredictorCorector",
    ),
    "manufacturedMonodomainShell": ConformanceStudy(
        # Hex route at numberCells 8, the coarsest of the case's own ladder, to the Allrun's 0.2 s.
        requires=("blockMesh", "checkMesh", "setManufacturedFields", "cardiacFoam"),
        base_study={"mesh": "hex", "numberCells": 8},
        patch=("constant/electroProperties:monodomainSolverCoeffs.maxSteps", 100000000),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="numberCells",
        sweep_values=(8, 12),
        unknown_name="constant/electroProperties:monodomainSolverCoeffs.maxStep",
    ),
    "manufacturedMonodomainPseudoECG": ConformanceStudy(
        # Hex route, 3D at numberCells 5 (~4 s real run). 3D, unlike the other manufactured targets:
        # the native default verifier manufacturedAnisotropicMonodomainVerifier is FatalError at any
        # other dimension unless verificationModel.type/anisotropic change too.
        requires=_COMMANDS,
        base_study={"mesh": "hex", "dimension": "3D", "numberCells": 5},
        patch=("constant/electroProperties:ecgDomains.ECG.verificationModel.referenceQuadratureOrder", 48),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="numberCells",
        sweep_values=(5, 10),
        unknown_name="constant/electroProperties:ecgDomains.ECG.verificationModel.referenceQuadratureOrde",
    ),
    "cable1DRestitution": ConformanceStudy(
        # dx 1 mm and the smallest legal s1s2SpatialProtocol, so endTime is 1.5 ms. writeInterval is
        # pinned below endTime: ``predict_data_artifacts`` requires one elapsed monodomainSolver
        # field write, which the native 4.25 s never reaches.
        requires=_COMMANDS,
        base_study={
            "dx": 0.001,
            "system/controlDict:writeInterval": 0.0005,
            "constant/electroProperties:monodomainSolverCoeffs.conductivity": _CABLE_CONDUCTIVITY,
            "s1s2SpatialProtocol": {
                "n_s1": 1, "n_s2": 1, "end_time_buffer_s": 0.0005,
                "requested_di90_ms": 0.0, "reference_repolarization90_s": 0.001,
            },
        },
        patch=("constant/electroProperties:monodomainSolverCoeffs.tissue", "endocardialCells"),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="dx",
        sweep_values=(0.001, 0.0005),
        unknown_name="constant/electroProperties:monodomainSolverCoeffs.conductivit",
    ),
    "cable1DCVConvergence": ConformanceStudy(
        # Mesh + solve only; endTime/writeInterval pinned short as for cable1DRestitution.
        requires=_COMMANDS,
        base_study={
            "dx": 0.001,
            "system/controlDict:endTime": 0.0015,
            "system/controlDict:writeInterval": 0.0005,
            "constant/electroProperties:monodomainSolverCoeffs.conductivity": _CABLE_CONDUCTIVITY,
            "constant/electroProperties:monodomainSolverCoeffs.externalStimulus.stimulusStartTimeList": [0.0],
            "constant/electroProperties:monodomainSolverCoeffs.externalStimulus.stimulusLocationMinList": [[0.0, 0.0, 0.0]],
            "constant/electroProperties:monodomainSolverCoeffs.externalStimulus.stimulusLocationMaxList": [[2e-3, 2e-4, 2e-4]],
            "constant/electroProperties:monodomainSolverCoeffs.externalStimulus.stimulusDurationList": [4e-3],
            "constant/electroProperties:monodomainSolverCoeffs.externalStimulus.stimulusIntensityList": [50000.0],
        },
        patch=("constant/electroProperties:monodomainSolverCoeffs.tissue", "endocardialCells"),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="dx",
        sweep_values=(0.001, 0.0005),
        unknown_name="constant/electroProperties:monodomainSolverCoeffs.conductivit",
    ),
    "manufacturedMonodomain1D3D": ConformanceStudy(
        # Coarsest coupledConvergence point, not the native N=20 (~13 s per run).
        requires=_COMMANDS,
        base_study={
            "numberCells": 10,
            "graphFile": "purkinjeGraph.nodes011",
            "system/controlDict:deltaT": 0.008971136,
        },
        # A catalogued scalar the coupling reads (native default 1.0).
        patch=("constant/electroProperties:monodomainSolverCoeffs.domainCouplings.couplingA.rPvj", 2.0),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="graphFile",
        sweep_values=("purkinjeGraph.nodes011", "purkinjeGraph.nodes021"),
        unknown_name="constant/electroProperties:monodomainSolverCoeffs.domainCouplings.couplingA.rPv",
    ),
    "manufacturedMonodomain1D3DShell": ConformanceStudy(
        # The regression's mesh (numberCells 10) for three steps.
        requires=("gmsh", "gmshToFoam", "checkMesh", "setManufacturedFields", "cardiacFoam"),
        base_study={"numberCells": 10, "endTime": 0.02},
        # A catalogued scalar the coupling reads (native 1.0).
        patch=("constant/electroProperties:monodomainSolverCoeffs.domainCouplings.couplingA.rPvj", 2.0),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="numberCells",
        sweep_values=(10, 12),
        unknown_name="constant/electroProperties:monodomainSolverCoeffs.domainCouplings.couplingA.rPv",
    ),
    "manufacturedEikonal1D3DSphere": ConformanceStudy(
        # seedProfile exact: the verifier holds the ball, so the run needs no graph. Two coarse meshes (about 15k and
        # 35k tetrahedra).
        requires=("gmsh", "gmshToFoam", "checkMesh", "setManufacturedFields", "cardiacFoam"),
        base_study={"seedProfile": "exact", "numberCells": 6},
        # A catalogued boolean the native case sets `true`.
        patch=("constant/electroProperties:eikonalSolverCoeffs.useGraphPrePopulation", False),
        untouched=("constant/electroProperties", ("eikonalSolverCoeffs", "sealedHeartBoundary")),
        sweep_name="numberCells",
        sweep_values=(6, 8),
        unknown_name="constant/electroProperties:eikonalSolverCoeffs.useGraphPrePopulatio",
    ),
    "cable1DEikonalCV": ConformanceStudy(
        # A quarter of the native 400 cells; the whole run takes a few seconds.
        requires=_COMMANDS,
        base_study={"dx": 0.0002},
        # A catalogued boolean the native case sets `false`.
        patch=("constant/electroProperties:eikonalSolverCoeffs.sealedHeartBoundary", True),
        untouched=("constant/electroProperties", ("eikonalSolverCoeffs", "eikonalAdvectionDiffusionApproach")),
        sweep_name="dx",
        sweep_values=(0.0002, 0.0001),
        unknown_name="constant/electroProperties:eikonalSolverCoeffs.c",
    ),
    "ionicHeterogeneity": ConformanceStudy(
        # The utility is meshless and takes about a second at the native 101 samples. It exits 1
        # when a transition band is too thin to keep adjacent waveforms smooth (0.08 and below).
        requires=("ionicHeterogeneityProbe",),
        base_study={},
        patch=("constant/electroProperties:singleCellSolverCoeffs.ionicHeterogeneity.transitionWidth", 0.12),
        untouched=("constant/electroProperties", ("singleCellSolverCoeffs", "ionicModel")),
        sweep_name="constant/electroProperties:singleCellSolverCoeffs.ionicHeterogeneity.transitionWidth",
        sweep_values=(0.1, 0.12),
        unknown_name="constant/electroProperties:singleCellSolverCoeffs.ionicHeterogeneity.transitionWidt",
    ),
    "rotorInstability": ConformanceStudy(
        # The native run is 4 s; 0.02 s is one write and takes about ten seconds.
        requires=_COMMANDS + ("postProcess",),
        base_study={"system/controlDict:endTime": 0.02},
        patch=("constant/electroProperties:monodomainSolverCoeffs.tissue", "endocardialCells"),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="system/controlDict:deltaT",
        sweep_values=(5e-05, 1e-04),
        unknown_name="constant/electroProperties:monodomainSolverCoeffs.tissu",
    ),
    "purkinjeRestitution2DAntegrade": _purkinje_restitution_2d_study(0.1, 5000.0),
    "purkinjeRestitution2DRetrograde": _purkinje_restitution_2d_study(0.1, 5000.0),
    "purkinjeRestitution2DMonodomain": _purkinje_restitution_2d_study(0.05, 10000.0),
    "niederer2011Bidomain": ConformanceStudy(
        # The regression's mesh and end time (-dx 5e-4 -endTime 0.015).
        requires=_COMMANDS + ("postProcess",),
        base_study={"dx": 0.0005, "endTime": 0.015},
        patch=("constant/electroProperties:bidomainSolverCoeffs.tissue", "endocardialCells"),
        untouched=("constant/electroProperties", ("bidomainSolverCoeffs", "ionicModel")),
        sweep_name="dx",
        sweep_values=(0.0005, 0.001),
        unknown_name="constant/electroProperties:bidomainSolverCoeffs.tissu",
    ),
    "niederer2011Eikonal": ConformanceStudy(
        # The coarsest slab (1 mm: 20 x 3 x 7 cells) with the rotated fibres, cut to 100 outer iterations: a
        # check of the mechanism, not of the solution. The native cap of 8000 takes about a minute at this mesh.
        requires=_COMMANDS + ("setExprFields", "postProcess"),
        base_study={"dx": 0.001, "fibres": "rotated", "iterations": 100},
        # A catalogued boolean the native case sets `true`.
        patch=("constant/electroProperties:eikonalSolverCoeffs.sealedHeartBoundary", False),
        untouched=("constant/electroProperties", ("eikonalSolverCoeffs", "eikonalAdvectionDiffusionApproach")),
        sweep_name="dx",
        sweep_values=(0.001, 0.0005),
        unknown_name="constant/electroProperties:eikonalSolverCoeffs.sealedHeartBoundar",
    ),
    "niederer2011": ConformanceStudy(
        # Hex route at the coarsest cartesianConvergence dx (0.5 mm); a few seconds. The quantity
        # runs to 0.15 s so all nine probes activate (P8 at 0.143 s); a decomposed solve differs
        # from the serial one only at the solver tolerance, and probes are written at
        # writePrecision 6, so the parallel tolerance requires equal written values.
        requires=_COMMANDS + _PARALLEL,
        base_study={"mesh": "hex", "dx": 0.0005, "system/controlDict:endTime": 0.015},
        patch=("constant/electroProperties:monodomainSolverCoeffs.tissue", "endocardialCells"),
        untouched=("constant/electroProperties", ("monodomainSolverCoeffs", "ionicModel")),
        sweep_name="dx",
        sweep_values=(0.0005, 0.001),
        unknown_name="constant/electroProperties:monodomainSolverCoeffs.tissu",
        quantity=QuantityTarget(
            artifact_format=ACTIVATION_PROBES_FORMAT, reference=REFERENCE,
            pairs={label: probe for probe, (_, label, _) in PROBES.items()},
            at={probe: at for probe, (at, _, _) in PROBES.items()},
            at_unit="m", max_sampling_offset=0.0,
            study={"dx": 0.0005, "system/controlDict:endTime": 0.15},
            sweep_values=(0.0005, 0.001), tolerance=5.0, tolerance_unit="ms", parallel_tolerance=1e-9, parallel_tolerance_unit="s",
            parallel_study={"system/decomposeParDict:numberOfSubdomains": 2},
            # The solver's banner names its rank count, and decomposePar leaves one directory per rank.
            rank_evidence=RankEvidence(log_pattern=r"nProcs\s*:\s*(\d+)", paths="processor*"),
        ),
        # The serial solve of the quantity's run takes about six minutes.
        timeout_s=1500.0,
    ),
    "electroHeartMonodomain": _idealized_heart_study("purkinjeTree", ("human", "pig")),
    "electroHeartEikonal": _idealized_heart_study("purkinjeTree", ("human", "pig")),
    "electroHeartHybrid": _idealized_heart_study("purkinjeTree", ("human", "pig")),
    "ionicPathologyIschemia": _idealized_heart_study(f"{_PURKINJE_COUPLING}.rPvj", (1000.0, 2000.0)),
    "ionicPathologyBrugada": _idealized_heart_study(f"{_PURKINJE_COUPLING}.rPvj", (1000.0, 2000.0)),
    "idealizedTorso": ConformanceStudy(
        # Two written steps (native 0.6 s); buildLeadFields solves one passive problem per electrode on 299,482 cells.
        requires=("checkMesh", "buildLeadFields", "cardiacFoam", "postProcess"),
        base_study={"endTime": 0.0004, "system/controlDict:writeInterval": 0.0002},
        patch=("system/controlDict:writePrecision", 10),
        untouched=("system/fvSchemes", ("ddtSchemes", "default")),
        sweep_name="laplacian",
        sweep_values=("corrected", "bounded"),
        unknown_name="system/controlDict:writePrecisio",
        timeout_s=3600.0,
    ),
}
