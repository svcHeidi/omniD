"""The config-value reader contract: callers pass the case root, the document and a key-path tuple. Proven on bathBidomain's ``constant/electroProperties``,
committed verbatim as a fixture."""
from __future__ import annotations

from pathlib import Path

from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin

ELECTRO_PROPERTIES = Path(__file__).resolve().parent / "core" / "fixtures" / "electroProperties.bathBidomain"


def test_config_value_reader_splits_a_key_path_tuple_into_scope_and_key():
    reader = OpenFOAMEnvironmentPlugin().get_config_value_reader()

    # A key path is always a TUPLE of segments, never a dotted string: the reader splits the leaf key from its scope.
    assert reader(ELECTRO_PROPERTIES.parent, ELECTRO_PROPERTIES.name, ("bidomainSolverCoeffs", "conductivitySource")) == "uniform"
    # A top-level (unscoped) key is a one-element tuple, not a bare string.
    assert reader(ELECTRO_PROPERTIES.parent, ELECTRO_PROPERTIES.name, ("myocardiumSolver",)) == "bidomainSolver"


def test_a_sub_dictionary_reads_as_set_and_an_unset_key_as_none():
    # A case signature may require a key to be absent, so a sub-dictionary that is set must not read as unset.
    reader = OpenFOAMEnvironmentPlugin().get_config_value_reader()

    verifier = reader(ELECTRO_PROPERTIES.parent, ELECTRO_PROPERTIES.name, ("bidomainSolverCoeffs", "verificationModel"))
    assert verifier.startswith("{\n") and "type            manufacturedFDABathBidomainVerifier;" in verifier
    assert reader(ELECTRO_PROPERTIES.parent, ELECTRO_PROPERTIES.name, ("bidomainSolverCoeffs", "bathPotentialDomain", "groundPatches")) == "{\n}"
    assert reader(ELECTRO_PROPERTIES.parent, ELECTRO_PROPERTIES.name, ("bidomainSolverCoeffs", "conductionNetworkDomains")) is None
    assert reader(ELECTRO_PROPERTIES.parent, ELECTRO_PROPERTIES.name, ("ecgDomains",)) is None
    assert reader(ELECTRO_PROPERTIES.parent, ELECTRO_PROPERTIES.name, ("ecgDomains", "ECG")) is None
