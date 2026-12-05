"""The config-value reader follows a dictionary's includes as OpenFOAM reads them.

The dictionaries under ``fixtures/includes`` are cardiacFOAM's, verbatim (``tutorials/`` on its main):
``manufacturedSolutions/monodomain/cube/constant/electroProperties``,
``idealizedHeart/idealizedTorso/constant/electroProperties``, ``manufacturedSolutions/leadFieldECG/constant/electroProperties``,
``manufacturedSolutions/eikonal/cube/0/activationTime``, and ``electromechanicsProtocols/springSupportedSlab``'s
``system/controlDict``, ``system/caseParameters`` and ``0/solid/D``. Each ``local/`` file a test writes is a line the
case's own ``Allrun`` writes there.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from omnidriver.core.plugin_interface import ConfigValueUndetermined
from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin

_FIXTURES = Path(__file__).parent / "fixtures" / "includes"
_ELECTRO = "constant/electroProperties"
read = OpenFOAMEnvironmentPlugin().get_config_value_reader()


def _case(root: Path, files: dict[str, str], local: dict[str, str] | None = None) -> Path:
    for document, fixture in files.items():
        (root / document).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_FIXTURES / fixture, root / document)
    for name, text in (local or {}).items():
        (root / "local").mkdir(exist_ok=True)
        (root / "local" / name).write_text(text)
    return root


def _cube(root: Path, local: dict[str, str] | None = None) -> Path:
    return _case(root, {_ELECTRO: "electroProperties.monodomainCube"}, local)


def test_a_clean_tree_reads_the_committed_defaults(tmp_path):
    case = _cube(tmp_path)
    assert read(case, _ELECTRO, ("monodomainSolverCoeffs", "verificationModel", "type")) == (
        "manufacturedAnisotropicMonodomainVerifier"
    )
    assert read(case, _ELECTRO, ("monodomainSolverCoeffs", "dimension")) == '"3D"'
    assert read(case, _ELECTRO, ("ecgDomains", "ECG", "ecgSolver")) == "pseudoECG"


def test_an_included_file_sets_keys_at_the_scope_of_its_include_and_the_later_entry_wins(tmp_path):
    case = _cube(tmp_path, {
        "verifier": "type    manufacturedFDAMonodomainVerifier;\n",
        "field": 'conductivity        [ -1 -3 3 0 0 2 0 ] 0.1;\ndimension           "1D";\ntimeCouplingScheme  godunov;\n',
    })
    # Each include follows the entry it overrides, inside the sub-dictionary that holds it.
    assert read(case, _ELECTRO, ("monodomainSolverCoeffs", "verificationModel", "type")) == "manufacturedFDAMonodomainVerifier"
    assert read(case, _ELECTRO, ("monodomainSolverCoeffs", "dimension")) == '"1D"'
    assert read(case, _ELECTRO, ("verifier",)) is None and read(case, _ELECTRO, ("dimension",)) is None


def test_remove_drops_an_entry_from_the_scope_of_the_include(tmp_path):
    case = _cube(tmp_path, {"ecg": "#remove ecgDomains\n"})
    assert read(case, _ELECTRO, ("ecgDomains",)) is None
    assert read(case, _ELECTRO, ("ecgDomains", "ECG", "ecgSolver")) is None
    assert read(case, _ELECTRO, ("myocardiumSolver",)) == "monodomainSolver"


def test_a_missing_mandatory_include_leaves_what_it_could_set_undetermined(tmp_path):
    case = _case(tmp_path, {_ELECTRO: "electroProperties.idealizedTorso"})
    # The top-level `#include "<case>/local/coupling"` comes after these, so it could override them.
    for key_path in [("myocardiumSolver",), ("bidomainSolverCoeffs", "ionicModel"), ("torsoCoupling",)]:
        with pytest.raises(ConfigValueUndetermined, match="local/coupling"):
            read(case, _ELECTRO, key_path)
    # `ecgDomains` follows it, and nothing after it is deferred.
    assert read(case, _ELECTRO, ("ecgDomains", "ECG", "ecgSolver")) == "torsoECG"


def test_the_includes_the_case_writes_settle_every_key(tmp_path):
    case = _case(tmp_path, {_ELECTRO: "electroProperties.idealizedTorso"}, {
        "wall": "sealedHeartBoundary true;\n",
        "coupling": "torsoCoupling leadField;\n",
        "myocardium": "phiERefPoint       (0.06137746404 0.023833610115 0.0039119150485);\nphiEReferenceValue 0;\n",
    })
    assert read(case, _ELECTRO, ("myocardiumSolver",)) == "bidomainSolver"
    assert read(case, _ELECTRO, ("torsoCoupling",)) == "leadField"
    assert read(case, _ELECTRO, ("bidomainSolverCoeffs", "sealedHeartBoundary")) == "true"
    assert read(case, _ELECTRO, ("bidomainSolverCoeffs", "phiEReferenceValue")) == "0"


def test_an_etc_include_is_never_looked_for_and_later_entries_stay_readable(tmp_path):
    case = _case(tmp_path, {"0/activationTime": "activationTime.eikonalCube"})
    assert read(case, "0/activationTime", ("internalField",)) == "uniform -1"
    with pytest.raises(ConfigValueUndetermined, match="#includeEtc"):
        read(case, "0/activationTime", ("boundaryField", "wall", "type"))


def test_a_relative_include_resolves_against_the_including_file_and_foam_case_against_the_case(tmp_path):
    case = _case(tmp_path, {
        "system/controlDict": "controlDict.springSupportedSlab",
        "system/caseParameters": "caseParameters.springSupportedSlab",
        "0/solid/D": "D.springSupportedSlab",
    })
    assert read(case, "system/controlDict", ("kEnds",)) == "1e7"
    # The controlDict's own `endTime $endTime;` follows the include.
    assert read(case, "system/controlDict", ("endTime",)) == "$endTime"
    assert read(case, "0/solid/D", ("deltaT",)) == "1e-05"


def test_a_macro_splices_the_sub_dictionary_it_names(tmp_path):
    case = _case(tmp_path, {_ELECTRO: "electroProperties.leadFieldECG"})
    assert read(case, _ELECTRO, ("ecgDomains", "ECG", "verificationModel", "type")) == "manufacturedLeadFieldECGVerifier"
    assert read(case, _ELECTRO, ("ecgDomains", "ECG", "electrodePositions", "surface1")) == "( -0.997 0.3137 0.6871 )"
