"""What a case's electro files select, read as the C++ reads them, from the native cases kept as fixtures: the root's
model, myocardiumProperties' and the cell model of ionicProperties over its owner file."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.detection import (
    active_tension_export_list, active_tension_model_name, ionic_export_list, ionic_model_names, model_of,
    verification_model_type,
)
from omnidriver.cardiacfoam.electro_files import ACTIVE_TENSION, IONIC, MYOCARDIUM, files_read, read_electro_case

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
CUBE = "manufacturedSolutions/monodomain/cube"
NIEDERER = "benchmarks/NiedererEtAl2011verification/monodomain"


def _edited(tmp_path: Path, case: str, *edits: tuple[str, str, str]) -> Path:
    """A copy of the fixture case with, for each ``(file of constant/, old, new)``, the first ``old`` replaced."""
    root = tmp_path / "case"
    shutil.copytree(TUTORIALS / case, root, symlinks=True)
    for name, old, new in edits:
        path = root / "constant" / name
        text = path.read_text()
        assert old in text, (path, old)
        path.write_text(text.replace(old, new, 1))
    return root


def test_a_tissue_reads_its_myocardium_and_cell_model(tmp_path):
    case = read_electro_case(_edited(
        tmp_path, CUBE, (IONIC, "solver ", 'note "a value with { an unbalanced brace";\nsolver '),
    ))
    assert model_of(case) == "monodomain"
    assert ionic_model_names(case) == ("monodomainFDAManufactured",)
    assert ionic_export_list(case) == ("u1", "u2", "u3")
    assert verification_model_type(case) == "manufacturedAnisotropicMonodomainVerifier"


def test_ionic_properties_wins_over_its_owner_file(tmp_path):
    case = read_electro_case(_edited(
        tmp_path, NIEDERER,
        (MYOCARDIUM, "myocardiumModel     monodomain;", "myocardiumModel     monodomain;\nionicModel Stewart;\ntissue myocyte;"),
        (IONIC, "tissue    epicardialCells;", ""),
    ))
    assert ionic_model_names(case) == ("TNNPcompactBatched",)
    assert case.cell_model()["tissue"] == "myocyte"


def test_ionic_models_blocks_name_one_model_each():
    case = read_electro_case(TUTORIALS / "electrophysiologyProtocols/purkinjeRestitution2D/monodomain")
    assert ionic_model_names(case) == ("Courtemanche", "BuenoOrovio")


def test_an_eikonal_tissue_reads_no_cell_model(tmp_path):
    root = _edited(tmp_path, "benchmarks/NiedererEtAl2011verification/eikonal")
    shutil.copy(TUTORIALS / NIEDERER / "constant" / IONIC, root / "constant" / IONIC)
    case = read_electro_case(root)
    assert model_of(case) == "eikonal"
    assert IONIC not in case.read
    assert ionic_model_names(case) == ()


def test_a_single_cell_reads_its_root_as_the_cell_model_owner_and_its_active_tension():
    case = read_electro_case(TUTORIALS / "electrophysiologyProtocols/singleCell")
    assert model_of(case) == "singleCell"
    assert case.read == ("electroProperties", IONIC, ACTIVE_TENSION)
    assert case.cell_model()["writeAfterTime"] == 0
    assert active_tension_model_name(case) == "LandNiedererTWorld"
    assert active_tension_export_list(case) == ("AV_Ta",)


@pytest.mark.parametrize(
    ("selectors", "read"),
    [
        ({"electroModel": "electrophysiology", "myocardiumModel": "monodomain", "conductionSystem": "yes", "ecg": "no",
          "torsoCoupling": "bath"},
         ("electroProperties", MYOCARDIUM, IONIC, "conductionSystemProperties", "torsoProperties")),
        ({"electroModel": "electrophysiology", "myocardiumModel": "eikonal", "conductionSystem": False, "ecg": True,
          "torsoCoupling": "none"},
         ("electroProperties", MYOCARDIUM, "ecgProperties")),
        ({"electroModel": "singleCell", "activeTension": False}, ("electroProperties", IONIC)),
    ],
)
def test_the_files_read_follow_the_root_and_the_myocardium_model(selectors, read):
    assert files_read(selectors) == read


def test_an_electromechanical_model_reads_active_tension():
    assert ACTIVE_TENSION in files_read({"electroModel": "electrophysiology", "myocardiumModel": "eikonal"}, electromechanical=True)


def test_a_case_without_a_root_has_no_electro_files(tmp_path):
    (tmp_path / "constant").mkdir()
    assert read_electro_case(tmp_path) is None
