"""The C++ scan on verbatim snippets of the native trees, each named by its
file; ``omnidriver scan`` and ``omnidriver check`` run against the whole trees."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path, PurePosixPath

import pytest

from omnidriver.core.contracts.dictionary import DictEntry
from omnidriver.core.contracts.dictionary_catalog import DictionaryCatalog
from omnidriver.openfoam.dict_keys_scanner import cached_scan, catalog_report, scan_source, source_digest
from omnidriver.openfoam.record_key_validation import scanned_key

# cond2cardiacFOAM applications/utilities/setPurkinjeSlab/setPurkinjeSlab.C: main, up to its two reads.
SET_PURKINJE_SLAB = '''#include "fvCFD.H"
#include "coordinatesConvention.H"

int main(int argc, char *argv[])
{
    argList::addNote
    (
        "native OpenFOAM utility to define a sub-endocardial Purkinje Slab layer "
        "and scale the conductivity tensor (Conductivity) within it."
    );

    #include "setRootCase.H"
    #include "createTime.H"
    #include "createMesh.H"

    Info<< "Reading system/setPurkinjeSlabDict\\n" << endl;

    IOdictionary slabDict
    (
        IOobject
        (
            "setPurkinjeSlabDict",
            runTime.system(),
            mesh,
            IOobject::MUST_READ,
            IOobject::NO_WRITE
        )
    );

    IOdictionary conventionDict
    (
        IOobject
        (
            "coordinatesConventionDict", runTime.system(), mesh,
            IOobject::MUST_READ, IOobject::NO_WRITE
        )
    );
    const Foam::TransmuralConvention transmuralConvention =
        Foam::readTransmuralConvention(conventionDict);
    const Foam::CoordinatesConvention coordinatesConvention =
        Foam::readCoordinatesConvention(conventionDict);
    const word& transmuralFieldName = coordinatesConvention.transmuralField;

    const scalar thickness = slabDict.getOrDefault<scalar>("thickness", 0.1);
    const scalar multiplier = slabDict.getOrDefault<scalar>("multiplier", 3.0);
}
'''

# cond2cardiacFOAM src/coordinatesConvention/coordinatesConvention.H: readCoordinatesConvention.
READ_COORDINATES_CONVENTION = '''inline CoordinatesConvention readCoordinatesConvention
(
    const dictionary& conventionDict
)
{
    const dictionary& coordinates =
        conventionDict.subOrEmptyDict("coordinates");

    return CoordinatesConvention
    {
        coordinates.getOrDefault<word>
        (
            "transmuralField", defaultTransmuralField()
        ),
        coordinates.getOrDefault<word>
        (
            "intraventricularField", defaultIntraventricularField()
        ),
        coordinates.getOrDefault<word>
        (
            "longitudinalField", defaultLongitudinalField()
        )
    };
}
'''

# cardiacFOAM src/genericWriter/stimulusIO.C: its head and singleCellStimulusDict
# (the licence block shortened to its first lines, still a block comment).
STIMULUS_IO = '''/*---------------------------------------------------------------------------*\\
License
    This file is part of cardiacFoam.
\\*---------------------------------------------------------------------------*/

#include "stimulusIO.H"
#include "IOstreams.H"
#include "dimensionedScalar.H"
#include <cmath>

namespace Foam
{
namespace
{
const dictionary* singleCellStimulusDict(const dictionary& dict)
{
    if (!dict.found("singleCellStimulus"))
    {
        return nullptr;
    }

    return &dict.subDict("singleCellStimulus");
}
}
}
'''

# cardiacFOAM src/genericWriter/conductivityFieldIO.C: readConductivityField, to its first read.
READ_CONDUCTIVITY_FIELD = '''tmp<volTensorField> readConductivityField
(
    const fvMesh& solverMesh,
    const fvMesh& supportMesh,
    const fvMeshSubset* meshSubsetPtr,
    const dictionary& coefficients,
    const conductivityFieldSpec& spec
)
{
    word source("uniform");

    if (coefficients.found("conductivitySource"))
    {
        source = word(coefficients.lookup("conductivitySource"));
    }
    else
    {
        WarningInFunction
            << "No conductivitySource specified in " << coefficients.name()
            << "; using the legacy default 'uniform'. Add either "
            << "'conductivitySource uniform;' or 'conductivitySource field;'."
            << endl;
    }
}
'''

# cond2cardiacFOAM applications/utilities/generatePurkinjeTree/generatePurkinjeTree.C: main's treeDict and
# two reads of readVentParams.
READ_VENT_PARAMS = '''int main(int argc, char *argv[])
{
    IOdictionary treeDict
    (
        IOobject
        (
            "generatePurkinjeTreeDict", runTime.system(), mesh,
            IOobject::MUST_READ, IOobject::NO_WRITE
        )
    );
    auto readVentParams = [&](const word& ventKey)
    {
        const dictionary& vd = treeDict.subDict(ventKey);
        VentParams p{};
        p.seed        = vd.get<point>("seed");

        if (!vd.found("terminalCount"))
        {
            FatalErrorInFunction
                << "terminalSelectionModel weightedField requires "
                << "terminalCount in " << ventKey << "."
                << exit(FatalError);
        }
        p.terminalCount = vd.get<label>("terminalCount");
    };
}
'''

# cardiacFOAM src/ionicModels/ionicModel/configuredBatchedIonicModel.H:
# configureIonicHeterogeneity, in its class body.
CONFIGURE_HETEROGENEITY = '''class configuredBatchedIonicModel
{
public:

    virtual void configureIonicHeterogeneity
    (
        const scalarField& transmuralDistance,
        const dictionary& heterogeneityDict
    ) override
    {
        const wordList tissues = supportedTissueTypes();
        const bool supportsEndoMCellEpi =
            tissues.found("endocardialCells")
         && tissues.found("mCells")
         && tissues.found("epicardialCells");
    }
};
'''


# cond2cardiacFOAM src/coordinatesConvention/coordinatesConvention.H: readTransmuralConvention.
READ_TRANSMURAL_CONVENTION = '''inline TransmuralConvention readTransmuralConvention
(
    const dictionary& conventionDict
)
{
    const dictionary& transmural = conventionDict.subDict("transmural");

    return TransmuralConvention
    {
        transmural.get<scalar>("endocardium"),
        transmural.get<scalar>("epicardium")
    };
}
'''


# cardiacFOAM (feat/heart-in-bath) src/electroModels/electroDomains/extracellularPotentialDomain/
# extracellularPotentialDomain.C: the constructor, to the check of the interpolation scheme.
EXTRACELLULAR_CONSTRUCTOR = '''extracellularPotentialDomain::extracellularPotentialDomain
(
    const fvMesh& baseMesh,
    myocardiumDomainInterface& heartDomain,
    const dictionary& dict
)
:
    baseMesh_(baseMesh),
    heartDomain_(heartDomain),
    sigmaTotalPtr_(),
    sigmaIglobalPtr_(),
    sigmaExtracellularfPtr_(),
    interfaceConductivityInterpolation_
    (
        dict.lookupOrDefault<word>
        (
            "interfaceConductivityInterpolation",
            "distanceWeightedHarmonic"
        )
    ),
    phiEPtr_(),
    VmGlobalPtr_(),
    heartCellToBaseCell_(),
    phiEReferencePoint_
    (
        dict.found("phiERefPoint")
      ? dict.get<point>("phiERefPoint")
      : point::zero
    ),
    phiEReferenceValue_(dict.lookupOrDefault<scalar>("phiEReferenceValue", 0.0)),
    hasPhiEReferencePoint_(dict.found("phiERefPoint")),
    bathCellZoneNames_(dict.lookup("bathCellZones")),
    bathConductivityFieldName_
    (
        dict.lookupOrDefault<word>
        (
            "bathConductivityField",
            "bodyAndOrgansConductivity"
        )
    ),
    surfaceCurrentPatchNames_(),
    surfaceCurrentPatchValues_(),
    hasDirichletPatch_(false),
    nNonOrthogonalCorrectors_
    (
        resolveNonOrthogonalCorrectors(baseMesh)
    ),
    sealedHeartBoundary_
    (
        dict.parent().get<Switch>("sealedHeartBoundary")
    )
{
    if
    (
        interfaceConductivityInterpolation_ != "unweightedHarmonic"
     && interfaceConductivityInterpolation_ != "distanceWeightedHarmonic"
     && interfaceConductivityInterpolation_ != "conormalHarmonic"
    )
    {
        FatalErrorInFunction
            << "Unknown interfaceConductivityInterpolation '"
            << interfaceConductivityInterpolation_ << "'. Valid values are "
            << "unweightedHarmonic, distanceWeightedHarmonic and "
            << "conormalHarmonic."
            << exit(FatalError);
    }
}
'''

# cardiacFOAM src/ionicModels/ionicModel/ionicHeterogeneityOrchestrator.C: configureRegionHeterogeneity.
CONFIGURE_REGION_HETEROGENEITY = '''void Foam::ionicHeterogeneityOrchestrator::configureRegionHeterogeneity
(
    const ionicModel& model,
    const scalarField& transmuralDistance,
    const dictionary& heterogeneityDict,
    PtrList<scalarField>& heterogeneousConstants,
    PtrList<scalarField>* heterogeneousInitialStates
)
{
    const auto* statesPtr = model.ioStatesPtr();

    if (statesPtr && transmuralDistance.size() != statesPtr->size())
    {
        FatalErrorInFunction
            << "Transmural distance field has " << transmuralDistance.size()
            << " values, but " << model.type() << " was configured with "
            << statesPtr->size() << " integration points."
            << exit(FatalError);
    }

    if (!heterogeneityDict.found("mode"))
    {
        FatalErrorInFunction
            << "ionicHeterogeneity for ionic model " << model.type()
            << " has no 'mode' entry. 'mode' is required: namedRegions or "
            << "cellZoneRegions."
            << exit(FatalError);
    }

    const word mode(heterogeneityDict.lookup("mode"));

    if (mode == "namedRegions")
    {
        configureNamedRegionHeterogeneity
        (
            model, transmuralDistance, heterogeneityDict, heterogeneousConstants,
            heterogeneousInitialStates
        );
        return;
    }

    if (mode == "cellZoneRegions")
    {
        configureCellZoneRegionHeterogeneity
        (
            model, transmuralDistance, heterogeneityDict, heterogeneousConstants,
            heterogeneousInitialStates
        );
        return;
    }

    FatalErrorInFunction
        << "Unsupported " << model.type() << " ionicHeterogeneity mode '"
        << mode << "'. Supported modes: namedRegions, cellZoneRegions."
        << exit(FatalError);
}
'''

# cardiacFOAM src/ionicModels/ionicModel/ionicHeterogeneityOrchestrator.C:
# configureNamedRegionHeterogeneity, to the check of `smoothing`.
CONFIGURE_NAMED_REGIONS = '''void Foam::ionicHeterogeneityOrchestrator::configureNamedRegionHeterogeneity
(
    const ionicModel& model,
    const scalarField& fieldValues,
    const dictionary& heterogeneityDict,
    PtrList<scalarField>& heterogeneousConstants,
    PtrList<scalarField>* heterogeneousInitialStates
)
{
    if (!heterogeneityDict.found("transitionMode"))
    {
        FatalErrorInFunction
            << "ionicHeterogeneity mode namedRegions requires a "
            << "'transitionMode' entry for ionic model " << model.type()
            << ". Supported: blend, hard."
            << exit(FatalError);
    }

    const word transitionMode(heterogeneityDict.lookup("transitionMode"));

    if (transitionMode != "blend" && transitionMode != "hard")
    {
        FatalErrorInFunction
            << "Unsupported ionicHeterogeneity transitionMode '"
            << transitionMode << "' for mode namedRegions. Supported: "
            << "blend, hard."
            << exit(FatalError);
    }

    word smoothing;
    scalar transitionWidth = 0.0;

    if (transitionMode == "blend")
    {
        if (!heterogeneityDict.found("transitionWidth"))
        {
            FatalErrorInFunction
                << "ionicHeterogeneity mode namedRegions with "
                << "transitionMode blend requires a 'transitionWidth' "
                << "entry for ionic model " << model.type() << "."
                << exit(FatalError);
        }

        if (!heterogeneityDict.found("smoothing"))
        {
            FatalErrorInFunction
                << "ionicHeterogeneity mode namedRegions with "
                << "transitionMode blend requires a 'smoothing' entry "
                << "for ionic model " << model.type() << "."
                << exit(FatalError);
        }

        transitionWidth = heterogeneityDict.get<scalar>("transitionWidth");
        smoothing = word(heterogeneityDict.lookup("smoothing"));

        if (smoothing != "smoothstep")
        {
            FatalErrorInFunction
                << "Unsupported ionicHeterogeneity smoothing '" << smoothing
                << "' for mode namedRegions. Supported: smoothstep."
                << exit(FatalError);
        }
    }
}
'''

# cond2cardiacFOAM src/coordinatesConvention/coordinatesConvention.H: readCoordinateSystem.
READ_COORDINATE_SYSTEM = '''inline CoordinateSystem readCoordinateSystem
(
    const dictionary& conventionDict
)
{
    const word cs = conventionDict.get<word>("coordinateSystem");
    if (cs == "uvc") return CoordinateSystem::uvc;
    if (cs == "cobiveco") return CoordinateSystem::cobiveco;

    FatalErrorInFunction
        << "coordinateSystem must be 'uvc' or 'cobiveco'; got " << cs
        << exit(FatalError);

    return CoordinateSystem::uvc;
}
'''


# cond2cardiacFOAM applications/utilities/setCardiacConductivity/setCardiacConductivity.C: writeConductivity to its first
# conditional read, and the `small` constructor main applies to a field (the last two lines close the function).
WRITE_CONDUCTIVITY = '''#include "fvCFD.H"

namespace
{

void writeConductivity
(
    const Foam::word& fieldName,
    const Foam::dictionary& coefficients,
    const Foam::dimensionSet& conductivityDim,
    const Foam::volVectorField& fiber,
    const Foam::volVectorField* sheetPtr,
    const Foam::volVectorField* normalPtr
)
{
    using namespace Foam;

    const dimensionedScalar df
    (
        "df",
        conductivityDim,
        coefficients.get<scalar>("df")
    );

    fiber /= (mag(fiber) + dimensionedScalar("small", dimless, VSMALL));
}
}
'''

# cardiacFOAM src/electroModels/conductionSystemModels/eikonalSolver1D/eikonalSolver1D.H: the class head and its
# members, and eikonalSolver1D.C's constructor.
EIKONAL_SOLVER_1D = '''namespace Foam
{

class eikonalSolver1D
:
    public conductionSystemSolver
{
    dimensionedScalar purkinjeCV_;        //- conduction velocity [m/s]
    bool warnedRootStartTimes_;           //- extra rootStimulus entries already reported
};

eikonalSolver1D::eikonalSolver1D(const fvMesh&, const dictionary& solverCoeffs)
:
    purkinjeCV_("purkinjeCV", solverCoeffs),
    warnedRootStartTimes_(false)
{}
}
'''

# cardiacFOAM src/electroModels/core/verificationModels/electroVerificationModel.C: allocateFields, whose
# dimensioned constructor is made of constants.
DIMENSIONED_OF_CONSTANTS = r'''void electroVerificationModel::allocateFields
(
    const wordList& fieldNames,
    const fvMesh& mesh,
    const word& prefix,
    PtrList<volScalarField>& fields
)
{
    fields.setSize(fieldNames.size());
    forAll(fieldNames, i)
    {
        fields.set
        (
            i,
            new volScalarField
            (
                IOobject
                (
                    prefix + fieldNames[i],
                    mesh.time().timeName(),
                    mesh,
                    IOobject::NO_READ,
                    IOobject::NO_WRITE
                ),
                mesh,
                dimensioned<scalar>("zero", dimless, scalar(0)),
                "zeroGradient"
            )
        );
    }
}
'''

# cardiacFOAM src/electroModels/core: the class heads of electroModel.H and
# electrophysiologyModel/electrophysiologyModel.H (their members left out, so the braces are closed
# at once), and electrophysiologyModel.C's constructor, which includes the summary printer below.
ELECTROPHYSIOLOGY_MODEL = r'''namespace Foam
{

class electroModel
:
  public physicsModel,
  public IOdictionary,
  public electroStateProvider
{
};

class electrophysiologyModel
:
    public electroModel
{
};
}

Foam::electrophysiologyModel::electrophysiologyModel
(
    Time& runTime,
    const word& region
)
:
    // Pass the user-selected solver type (e.g. "monodomainSolver") to the
    // base class so it reads the correct <type>Coeffs sub-dictionary.
    electroModel(readSolverType(runTime, region), runTime, region),
    ionicModelPtr_(),
    verificationModelPtr_(),
    outFields_(),
    postProcessFields_()
{
    // Assemble MyocardiumDomain (FVM kernel + ionic model + optional
    // verification) or EikonalMyocardiumDomain. The builder reads the
    // solver type from the active Coeffs sub-dict name.
    electrophysicsSystemBuilder::configureMyocardiumDomain
    (
        domainSystem_,
        mesh(),
        electroProperties(),
        outFields_,
        wordList(),         // postProcessFieldNames (filled by verification)
        postProcessFields_,
        ionicModelPtr_,
        verificationModelPtr_,
        runTime.deltaTValue()
    );

    readRestartState();

    electrophysicsSystemBuilder::configureAdvanceScheme
    (
        domainSystem_,
        electroProperties()
    );

    electrophysicsSystemBuilder::configureBathPotentialDomain
    (
        domainSystem_,
        mesh(),
        electroProperties()
    );

    electrophysicsSystemBuilder::configureConductionDomains
    (
        domainSystem_,
        mesh(),
        electroProperties(),
        runTime.deltaTValue()
    );

    configureECGDomains();

#   include "printElectrophysiologySummary.H"
}

'''

# cardiacFOAM src/electroModels/core/electrophysiologyModel/printElectrophysiologySummary.H, whole.
PRINT_ELECTROPHYSIOLOGY_SUMMARY = r'''/*---------------------------------------------------------------------------*\
License
    This file is part of cardiacFoam.

    cardiacFoam is free software: you can redistribute it and/or modify it
    under the terms of the GNU General Public License as published by the
    Free Software Foundation, either version 3 of the License, or (at your
    option) any later version.

    cardiacFoam is distributed in the hope that it will be useful, but
    WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
    General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with cardiacFoam.  If not, see <http://www.gnu.org/licenses/>.

Description
    Code snippet to print a formatted summary of the electrophysiology solver
    configuration, including myocardium, conduction networks, and ECG domains.

Author
    Simao Nieto de Castro, UCD.
\*---------------------------------------------------------------------------*/

{
    const word myoSolver(this->lookupOrDefault<word>("myocardiumSolver", "none"));
    if (myoSolver != "none" && this->found(myoSolver + "Coeffs"))
    {
        const dictionary& coeffs = this->subDict(myoSolver + "Coeffs");

        const word advanceScheme(this->lookupOrDefault<word>("electrophysicsAdvanceScheme", "staggeredElectrophysicsAdvanceScheme"));

        const label meshDim = this->mesh().nGeometricD();
        string dimStr = Foam::name(meshDim) + "D";
        if (coeffs.found("conductionNetworkDomains"))
        {
            dimStr += "-1D";
        }

        string solverHeader = dimStr + " solver";
        string solverUnderline(solverHeader.size(), '-');

        Info<< nl
            << "=========================================================" << nl
            << "         _   _                                           " << nl
            << "        / \\_/ \\                                          " << nl
            << "        \\     /          Cardiac Electrophysiology       " << nl
            << "         \\   /                                           " << nl
            << "          \\_/                                            " << nl
            << "=========================================================" << nl
            << "  Advance Scheme      : " << advanceScheme << nl << nl
            << "  " << solverHeader << nl
            << "  " << solverUnderline << nl;

        // 1. Myocardium
        const word myoIonic = coeffs.lookupOrDefault<word>("ionicModel", "none");
        Info<< "  myocardium          : " << myoSolver << nl
            << "    Ionic Model       : " << myoIonic << nl;

        if (coeffs.found("ionicHeterogeneity"))
        {
            const dictionary& het = coeffs.subDict("ionicHeterogeneity");
            const word mode = het.lookupOrDefault<word>("mode", "none");
            Info<< "    Heterogeneity     : " << mode << nl;
        }
        else
        {
            const word tissue = coeffs.lookupOrDefault<word>("tissue", "none");
            if (tissue != "none")
            {
                Info<< "    Tissue Region     : " << tissue << nl;
            }
        }

        // 2. Conduction / Purkinje
        if (coeffs.found("conductionNetworkDomains"))
        {
            const dictionary& condDicts = coeffs.subDict("conductionNetworkDomains");
            forAllConstIters(condDicts, iter)
            {
                if (iter().isDict())
                {
                    const word condName = iter().keyword();
                    const dictionary& condDict = iter().dict();
                    const word condSolverWrapper = condDict.lookupOrDefault<word>("conductionSystemDomain", "none");

                    if (condSolverWrapper != "none" && condDict.found(condSolverWrapper + "Coeffs"))
                    {
                        const dictionary& condCoeffs = condDict.subDict(condSolverWrapper + "Coeffs");
                        const word innerSolver = condCoeffs.lookupOrDefault<word>("conductionSystemSolver", condSolverWrapper);
                        const word cIonic = condCoeffs.lookupOrDefault<word>("ionicModel", "none");

                        string padCond("  " + condName);
                        while(padCond.size() < 22) padCond += " ";

                        Info<< nl << padCond.c_str() << ": " << innerSolver << nl;
                        if (cIonic != "none")
                        {
                            Info<< "    Ionic Model       : " << cIonic << nl;
                        }

                        if (condCoeffs.found("ionicHeterogeneity"))
                        {
                            const dictionary& het = condCoeffs.subDict("ionicHeterogeneity");
                            const word mode = het.lookupOrDefault<word>("mode", "none");
                            Info<< "    Heterogeneity     : " << mode << nl;
                        }
                        else
                        {
                            const word cTissue = condCoeffs.lookupOrDefault<word>("tissue", "none");
                            if (cTissue != "none")
                            {
                                Info<< "    Tissue Region     : " << cTissue << nl;
                            }
                        }
                    }
                    else
                    {
                        string padCond("  " + condName);
                        while(padCond.size() < 22) padCond += " ";
                        Info<< nl << padCond.c_str() << ": " << condSolverWrapper << nl;
                    }
                }
            }
        }

        // 3. ECG Domains
        if (coeffs.found("ecgDomains"))
        {
            const dictionary& ecgDicts = coeffs.subDict("ecgDomains");
            forAllConstIters(ecgDicts, iter)
            {
                if (iter().isDict())
                {
                    const word ecgName = iter().keyword();
                    const dictionary& ecgDict = iter().dict();
                    const word ecgSolver = ecgDict.lookupOrDefault<word>("ecgSolver", "none");

                    string padEcg("  " + ecgName);
                    while(padEcg.size() < 22) padEcg += " ";

                    Info<< nl << padEcg.c_str() << ": " << ecgSolver << nl;

                    if (ecgDict.found("electrodePositions"))
                    {
                        const dictionary& leadsDict = ecgDict.subDict("electrodePositions");
                        wordList leads = leadsDict.toc();
                        Info<< "    Leads             : " << leads.size() << " leads" << nl;
                    }
                }
            }
        }

        Info<< "=========================================================" << nl << endl;
    }
}
'''

# cardiacFOAM src/electroModels/core/system/electrophysicsSystemBuilder.C: configureBathPotentialDomain, to its
# check of the myocardium solver, which runs only for torsoCoupling bath.
CONFIGURE_BATH_POTENTIAL_DOMAIN = '''void configureBathPotentialDomain
(
    electrophysicsSystem& system,
    const fvMesh&         mesh,
    const dictionary&     electroProperties
)
{
    system.clearPotentialDomain();

    if (torsoCoupling::read(electroProperties) != torsoCoupling::type::bath)
    {
        return;
    }

    const word solverType(electroProperties.get<word>("myocardiumSolver"));

    if (solverType != "bidomainSolver")
    {
        FatalIOErrorInFunction(electroProperties)
            << "torsoCoupling bath solves phiE of the heart and the torso "
            << "together, which needs myocardiumSolver bidomainSolver; "
            << "myocardiumSolver is '" << solverType << "'. Use torsoCoupling "
            << "leadField for a one-way torso ECG of a monodomainSolver heart."
            << exit(FatalIOError);
    }
}
'''

# cardiacFOAM src/activeTensionModels: the dictionary member of activeTensionModel.H, the class heads of
# batchedActiveTensionModel.H and LandNiedererBatched.H, and LandNiedererBatched.C's constructor, whose
# couplingSignal menu fails on any other value (the first lines of its body).
COUPLING_SIGNAL = '''namespace Foam
{

class activeTensionModel
{
protected:

    const dictionary& dict_;
    const label nIntegrationPoints_;
};

class batchedActiveTensionModel
:
    public activeTensionModel
{
protected:

    // Protected Data
};

class LandNiedererBatched
:
    public batchedActiveTensionModel
{
    LandNiedererBatched(const LandNiedererBatched&) = delete;
    void operator=(const LandNiedererBatched&) = delete;
};

LandNiedererBatched::LandNiedererBatched
(
    const dictionary& dict,
    const label num
)
:
    batchedActiveTensionModel(dict, num, NUM_STATES, NUM_ALGEBRAIC),
    CONSTANTS_(NUM_CONSTANTS, 0.0),
    prevLambda_(num, 1.0),
    lambdaRate_(num, 0.0),
    restartTa_(num, 0.0)
{
    const word requestedSignal = dict_.lookupOrDefault<word>("couplingSignal", "Cai");
    if (!(requestedSignal == "Cai" || requestedSignal == "cai"))
    {
        FatalErrorInFunction
            << "Unknown LandNiedererBatched 'couplingSignal' value: "
            << requestedSignal << nl << "Valid option is: Cai."
            << exit(FatalError);
    }
}
}
'''

# OpenFOAM-v2412 src/TurbulenceModels/compressible/EddyDiffusivity/EddyDiffusivity.C: correctNut, whose
# dimensioned constructor reads from the dictionary a member call returns.
EDDY_DIFFUSIVITY = r'''template<class BasicTurbulenceModel>
void Foam::EddyDiffusivity<BasicTurbulenceModel>::correctNut()
{
    // Read Prt if provided
    Prt_ = dimensionedScalar("Prt", dimless, 1.0, this->coeffDict());
    alphat_ = this->rho_*this->nut()/Prt_;
    alphat_.correctBoundaryConditions();
}
'''

# OpenFOAM-v2412 src/fvOptions/corrections/limitTurbulenceViscosity/limitTurbulenceViscosity.C: nu, whose
# dimensioned constructor reads from the dictionary a pointer holds.
LIMIT_TURBULENCE_VISCOSITY = r'''Foam::tmp<Foam::volScalarField> Foam::fv::limitTurbulenceViscosity::nu() const
{
    const auto* turbPtr =
        mesh_.cfindObject<turbulenceModel>(turbulenceModel::propertiesName);
    if (turbPtr)
    {
        return turbPtr->nu();
    }

    const auto* thermoPtr =
        mesh_.cfindObject<fluidThermo>(fluidThermo::dictName);
    if (thermoPtr)
    {
        return thermoPtr->nu();
    }

    const auto* laminarPtr =
        mesh_.cfindObject<transportModel>("transportProperties");
    if (laminarPtr)
    {
        return laminarPtr->nu();
    }

    const auto* dictPtr = mesh_.cfindObject<dictionary>("transportProperties");
    if (dictPtr)
    {
        return volScalarField::New
        (
            "nu",
            IOobject::NO_REGISTER,
            mesh_,
            dimensionedScalar("nu", dimViscosity, *dictPtr)
        );
    }

    FatalErrorInFunction
        << "No valid model for laminar viscosity"
        << exit(FatalError);

    return nullptr;
}
'''

# A pattern, not OpenFOAM source: a dimensioned constructor reading from a dictionary the mesh registry
# holds, and from a sub-dictionary named by an expression.
DICTIONARY_PATTERNS = '''void pattern(const fvMesh& mesh_, const dictionary& dict_)
{
    const dimensionedScalar a("a", dimless, mesh_.lookupObject<IOdictionary>("transportProperties"));
    const dimensionedScalar b("b", dimless, dict_.subDict(word("sub")));
}
'''


# cond2cardiacFOAM src/purkinjeMorphometry/PurkinjeMorphometryCore.H: readClassWeights.
READ_CLASS_WEIGHTS = '''inline ClassWeights readClassWeights
(
    const dictionary& dict,
    const ClassWeights& defaults
)
{
    ClassWeights w = defaults;
    const dictionary& l = dict.optionalSubDict("longitudinal");
    const dictionary& c = dict.optionalSubDict("circumferential");
    const dictionary& t = dict.optionalSubDict("transmural");
    w.base = l.getOrDefault<scalar>("base", w.base);
    w.mid = l.getOrDefault<scalar>("mid", w.mid);
    w.apex = l.getOrDefault<scalar>("apex", w.apex);
    w.posterior = c.getOrDefault<scalar>("posterior", w.posterior);
    w.septal = c.getOrDefault<scalar>("septal", w.septal);
    w.anterior = c.getOrDefault<scalar>("anterior", w.anterior);
    w.lateral = c.getOrDefault<scalar>("lateral", w.lateral);
    w.subendocardial = t.getOrDefault<scalar>("subendocardial", w.subendocardial);
    w.intramural = t.getOrDefault<scalar>("intramural", w.intramural);
    return w;
}
'''

# cond2cardiacFOAM applications/utilities/setPurkinjeMorphometry/setPurkinjeMorphometry.C: main's dictionaries and its
# two calls of readClassWeights.
SET_PURKINJE_MORPHOMETRY = '''int main(int argc, char *argv[])
{
    IOdictionary morphDict
    (
        IOobject
        (
            "setPurkinjeMorphometryDict", runTime.system(), mesh,
            IOobject::MUST_READ, IOobject::NO_WRITE
        )
    );
    IOdictionary conventionDict
    (
        IOobject
        (
            "coordinatesConventionDict", runTime.system(), mesh,
            IOobject::MUST_READ, IOobject::NO_WRITE
        )
    );
    const IntraventricularConvention convention =
        readIntraventricularConvention(conventionDict);

    const ClassWeights lvWeights =
        readClassWeights(morphDict.optionalSubDict("lv"), ClassWeights());
    const bool classifyRV = morphDict.found("rv");
    const ClassWeights rvWeights =
        classifyRV
      ? readClassWeights(morphDict.subDict("rv"), lvWeights)
      : ClassWeights();
}
'''


# cardiacFOAM development src/electroModels/core/electroDictionaries.H: the class's data, file names and ionicPtr.
ELECTRO_DICTIONARIES_H = '''class electroDictionaries
{
    // Private data

        const Time& runTime_;

        //- Region of the electro mesh
        const word region_;

        //- Directory of the electro dictionaries, relative to the case
        const fileName directory_;

        //- electroProperties
        IOdictionary root_;

        //- electroModel of electroProperties
        word electroModel_;

        //- myocardiumModel of myocardiumProperties; empty for singleCell
        word myocardiumModel_;

        torsoCoupling::type torsoCoupling_;

        autoPtr<IOdictionary> myocardiumPtr_;
        autoPtr<IOdictionary> ionicPtr_;
        autoPtr<IOdictionary> conductionSystemPtr_;
        autoPtr<IOdictionary> torsoPtr_;
        autoPtr<IOdictionary> ecgPtr_;
        autoPtr<IOdictionary> activeTensionPtr_;

        //- ionicProperties with the entries of myocardiumProperties, or of
        //  electroProperties for singleCell
        autoPtr<dictionary> cellModelPtr_;

public:

    // Static Data

        //- File names of the electro dictionaries
        static const word rootFile;
        static const word myocardiumFile;
        static const word ionicFile;
        static const word conductionSystemFile;
        static const word torsoFile;
        static const word ecgFile;
        static const word activeTensionFile;

        //- ionicProperties, or nullptr for myocardiumModel eikonal
        const dictionary* ionicPtr() const
        {
            return ionicPtr_.get();
        }
};
'''

# cardiacFOAM development src/electroModels/core/electroDictionaries.C: the file names, io, read, the constructor and readElectroModel.
ELECTRO_DICTIONARIES_C = '''// * * * * * * * * * * * * * * Static Data Members  * * * * * * * * * * * * * //

const Foam::word Foam::electroDictionaries::rootFile("electroProperties");

const Foam::word Foam::electroDictionaries::myocardiumFile
(
    "myocardiumProperties"
);

const Foam::word Foam::electroDictionaries::ionicFile("ionicProperties");

const Foam::word Foam::electroDictionaries::conductionSystemFile
(
    "conductionSystemProperties"
);

const Foam::word Foam::electroDictionaries::torsoFile("torsoProperties");

const Foam::word Foam::electroDictionaries::ecgFile("ecgProperties");

const Foam::word Foam::electroDictionaries::activeTensionFile
(
    "activeTensionProperties"
);


// * * * * * * * * * * * * * Private Member Functions  * * * * * * * * * * * //

Foam::IOobject Foam::electroDictionaries::io
(
    const word& file,
    const bool inRegion
) const
{
    return IOobject
    (
        file,
        runTime_.caseConstant(),
        inRegion && region_ != polyMesh::defaultRegion
      ? fileName(region_)
      : fileName(),
        runTime_,
        IOobject::MUST_READ,
        IOobject::NO_WRITE,
        false
    );
}


Foam::fileName Foam::electroDictionaries::path
(
    const word& file,
    const bool inRegion
) const
{
    return (inRegion ? directory_ : fileName("constant"))/file;
}


Foam::autoPtr<Foam::IOdictionary> Foam::electroDictionaries::read
(
    const word& file,
    const bool declared,
    const bool inRegion
) const
{
    if (!declared)
    {
        return nullptr;
    }

    return autoPtr<IOdictionary>::New(io(file, inRegion));
}


const Foam::dictionary& Foam::electroDictionaries::required
(
    const autoPtr<IOdictionary>& ptr,
    const word& file
) const
{
    if (!ptr)
    {
        FatalIOErrorInFunction(root_)
            << path(file).c_str() << " is not read: electroProperties "
            << "does not declare it, or the selected model has none."
            << exit(FatalIOError);
    }

    return ptr();
}


// * * * * * * * * * * * * * * * * Constructors  * * * * * * * * * * * * * * //

Foam::electroDictionaries::electroDictionaries
(
    const Time& runTime,
    const word& region
)
:
    runTime_(runTime),
    region_(region),
    directory_
    (
        region == polyMesh::defaultRegion
      ? fileName("constant")
      : fileName("constant")/region
    ),
    root_(io(rootFile)),
    electroModel_(root_.get<word>("electroModel")),
    myocardiumModel_(),
    torsoCoupling_(torsoCoupling::type::none),
    myocardiumPtr_(),
    ionicPtr_(),
    conductionSystemPtr_(),
    torsoPtr_(),
    ecgPtr_(),
    activeTensionPtr_(),
    cellModelPtr_()
{
    dictionaryKeyCheck::checkValue
    (
        root_,
        "electroModel",
        electroModel_,
        wordList({"electrophysiology", "singleCell"})
    );

    bool conductionSystem = false;
    bool ecg = false;
    bool activeTension = false;

    if (tissue())
    {
        torsoCoupling_ = torsoCoupling::read(root_);
        conductionSystem = root_.get<Switch>("conductionSystem");
        ecg = root_.get<Switch>("ecg");

        myocardiumPtr_ = read(myocardiumFile, true);
        myocardiumModel_ = myocardiumPtr_().get<word>("myocardiumModel");

        dictionaryKeyCheck::checkValue
        (
            myocardiumPtr_(),
            "myocardiumModel",
            myocardiumModel_,
            wordList({"monodomain", "bidomain", "eikonal"})
        );
    }
    else
    {
        activeTension = root_.get<Switch>("activeTension");
    }

    ionicPtr_ = read(ionicFile, integratesCellModel());
    conductionSystemPtr_ = read(conductionSystemFile, conductionSystem);
    torsoPtr_ = read(torsoFile, torsoCoupling_ != torsoCoupling::type::none);
    ecgPtr_ = read(ecgFile, ecg);
    activeTensionPtr_ = read(activeTensionFile, activeTension, false);

    if (ionicPtr_)
    {
        // An entry of both files keeps its ionicProperties value
        cellModelPtr_.reset(new dictionary(ionicPtr_()));

        const dictionary& owner = tissue() ? myocardiumPtr_() : root_;

        for (const entry& e : owner)
        {
            cellModelPtr_->add(e);
        }
    }
}



Foam::word Foam::electroDictionaries::readElectroModel
(
    const Time& runTime,
    const word& region
)
{
    const IOdictionary root
    (
        IOobject
        (
            rootFile,
            runTime.caseConstant(),
            region != polyMesh::defaultRegion ? fileName(region) : fileName(),
            runTime,
            IOobject::MUST_READ,
            IOobject::NO_WRITE,
            false
        )
    );

    return root.get<word>("electroModel");
}
'''


def _tree(tmp_path: Path, **files: str) -> Path:
    root = tmp_path / "src"
    for name, text in files.items():
        path = root / name.replace("__", "/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def _read(scan, key, method=None):
    (read,) = [r for r in scan.reads if r.key == key and (method is None or r.method == method)]
    return read


def test_a_literal_iodictionary_is_the_document_and_a_default_is_recorded(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"setPurkinjeSlab.C": SET_PURKINJE_SLAB}))
    thickness = _read(scan, "thickness")
    assert (thickness.method, thickness.type, thickness.default) == ("getOrDefault", "scalar", "0.1")
    assert (thickness.root, thickness.scope, thickness.line) == ("document:setPurkinjeSlabDict", (), 44)


def test_a_local_alias_carries_its_subdictionary_scope(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"coordinatesConvention.H": READ_COORDINATES_CONVENTION}))
    field = _read(scan, "transmuralField")
    assert (field.root, field.scope, field.type) == (
        "param:readCoordinatesConvention:conventionDict", ("coordinates",), "word",
    )
    assert _read(scan, "coordinates").method == "subOrEmptyDict"


def test_line_numbers_survive_a_block_comment(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"stimulusIO.C": STIMULUS_IO}))
    subdict = _read(scan, "singleCellStimulus", "subDict")
    assert (subdict.line, subdict.function) == (22, "singleCellStimulusDict")


def test_a_wrapper_gives_a_lookup_its_type(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"conductivityFieldIO.C": READ_CONDUCTIVITY_FIELD}))
    source = _read(scan, "conductivitySource", "lookup")
    assert (source.type, source.root) == ("word", "param:readConductivityField:coefficients")


def test_a_subdictionary_named_by_an_expression_is_any_segment(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"generatePurkinjeTree.C": READ_VENT_PARAMS}))
    count = _read(scan, "terminalCount", "get")
    assert (count.type, count.scope, count.root) == ("label", ("*",), "document:generatePurkinjeTreeDict")


def test_a_receiver_declared_as_another_type_is_not_a_dictionary_read(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"configuredBatchedIonicModel.H": CONFIGURE_HETEROGENEITY}))
    assert scan.reads == ()


def test_the_scan_is_cached_by_the_source_and_the_scanner(tmp_path, monkeypatch):
    from omnidriver.openfoam import rtst_scanner

    root = _tree(tmp_path, **{"setPurkinjeSlab.C": SET_PURKINJE_SLAB})
    cache = tmp_path / "scratch"
    first = cached_scan(root, cache_root=cache)
    cache_file = cache / "cxx-scan" / f"{first.digest}.json"
    assert cache_file.is_file()
    assert cached_scan(root, cache_root=cache) is first
    (root / "setPurkinjeSlab.C").write_text(SET_PURKINJE_SLAB.replace('"multiplier"', '"slabMultiplier"'))
    second = cached_scan(root, cache_root=cache)
    assert second.digest != first.digest
    assert any(read.key == "slabMultiplier" for read in second.reads)
    scanner = tmp_path / "rtst_scanner.py"
    scanner.write_text(Path(rtst_scanner.__file__).read_text() + "\n# changed\n")
    monkeypatch.setattr(rtst_scanner, "__file__", str(scanner))
    assert source_digest(root) != second.digest


def test_an_unreadable_or_altered_cache_is_rescanned(tmp_path):
    from omnidriver.openfoam import dict_keys_scanner

    root = _tree(tmp_path, **{"setPurkinjeSlab.C": SET_PURKINJE_SLAB})
    cache = tmp_path / "scratch"
    scan = cached_scan(root, cache_root=cache)
    cache_file = cache / "cxx-scan" / f"{scan.digest}.json"
    payload = json.loads(cache_file.read_text())
    payload["reads"] = payload["reads"][1:]
    for damaged in (json.dumps(payload), cache_file.read_text()[:100]):
        cache_file.write_text(damaged)
        dict_keys_scanner._MEMO.clear()
        assert len(cached_scan(root, cache_root=cache).reads) == len(scan.reads)
    assert not list(cache_file.parent.glob("*.tmp"))


# cardiacFOAM src/genericWriter/prePacingIO.H: readEntries, the dictionary
# passed to it being the case's prePacingProperties.
PRE_PACING_READ_ENTRIES = '''inline void readEntries(const dictionary& dict, PrePacingConfig& cfg)
{
    cfg.enabled = dict.lookupOrDefault<bool>("enabled", cfg.enabled);
    cfg.tolerance = dict.lookupOrDefault<scalar>("tolerance", cfg.tolerance);
    cfg.minBeats = dict.lookupOrDefault<label>("minBeats", cfg.minBeats);
    cfg.maxBeats = dict.lookupOrDefault<label>("maxBeats", cfg.maxBeats);
    cfg.deltaT = dict.lookupOrDefault<scalar>("deltaT", cfg.deltaT);
}
'''


def _entry(path: str, kind: str = "scalar", **fields) -> DictEntry:
    return DictEntry(driver_path=path, description="", value_kind=kind, **fields)


def _report(tmp_path, entries, reviewed=None, document="setPurkinjeSlabDict", **files):
    root = _tree(tmp_path, **(files or {"setPurkinjeSlab.C": SET_PURKINJE_SLAB}))
    allowlist = tmp_path / "reviewed.json"
    allowlist.write_text(json.dumps(reviewed or {}))
    return catalog_report(root, allowlist_path=allowlist, catalogue=DictionaryCatalog({document: tuple(entries)})).to_json()


def test_a_read_the_catalogue_lacks_is_uncatalogued_with_what_an_entry_needs(tmp_path):
    report = _report(tmp_path, (_entry("$PURKINJE_SLAB.thickness"),))
    assert report["disagreements"] == [] and report["unread"] == []
    (note,) = report["uncatalogued"]
    assert (note["key"], note["value_kind"], note["default"], note["source"], note["required"]) == (
        "multiplier", "scalar", "3.0", "setPurkinjeSlab.C:45", False,
    )
    assert note["entry"] == {
        "driver_path": None, "value_kind": "scalar", "required": False, "typical_value": "3.0",
        "source_refs": ["setPurkinjeSlab.C"],
    }
    assert report["relative_to"] == str(tmp_path / "src")


def test_a_suggested_source_ref_starts_from_the_source_folder_the_repository_names(tmp_path):
    root = _tree(tmp_path, **{"setPurkinjeSlab.C": SET_PURKINJE_SLAB})
    allowlist = tmp_path / "reviewed.json"
    allowlist.write_text("{}")
    report = catalog_report(
        root, allowlist_path=allowlist, catalogue=DictionaryCatalog({"setPurkinjeSlabDict": ()}),
        source_prefix=PurePosixPath("applications/utilities"),
    ).to_json()
    assert {tuple(note["entry"]["source_refs"]) for note in report["uncatalogued"] if "entry" in note} == {
        ("applications/utilities/setPurkinjeSlab.C",),
    }
    assert report["relative_to"] is None


@pytest.mark.parametrize(("default", "disagrees"), [("3", False), ("3.0", False), ("2", True), ("", False)])
def test_a_catalogued_default_the_cxx_contradicts_is_a_disagreement(tmp_path, default, disagrees):
    entry = _entry("$PURKINJE_SLAB.multiplier", default=default, source_refs=("src/setPurkinjeSlab.C",))
    report = _report(tmp_path, (_entry("$PURKINJE_SLAB.thickness"), entry))
    found = [item for item in report["disagreements"] if "default" in item]
    assert found == (
        ["$PURKINJE_SLAB.multiplier: catalogue default '2'; the C++ defaults it to 3.0 (setPurkinjeSlab.C:45)"]
        if disagrees else []
    )


def test_a_read_without_a_default_is_required_unless_the_function_tests_it_first(tmp_path):
    report = _report(tmp_path, (), **{"generatePurkinjeTree.C": READ_VENT_PARAMS})
    by_key = {note["key"]: note for note in report["uncatalogued"]}
    assert by_key["seed"]["required"] is True
    assert by_key["terminalCount"]["required"] is False and by_key["terminalCount"]["method"] == "get"


def test_each_catalogue_claim_the_cxx_refutes_is_reported_with_both_sides_and_fails_nothing(tmp_path):
    cited = ("src/setPurkinjeSlab/setPurkinjeSlab.C",)
    report = _report(tmp_path, (
        _entry("$PURKINJE_SLAB.thickness", "integer", source_refs=cited),
        _entry("$PURKINJE_SLAB.multiplier", "word", source_refs=cited),
        _entry("$PURKINJE_SLAB.depth", required=True),
    ), **{"setPurkinjeSlab__setPurkinjeSlab.C": SET_PURKINJE_SLAB})
    assert [item.split(":")[0] for item in report["disagreements"]] == ["$PURKINJE_SLAB.multiplier"]
    assert "catalogue value_kind 'word'; the C++ reads scalar" in report["disagreements"][0]
    (unread,) = report["unread"]
    assert unread["driver_path"] == "$PURKINJE_SLAB.depth" and unread["document"] == "setPurkinjeSlabDict"
    assert unread["note"] == "catalogued; the supplied C++ no longer reads it"
    for claim in ({"required": True}, {"required_when": {"$PURKINJE_SLAB.multiplier": "3"}}):
        report = _report(tmp_path, (_entry("$PURKINJE_SLAB.thickness", source_refs=cited, **claim),),
                         **{"setPurkinjeSlab__setPurkinjeSlab.C": SET_PURKINJE_SLAB})
        assert "the C++ gives it a default (0.1" in report["disagreements"][0]


def test_a_catalogue_that_calls_optional_a_key_the_cxx_requires_is_reported(tmp_path):
    cited = ("src/generatePurkinjeTree.C",)
    entries = (_entry("$PURKINJE_TREE.<ventKey>.seed", "vector3", source_refs=cited),)
    report = _report(tmp_path, entries, document="generatePurkinjeTreeDict", **{"generatePurkinjeTree.C": READ_VENT_PARAMS})
    assert report["disagreements"] == [
        "$PURKINJE_TREE.<ventKey>.seed: catalogue says optional; the C++ reads it with no default (generatePurkinjeTree.C:15)",
    ]


def test_a_same_named_read_elsewhere_disagrees_with_nothing(tmp_path):
    entries = (_entry("$PURKINJE_SLAB.thickness", "integer", required=True),)
    assert _report(tmp_path, entries)["disagreements"] == []
    nested = (_entry("$CONVENTION.coordinates.transmuralField", "scalar"),)
    report = _report(tmp_path, nested, **{"coordinatesConvention.H": READ_COORDINATES_CONVENTION})
    assert report["disagreements"] == [
        "$CONVENTION.coordinates.transmuralField: catalogue value_kind 'scalar'; the C++ reads word "
        "(coordinatesConvention.H:11)",
    ]


def test_an_unseen_read_is_reviewed_and_a_stale_review_is_a_disagreement(tmp_path):
    reviewed = {"unseen_reads": {"read upstream": ["$PURKINJE_SLAB.depth", "$PURKINJE_SLAB.gone"]}}
    report = _report(tmp_path, (_entry("$PURKINJE_SLAB.depth"),), reviewed)
    assert report["disagreements"] == [
        "unseen_reads names $PURKINJE_SLAB.gone, which the catalogue does not list",
    ]
    assert report["unread"] == []


def _mapping(tmp_path, monkeypatch, **files):
    from omnidriver.core.plugin_profile import CxxMapping

    root = _tree(tmp_path, **files)
    monkeypatch.setenv("SCANNED_TREE", str(root.parent))
    return CxxMapping(source_root_variable="SCANNED_TREE", source_root_relative="src", allowlist_path=tmp_path)


def test_a_study_may_set_an_uncatalogued_key_the_cxx_reads_at_that_path(tmp_path, monkeypatch):
    mapping = _mapping(tmp_path, monkeypatch, **{"generatePurkinjeTree.C": READ_VENT_PARAMS})
    catalogued = (_entry(
        "$PURKINJE_TREE.<ventKey>.seed", "vector3", source_refs=("src/generatePurkinjeTree.C",),
    ),)
    document = "system/generatePurkinjeTreeDict"
    found = scanned_key(document, ("$PURKINJE_TREE", "lv", "terminalCount"), 3, mapping=mapping, entries=catalogued)
    assert found == ("integer", True)
    with pytest.raises(ValueError, match="read by the C\\+\\+ as label"):
        scanned_key(document, ("$PURKINJE_TREE", "lv", "terminalCount"), 2.5, mapping=mapping, entries=catalogued)
    with pytest.raises(KeyError, match=r"reads 'terminalCount' at \$PURKINJE_TREE\.\*\.terminalCount, not at"):
        scanned_key(document, ("$PURKINJE_TREE", "terminalCount"), 3, mapping=mapping, entries=catalogued)
    with pytest.raises(KeyError, match="reads no key named 'terminalCont'"):
        scanned_key(document, ("$PURKINJE_TREE", "lv", "terminalCont"), 3, mapping=mapping, entries=catalogued)
    with pytest.raises(KeyError, match="cannot place"):
        scanned_key(document, ("$PURKINJE_TREE", "lv", "terminalCount"), 3, mapping=mapping, entries=())
    monkeypatch.delenv("SCANNED_TREE")
    with pytest.raises(KeyError, match="not supplied"):
        scanned_key(document, ("$PURKINJE_TREE", "lv", "terminalCount"), 3, mapping=mapping, entries=catalogued)


def test_a_parameter_is_placed_through_the_calls_that_pass_it_a_dictionary(tmp_path, monkeypatch):
    mapping = _mapping(tmp_path, monkeypatch, **{
        "setPurkinjeSlab.C": SET_PURKINJE_SLAB,
        "coordinatesConvention.H": READ_COORDINATES_CONVENTION + READ_TRANSMURAL_CONVENTION,
    })
    catalogued = (_entry("$CONVENTION.transmural.endocardium"),)
    document = "system/coordinatesConventionDict"
    assert scanned_key(
        document, ("$CONVENTION", "coordinates", "transmuralField"), "uvc_transmural",
        mapping=mapping, entries=catalogued,
    ) == ("word", True)
    with pytest.raises(KeyError, match="not at"):
        scanned_key(document, ("$CONVENTION", "transmuralField"), "uvc_transmural", mapping=mapping, entries=catalogued)


def test_a_value_is_checked_against_the_kind_the_cxx_reads_not_the_one_the_catalogue_claims(tmp_path, monkeypatch):
    from omnidriver.openfoam.dict_keys_scanner import cxx_value_kind
    from omnidriver.openfoam.record_key_validation import CataloguedDocument, make_validator

    cited = ("src/setPurkinjeSlab/setPurkinjeSlab.C",)
    mapping = _mapping(tmp_path, monkeypatch, **{"setPurkinjeSlab__setPurkinjeSlab.C": SET_PURKINJE_SLAB})
    stale = _entry("$PURKINJE_SLAB.thickness", "word", source_refs=cited)
    assert cxx_value_kind(scan_source(tmp_path / "src"), stale) == "scalar"
    assert cxx_value_kind(scan_source(tmp_path / "src"), _entry("$PURKINJE_SLAB.thickness", source_refs=cited)) is None

    document = CataloguedDocument(
        label="slab", entries=lambda: (stale,),
        match=lambda key_path: (stale, {}) if key_path == ("thickness",) else None, scan=lambda key_path: key_path,
    )
    validate = make_validator({"system/setPurkinjeSlabDict": document}, mapping=lambda: mapping, owner="test")
    assert validate("system/setPurkinjeSlabDict", ("thickness",), 0.2) == ("scalar", True)
    with pytest.raises(ValueError, match="value_kind .scalar., which the supplied C\\+\\+ reads it as .the catalogue says .word."):
        validate("system/setPurkinjeSlabDict", ("thickness",), "thick")


def test_a_word_read_into_a_member_is_compared_in_its_constructor_body(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"extracellularPotentialDomain.C": EXTRACELLULAR_CONSTRUCTOR}))
    scheme = _read(scan, "interfaceConductivityInterpolation")
    assert scheme.compared == ("conormalHarmonic", "distanceWeightedHarmonic", "unweightedHarmonic")
    assert scheme.closed
    assert _read(scan, "bathConductivityField").compared == ()


def test_a_local_compared_by_sequential_ifs_before_an_error_is_a_closed_menu(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"ionicHeterogeneityOrchestrator.C": CONFIGURE_REGION_HETEROGENEITY}))
    mode = _read(scan, "mode", "lookup")
    assert (mode.compared, mode.closed) == (("cellZoneRegions", "namedRegions"), True)
    scan = scan_source(_tree(tmp_path, **{"coordinatesConvention.H": READ_COORDINATE_SYSTEM}))
    system = _read(scan, "coordinateSystem")
    assert (system.compared, system.closed) == (("cobiveco", "uvc"), True)


def test_a_check_nested_in_another_branch_names_a_value_without_closing_the_menu(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"ionicHeterogeneityOrchestrator.C": CONFIGURE_NAMED_REGIONS}))
    mode = _read(scan, "transitionMode", "lookup")
    assert (mode.compared, mode.closed) == (("blend", "hard"), True)
    smoothing = _read(scan, "smoothing", "lookup")
    assert (smoothing.compared, smoothing.closed) == (("smoothstep",), False)


def test_a_check_after_an_early_return_names_a_value_without_closing_the_menu(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"electrophysicsSystemBuilder.C": CONFIGURE_BATH_POTENTIAL_DOMAIN}))
    solver = _read(scan, "myocardiumSolver")
    assert (solver.compared, solver.closed) == (("bidomainSolver",), False)


def test_a_test_against_the_reads_own_default_in_a_function_that_accepts_any_value_names_no_menu_value(tmp_path):
    scan = scan_source(_tree(tmp_path, **{
        "electrophysiologyModel.C": ELECTROPHYSIOLOGY_MODEL, "printElectrophysiologySummary.H": PRINT_ELECTROPHYSIOLOGY_SUMMARY,
    }))
    tests = [read for read in scan.reads if read.key in ("myocardiumSolver", "conductionSystemDomain", "tissue")]
    assert len(tests) == 4 and all(read.default == '"none"' and read.compared == () for read in tests)


def test_a_test_against_the_default_still_names_a_value_when_the_function_fails_on_any_other(tmp_path):
    signal = _read(scan_source(_tree(tmp_path, **{"LandNiedererBatched.C": COUPLING_SIGNAL})), "couplingSignal")
    assert (signal.compared, signal.closed) == (("Cai", "cai"), True)


def test_a_dimensioned_constructor_of_constants_is_no_read_and_one_of_a_dictionary_is_typed(tmp_path):
    constants = scan_source(_tree(tmp_path, **{"electroVerificationModel.C": DIMENSIONED_OF_CONSTANTS}))
    assert [read.key for read in constants.reads if read.method == "dimensioned"] == []
    member = _read(scan_source(_tree(tmp_path, **{"eikonalSolver1D.C": EIKONAL_SOLVER_1D})), "purkinjeCV")
    assert (member.method, member.type, member.scope) == ("dimensioned", "dimensionedScalar", ())
    assert member.root == "param:eikonalSolver1D::eikonalSolver1D:solverCoeffs"


def test_a_dimensioned_constructor_around_a_read_is_that_one_read(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"setCardiacConductivity.C": WRITE_CONDUCTIVITY}))
    assert [(read.key, read.method, read.type) for read in scan.reads] == [("df", "get", "scalar")]


def test_a_dimensioned_constructor_reading_a_dictionary_the_scan_cannot_place_is_an_unresolved_read(tmp_path):
    for name, text, key in (
        ("EddyDiffusivity.C", EDDY_DIFFUSIVITY, "Prt"), ("limitTurbulenceViscosity.C", LIMIT_TURBULENCE_VISCOSITY, "nu"),
    ):
        read = _read(scan_source(_tree(tmp_path / key, **{name: text})), key, "dimensioned")
        assert (read.type, read.scope, read.root) == ("dimensionedScalar", None, None)
    scan = scan_source(_tree(tmp_path / "patterns", **{"patterns.C": DICTIONARY_PATTERNS}))
    assert sorted(read.key for read in scan.reads if read.method == "dimensioned") == ["a", "b"]


def test_a_key_the_function_does_not_compare_has_no_menu(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"setPurkinjeSlab.C": SET_PURKINJE_SLAB}))
    assert all(read.compared == () and not read.closed for read in scan.reads)


_SCHEME = "$ELECTRO_MODEL_COEFFS.bathPotentialDomain.interfaceConductivityInterpolation"


def _scheme_report(tmp_path, listed, **fields):
    entry = _entry(_SCHEME, "enum", enum_values=listed, **fields)
    return _report(tmp_path, (entry,), **{"extracellularPotentialDomain.C": EXTRACELLULAR_CONSTRUCTOR})


def test_a_value_the_cxx_compares_and_the_menu_lacks_is_uncatalogued_not_refuted(tmp_path):
    report = _scheme_report(tmp_path, ("unweightedHarmonic", "distanceWeightedHarmonic"), source_refs=(
        "src/extracellularPotentialDomain.C",
    ))
    assert report["disagreements"] == []
    (note,) = [item for item in report["uncatalogued"] if item["kind"] == "compared_value"]
    assert (note["path"], note["value"], note["source"]) == (_SCHEME, "conormalHarmonic", "extracellularPotentialDomain.C:15")
    assert report["selector_values"][_SCHEME] == ["conormalHarmonic", "distanceWeightedHarmonic", "unweightedHarmonic"]


def test_a_menu_value_a_closed_chain_never_compares_is_a_disagreement(tmp_path):
    cited = ("src/extracellularPotentialDomain.C",)
    report = _scheme_report(tmp_path, (
        "unweightedHarmonic", "distanceWeightedHarmonic", "conormalHarmonic", "gone",
    ), source_refs=cited)
    assert report["disagreements"] == [
        f"{_SCHEME}: menu lists ['gone'], which the C++ never compares the value against; it fails on any "
        "value but ['conormalHarmonic', 'distanceWeightedHarmonic', 'unweightedHarmonic'] "
        "(extracellularPotentialDomain.C:15)",
    ]
    assert [item for item in report["uncatalogued"] if item["kind"] == "compared_value"] == []


def test_a_menu_the_function_leaves_open_is_never_refuted(tmp_path):
    entry = _entry("$HETEROGENEITY.smoothing", "enum", enum_values=("smoothstep", "linear"), source_refs=(
        "src/ionicHeterogeneityOrchestrator.C",
    ))
    report = _report(tmp_path, (entry,), **{"ionicHeterogeneityOrchestrator.C": CONFIGURE_NAMED_REGIONS})
    assert report["disagreements"] == []


def test_an_enum_a_selection_table_backs_takes_its_menu_from_the_table(tmp_path):
    reviewed = {"runtime_selection": {"by_path": {_SCHEME: {"base": "scheme", "mode": "subset"}}}}
    entry = _entry(_SCHEME, "enum", enum_values=("unweightedHarmonic",), source_refs=("src/extracellularPotentialDomain.C",))
    report = _report(tmp_path, (entry,), reviewed, **{"extracellularPotentialDomain.C": EXTRACELLULAR_CONSTRUCTOR})
    assert [item for item in report["uncatalogued"] if item["kind"] == "compared_value"] == []


def test_a_read_is_placed_by_a_sibling_key_when_the_entry_cites_no_file(tmp_path):
    cited = ("src/extracellularPotentialDomain.C",)
    entries = (
        _entry(_SCHEME, "enum", enum_values=("unweightedHarmonic", "distanceWeightedHarmonic")),
        _entry("$ELECTRO_MODEL_COEFFS.bathPotentialDomain.phiEReferenceValue", source_refs=cited),
    )
    report = _report(tmp_path, entries, **{"extracellularPotentialDomain.C": EXTRACELLULAR_CONSTRUCTOR})
    assert [item["value"] for item in report["uncatalogued"] if item["kind"] == "compared_value"] == ["conormalHarmonic"]


def test_a_key_is_compared_only_with_the_catalogue_of_the_document_its_dictionary_is_in(tmp_path):
    cited = ("src/prePacingIO.H",)
    root = _tree(tmp_path, **{"prePacingIO.H": PRE_PACING_READ_ENTRIES})
    allowlist = tmp_path / "reviewed.json"
    allowlist.write_text("{}")
    catalogue = DictionaryCatalog({
        "prePacingProperties": (
            _entry("tolerance", source_refs=cited), _entry("minBeats", "integer", source_refs=cited),
        ),
        "otherProperties": (_entry("deltaT"),),
    })
    report = catalog_report(root, allowlist_path=allowlist, catalogue=catalogue).to_json()
    assert sorted(note["key"] for note in report["uncatalogued"]) == ["deltaT", "enabled", "maxBeats"]
    assert {note["key"]: note.get("documents") for note in report["uncatalogued"]} == {
        "deltaT": ["prePacingProperties"], "enabled": ["prePacingProperties"], "maxBeats": ["prePacingProperties"],
    }
    assert [item["driver_path"] for item in report["unread"]] == ["deltaT"]


def test_the_openfoam_layer_documents_are_not_compared_with_the_solver_source(tmp_path):
    root = _tree(tmp_path, **{"prePacingIO.H": PRE_PACING_READ_ENTRIES})
    allowlist = tmp_path / "reviewed.json"
    allowlist.write_text("{}")
    catalogue = DictionaryCatalog({"controlDict": (_entry("endTime"),)})
    report = catalog_report(root, allowlist_path=allowlist, catalogue=catalogue).to_json()
    assert report["unread"] == []


def test_a_read_through_a_dictionary_the_scan_cannot_place_may_be_of_any_document(tmp_path):
    root = _tree(tmp_path, **{"prePacingIO.H": PRE_PACING_READ_ENTRIES})
    allowlist = tmp_path / "reviewed.json"
    allowlist.write_text("{}")
    catalogue = DictionaryCatalog({"otherProperties": (_entry("deltaT"),)})
    report = catalog_report(root, allowlist_path=allowlist, catalogue=catalogue).to_json()
    assert sorted(note["key"] for note in report["uncatalogued"]) == ["enabled", "maxBeats", "minBeats", "tolerance"]
    assert all("documents" not in note for note in report["uncatalogued"])
    assert report["unread"] == []


def test_a_list_of_scalar_lists_is_read_as_its_own_kind():
    """conductionGraph::readFromDict reads conductionEdges as get<List<scalarList>>."""
    from omnidriver.openfoam.dict_keys_scanner import value_kind_of

    assert value_kind_of("List<scalarList>") == value_kind_of("Foam::List<Foam::scalarList>") == "scalar_list_list"



# cardiacFOAM src/genericWriter/conductivityFieldIO.{H,C}: the struct that names a conductivity key, and
# readConductivityField to the end of its uniform branch, which reads the key a member of a struct parameter names.
CONDUCTIVITY_FIELD_SPEC = '''struct conductivityFieldSpec
{
    word fieldName;
    word dictionaryEntry;
    word internalName;
};
'''
READ_CONDUCTIVITY_UNIFORM = '''tmp<volTensorField> readConductivityField
(
    const fvMesh& solverMesh,
    const fvMesh& supportMesh,
    const fvMeshSubset* meshSubsetPtr,
    const dictionary& coefficients,
    const conductivityFieldSpec& spec
)
{
    word source("uniform");

    if (coefficients.found("conductivitySource"))
    {
        source = word(coefficients.lookup("conductivitySource"));
    }
    else
    {
        WarningInFunction
            << "No conductivitySource specified in " << coefficients.name()
            << "; using the legacy default 'uniform'. Add either "
            << "'conductivitySource uniform;' or 'conductivitySource field;'."
            << endl;
    }

    if (source == "uniform")
    {
        if (!coefficients.found(spec.dictionaryEntry))
        {
            FatalIOErrorInFunction(coefficients)
                << "conductivitySource is 'uniform' but entry '"
                << spec.dictionaryEntry << "' is missing."
                << exit(FatalIOError);
        }

        return tmp<volTensorField>
        (
            new volTensorField
            (
                IOobject
                (
                    spec.internalName,
                    solverMesh.time().timeName(),
                    solverMesh,
                    IOobject::NO_READ,
                    IOobject::NO_WRITE
                ),
                solverMesh,
                dimensionedTensor
                (
                    dimensionedSymmTensor
                    (
                        spec.dictionaryEntry,
                        coefficients
                    ) & tensor(I)
                )
            )
        );
    }
}
'''
# src/electroModels/myocardiumModels/monodomainSolver/monodomainSolver.C: monodomainSolver::initialiseConductivity,
# which builds the struct in place.
MONODOMAIN_CONDUCTIVITY = '''tmp<volTensorField> monodomainSolver::initialiseConductivity
(
    const fvMesh& mesh,
    const fvMesh& supportMesh,
    const fvMeshSubset* meshSubsetPtr,
    const dictionary& electroProperties
) const
{
    return readConductivityField
    (
        mesh,
        supportMesh,
        meshSubsetPtr,
        electroProperties,
        conductivityFieldSpec
        {
            "Conductivity",
            "conductivity",
            "conductivity"
        }
    );
}
'''
# src/electroModels/myocardiumModels/bidomainSolver/bidomainSolver.C: initialiseConductivityTensor, which forwards its
# own struct parameter, and the constructor's two calls of it (its Gi_ and Ge_ initialisers, the list closed after Ge_).
BIDOMAIN_CONDUCTIVITY_TENSOR = '''tmp<volTensorField> bidomainSolver::initialiseConductivityTensor
(
    const fvMesh& mesh,
    const fvMesh& supportMesh,
    const fvMeshSubset* meshSubsetPtr,
    const conductivityFieldSpec& spec,
    const dictionary& dict
) const
{
    return readConductivityField
    (
        mesh,
        supportMesh,
        meshSubsetPtr,
        dict,
        spec
    );
}
'''
BIDOMAIN_CONDUCTIVITY_CALLS = '''bidomainSolver::bidomainSolver
(
    const fvMesh& mesh,
    const fvMesh& supportMesh,
    const fvMeshSubset* meshSubsetPtr,
    const dictionary& electroProperties
)
:
    Gi_(initialiseConductivityTensor
    (
        mesh,
        supportMesh,
        meshSubsetPtr,
        conductivityFieldSpec
        {
            "ConductivityIntracellular",
            "conductivityIntracellular",
            "conductivityIntracellular"
        },
        electroProperties
    )),
    Ge_(initialiseConductivityTensor
    (
        mesh,
        supportMesh,
        meshSubsetPtr,
        conductivityFieldSpec
        {
            "ConductivityExtracellular",
            "conductivityExtracellular",
            "conductivityExtracellular"
        },
        electroProperties
    ))
{}
'''


def test_a_key_a_struct_member_names_is_read_once_per_caller_that_builds_or_forwards_the_struct(tmp_path):
    scan = scan_source(_tree(tmp_path, **{
        "conductivityFieldIO.H": CONDUCTIVITY_FIELD_SPEC,
        "conductivityFieldIO.C": READ_CONDUCTIVITY_UNIFORM,
        "monodomainSolver.C": MONODOMAIN_CONDUCTIVITY,
        "bidomainSolver.C": BIDOMAIN_CONDUCTIVITY_TENSOR + BIDOMAIN_CONDUCTIVITY_CALLS,
    }))
    value_reads = {
        (read.key, read.root, read.function) for read in scan.reads
        if read.method == "dimensioned" and read.key is not None
    }
    assert value_reads == {
        ("conductivity", "param:monodomainSolver::initialiseConductivity:electroProperties",
         "monodomainSolver::initialiseConductivity"),
        ("conductivityIntracellular", "param:bidomainSolver::bidomainSolver:electroProperties", "bidomainSolver::bidomainSolver"),
        ("conductivityExtracellular", "param:bidomainSolver::bidomainSolver:electroProperties", "bidomainSolver::bidomainSolver"),
    }
    read = next(read for read in scan.reads if read.key == "conductivity" and read.method == "dimensioned")
    assert (read.type, read.file, read.conditional) == ("dimensionedSymmTensor", "conductivityFieldIO.C", True)


def test_a_block_read_by_a_literal_name_is_the_catalogued_instance_its_placeholder_allows(tmp_path):
    files = {"PurkinjeMorphometryCore.H": READ_CLASS_WEIGHTS, "setPurkinjeMorphometry.C": SET_PURKINJE_MORPHOMETRY}
    entries = tuple(
        _entry(f"$PURKINJE_MORPHOMETRY.<ventKey>.{axis}.{name}", allowed_bindings={"<ventKey>": ("lv", "rv")})
        for axis, names in (
            ("longitudinal", ("base", "mid", "apex")),
            ("circumferential", ("posterior", "septal", "anterior", "lateral")),
            ("transmural", ("subendocardial", "intramural")),
        )
        for name in names
    )
    report = _report(tmp_path, entries, document="setPurkinjeMorphometryDict", **files)
    assert (report["uncatalogued"], report["unread"], report["disagreements"]) == ([], [], [])

    lv_only = tuple(replace(entry, allowed_bindings={"<ventKey>": ("lv",)}) for entry in entries)
    report = _report(tmp_path / "lv", lv_only, document="setPurkinjeMorphometryDict", **files)
    assert [(note["kind"], note["path"]) for note in report["uncatalogued"]] == [("dictionary", "rv")]


# cardiacFOAM src/genericWriter/dictionaryKeyCheck.C: checkValue and getWord, a reader whose key, default and
# menu are its caller's arguments.
DICTIONARY_KEY_CHECK = '''void Foam::dictionaryKeyCheck::checkValue
(
    const dictionary& dict,
    const word& keyword,
    const word& value,
    const wordList& valid
)
{
    if (valid.found(value))
    {
        return;
    }

    const word suggestion(closestMatch(value, valid));

    FatalIOErrorInFunction(dict)
        << "Unknown " << keyword << " '" << value << "' in dictionary "
        << dict.relativeName();

    if (!suggestion.empty())
    {
        FatalIOError << ", did you mean '" << suggestion << "'?";
    }

    FatalIOError
        << nl << "Valid " << keyword << " values are " << flatOutput(valid)
        << exit(FatalIOError);
}


Foam::word Foam::dictionaryKeyCheck::getWord
(
    const dictionary& dict,
    const word& keyword,
    const word& deflt,
    const wordList& valid
)
{
    const word value(dict.getOrDefault<word>(keyword, deflt));
    checkValue(dict, keyword, value, valid);
    return value;
}
'''
# src/electroModels/electroCouplers/pvjCoupler/eikonalMonodomain/eikonalMonodomainPvjCoupler.C: the constructor up to
# its implicitCoupling_ initialiser, the list closed there.
EIKONAL_MONODOMAIN_PVJ_COUPLER = '''eikonalMonodomainPvjCoupler::eikonalMonodomainPvjCoupler
(
    tissueCouplingEndpoint& primaryDomain,
    electroDomainInterface& secondaryDomain,
    const dictionary& dict
)
:
    pvjCoupler(primaryDomain, secondaryDomain, dict),
    terminalActivationBuffer_(),
    R_pvj_(),
    implicitCoupling_
    (
        dictionaryKeyCheck::getWord
        (
            dict,
            "pvjCouplingScheme",
            "explicit",
            wordList({"explicit", "implicit"})
        ) == "implicit"
    )
{}
'''


def test_a_key_a_reader_s_parameter_names_is_read_at_each_caller_with_its_default_and_validated_menu(tmp_path):
    scan = scan_source(_tree(tmp_path, **{
        "dictionaryKeyCheck.C": DICTIONARY_KEY_CHECK,
        "eikonalMonodomainPvjCoupler.C": EIKONAL_MONODOMAIN_PVJ_COUPLER,
    }))
    read = next(read for read in scan.reads if read.key == "pvjCouplingScheme")
    function = "eikonalMonodomainPvjCoupler::eikonalMonodomainPvjCoupler"
    assert (read.root, read.scope, read.function, read.file) == (
        f"param:{function}:dict", (), function, "eikonalMonodomainPvjCoupler.C",
    )
    assert (read.type, read.default, read.compared, read.closed, read.conditional) == (
        "word", '"explicit"', ("explicit", "implicit"), True, False,
    )
    assert [read.key for read in scan.reads if read.file == "dictionaryKeyCheck.C"] == [None]


def _electro_dictionaries(tmp_path):
    return scan_source(_tree(tmp_path, **{
        "electroDictionaries.H": ELECTRO_DICTIONARIES_H, "electroDictionaries.C": ELECTRO_DICTIONARIES_C,
    }))


def test_a_member_opened_by_a_file_name_held_in_a_constant_is_that_document(tmp_path):
    scan = _electro_dictionaries(tmp_path)
    for key in ("conductionSystem", "ecg", "activeTension"):
        assert _read(scan, key).root == "document:electroProperties"
    [member, local] = sorted((r for r in scan.reads if r.key == "electroModel"), key=lambda r: r.line)
    assert member.root == local.root == "document:electroProperties"


def test_a_dereferenced_autoptr_member_is_the_document_it_was_assigned(tmp_path):
    model = _read(_electro_dictionaries(tmp_path), "myocardiumModel")
    assert (model.root, model.scope) == ("document:myocardiumProperties", ())


def test_an_autoptr_s_own_get_is_no_dictionary_read(tmp_path):
    assert [r for r in _electro_dictionaries(tmp_path).reads if r.file == "electroDictionaries.H"] == []



# cardiacFOAM development src/numericsModels/boundaryCorrection/nonOrthogonalFixedValueFvPatchScalarField.C: the
# dictionary constructor.
NON_ORTHOGONAL_FIXED_VALUE = '''Foam::nonOrthogonalFixedValueFvPatchScalarField::
nonOrthogonalFixedValueFvPatchScalarField
(
    const fvPatch& p,
    const DimensionedField<scalar, volMesh>& iF,
    const dictionary& dict
)
:
    fixedValueFvPatchScalarField(p, iF, dict),
    gradName_
    (
        dict.getOrDefault<word>("gradName", "grad(" + iF.name() + ")")
    ),
    warned_(false)
{}
'''


def test_a_patch_field_s_dictionary_is_its_boundary_field_entry(tmp_path):
    scan = scan_source(_tree(tmp_path, **{"nonOrthogonalFixedValueFvPatchScalarField.C": NON_ORTHOGONAL_FIXED_VALUE}))
    assert (_read(scan, "gradName").root, _read(scan, "gradName").scope) == ("document:boundaryField", ())
