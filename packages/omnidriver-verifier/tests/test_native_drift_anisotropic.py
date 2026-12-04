"""Gate 2 for the anisotropic problem: what it declares, and the parameters cardiac-mms states for it, equal what
cardiacFOAM's code and case files say, read from verbatim snippets of them.

What it shares with the FDA problem (the ionic model, the solver's equation, the units, the wall, the norm) is read
from the FDA fixtures through the FDA gate's own checks, as are the studies' rows of this problem's verifier; the
conductivity and the verifier's configuration are read from the snippets in ``fixtures/cardiacfoam_anisotropic``.
The reference header (the fields, the exact solution and the source) is cardiac-mms' own to check.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import test_native_drift as fda
from omnidriver.verifier.problem import load_problem

FIXTURES = Path(__file__).parent / "fixtures" / "cardiacfoam_anisotropic"
# The snippets here and the FDA gate's of the same native file hold different lines, so they are keyed apart.
OWN_KEY = "anisotropic:"
VERIFIER = OWN_KEY + "src/verificationModels/monodomainVerification/manufacturedAnisotropicMonodomainVerifier.C"
ELECTRO = OWN_KEY + f"{fda.CASE}/constant/electroProperties"
OWN = (VERIFIER, ELECTRO)
# OpenFOAM's symmTensor components in storage order, and the conductivity entries the data names them by.
SYMM_TENSOR = ("xx", "xy", "xz", "yy", "yz", "zz")


def _snippets() -> dict[str, str]:
    return {**fda._snippets(), **{name: (FIXTURES / name.removeprefix(OWN_KEY)).read_text() for name in OWN}}


def drift(snippets: dict[str, str], problem: dict) -> list[str]:
    commit = problem["native"]["cardiacfoam"]["commit"]
    found = []

    constants = dict(fda._statements(fda._body(snippets[fda.IONIC], commit)))
    betas = [rhs for lhs, rhs in fda._statements(fda._body(snippets[fda.IONIC], commit)) if lhs == "CONSTANTS[Beta]"]
    if float(constants["CONSTANTS[Cm]"]) != problem["parameters"]["Cm"]:
        found.append("ionic Cm")
    if float(constants["CONSTANTS[Chi]"]) != problem["parameters"]["chi"]:
        found.append("ionic Chi")
    # The verifier reads Beta from the 3D ionic model, the last of the three the model sets.
    if float(betas[-1]) != problem["parameters"]["Beta"]:
        found.append("ionic Beta")
    unknown = problem["pde"]["unknown"]
    if float(constants[f"RATES[{unknown}]"]) != 0 or problem["cell_model"]["inputs"] != [unknown]:
        found.append("cell model integrates V")
    for state, rate in problem["cell_model"]["rates"].items():
        if not fda._same(constants[f"RATES[{state}]"], rate):
            found.append(f"rate {state}")
    if not fda._same(constants["ALGEBRAIC[Iion]"], problem["cell_model"]["Iion"]):
        found.append("Iion")
    found += fda._pde_drift(snippets, problem, commit)
    found += fda._units_drift(snippets, problem, commit)
    found += fda._boundary_drift(snippets, problem, commit)
    found += fda._domain_drift(snippets, problem, commit)
    found += fda._time_drift(snippets, problem, commit)
    found += fda._norms_drift({**snippets, fda.VERIFIER: snippets[VERIFIER]}, problem, commit)
    found += _configuration_drift(snippets, problem, commit)
    found += _ladder_drift(snippets, problem, commit)
    return found


def _configuration_drift(snippets: dict[str, str], problem: dict, commit: str) -> list[str]:
    found = []
    native = problem["native"]["cardiacfoam"]
    electro = {line.split()[0]: line.split()[-1].rstrip(";") for line in fda._body(snippets[ELECTRO], commit)}
    conductivity = next(line for line in fda._body(snippets[ELECTRO], commit) if line.split()[0] == "conductivity")
    entries = [float(v) for v in conductivity.split("(")[1].split(")")[0].split()]
    if entries != [problem["parameters"][f"sigma_{entry}"] for entry in SYMM_TENSOR]:
        found.append("conductivity")
    if (float(electro["chi"]), float(electro["cm"])) != (problem["parameters"]["chi"], problem["parameters"]["Cm"]):
        found.append("electroProperties chi/cm")
    if electro["type"] != native["verification_model"]:
        found.append("verifier type")
    if electro["dimension"].strip('"') != f"{problem['dimensions'][0]}D" or len(problem["dimensions"]) != 1:
        found.append("dimension")

    verifier = " ".join(" ".join(fda._body(snippets[VERIFIER], commit)).split())
    family = f'model.verificationFamily() != "{native["ionic_model"]}"'
    if family not in verifier or f"model.geometricDimension() != {problem['dimensions'][0]}" not in verifier:
        found.append("verifier configuration")
    box = problem["domain"]["box"]
    if (box != [[0, 1]] * 3 or "unitMin(vector::zero)" not in verifier or "unitMax(vector::one)" not in verifier
            or "mag(bounds.min() - unitMin) > cubeTolerance" not in verifier
            or "mag(bounds.max() - unitMax) > cubeTolerance" not in verifier):
        found.append("verifier domain")
    return found


def _ladder_drift(snippets: dict[str, str], problem: dict, commit: str) -> list[str]:
    """The hex and tet studies' rows of this verifier (one 3D row per hex level, two tet rows per level, one per
    gradient scheme): tensor, cells and dt."""
    found = []
    parameters = problem["parameters"]
    wanted = [parameters[f"sigma_{entry}"] for entry in SYMM_TENSOR]

    hex_rows = fda._study_rows(snippets[fda.SWEEP], problem, commit)
    hex_ladder = problem["refinement"]["hex"]
    if not hex_rows:
        found.append("hex verifier")
    if any(row[fda.CONDUCTIVITY]["value"] != wanted for row in hex_rows):
        found.append("hex conductivity")
    levels = [(row["dimension"], row["numberCells"], row[fda.DELTA_T]) for row in hex_rows]
    if levels != [(f"{d}D", n, dt) for d in hex_ladder["dimensions"]
                  for n, dt in zip(hex_ladder["cells_per_axis"], hex_ladder["dt"])]:
        found.append("hex refinement")

    tet = problem["refinement"]["tet"]
    tet_rows = fda._study_rows(snippets[fda.TET_SWEEP], problem, commit)
    if not tet_rows:
        found.append("tet verifier")
    if any(row[fda.CONDUCTIVITY]["value"] != wanted for row in tet_rows):
        found.append("tet conductivity")
    ladder = dict(zip(tet["cells_per_axis"], tet["dt"]))
    if (list(dict.fromkeys(row["tetNumberCells"] for row in tet_rows)) != tet["cells_per_axis"]
            or any(ladder[row["tetNumberCells"]] != row[fda.DELTA_T] for row in tet_rows)):
        found.append("tet refinement")
    if not fda.tet_mesh_size_is_one_over_n(snippets, problem, commit):
        found.append("tet mesh size")
    return found


def test_the_problem_data_matches_cardiacfoam():
    assert drift(_snippets(), load_problem("anisotropic_monodomain")) == []


@pytest.mark.parametrize(
    ("snippet", "old", "new", "reported"),
    [
        (ELECTRO, "0.106875 -0.0084931 -0.022561 0.116682", "0.106875 -0.022561 -0.0084931 0.116682", "conductivity"),
        (ELECTRO, "] 3;", "] 4;", "electroProperties chi/cm"),
        (ELECTRO, "manufacturedAnisotropicMonodomainVerifier", "manufacturedFDAMonodomainVerifier", "verifier type"),
        (ELECTRO, '"3D"', '"2D"', "dimension"),
        (VERIFIER, "model.geometricDimension() != 3", "model.geometricDimension() != 2", "verifier configuration"),
        (VERIFIER, "vector::one", "vector(2, 2, 2)", "verifier domain"),
        (VERIFIER, "& centres = mesh.C()", "& centres = mesh.Cf()", "norm points"),
        (VERIFIER, "u2Norms =", "u3Norms =", "norm fields"),
        (fda.SWEEP, "0.0398782", "0.0398", "hex conductivity"),
        (fda.SWEEP, "0.000140174, 0.000140174]", "0.000140174, 0.000140]", "hex refinement"),
        (fda.TET_SWEEP, "-0.0130256", "-0.0130", "tet conductivity"),
        (fda.TET_SWEEP, '"tetNumberCells": [10, 10', '"tetNumberCells": [10, 12', "tet refinement"),
        (fda.TET_GEO, "MeshSizeMin = lc;", "MeshSizeMin = lc/2;", "tet mesh size"),
        (fda.IONIC, "CONSTANTS[Beta] = -8.6", "CONSTANTS[Beta] = -8.7", "ionic Beta"),
        (fda.IONIC, "pow(STATES[u2], 3)", "pow(STATES[u2], 2)", "rate u2"),
    ],
)
def test_a_changed_snippet_is_reported(snippet, old, new, reported):
    snippets = _snippets()
    assert old in snippets[snippet]
    snippets[snippet] = snippets[snippet].replace(old, new, 1)
    assert drift(snippets, load_problem("anisotropic_monodomain")) == [reported]


@pytest.mark.parametrize(
    ("block", "key", "value", "reported"),
    [
        ("parameters", "sigma_xy", 0.0084931, "conductivity"),
        ("parameters", "Beta", -8.7, "ionic Beta"),
        (("native", "cardiacfoam"), "ionic_model", "x", "verifier configuration"),
    ],
)
def test_a_changed_datum_is_reported(block, key, value, reported):
    problem = load_problem("anisotropic_monodomain")
    container = problem
    for part in block if isinstance(block, tuple) else (block,):
        container = container[part]
    container[key] = value
    assert reported in drift(_snippets(), problem)
