"""What a case's electro files select, read as the C++ reads them: the root's model, myocardiumProperties' and the cell
model of ionicProperties over its owner file."""

from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.cardiacfoam.detection import (
    active_tension_export_list, active_tension_model_name, ionic_export_list, ionic_model_names, model_of,
    verification_model_type,
)
from omnidriver.cardiacfoam.electro_files import ACTIVE_TENSION, IONIC, MYOCARDIUM, files_read, read_electro_case

_HEADER = "FoamFile{ version 2.0; format ascii; class dictionary; object x; }\n"
_TISSUE_ROOT = "electroModel electrophysiology;\ntorsoCoupling none;\nconductionSystem no;\necg no;\n"


def _case(root: Path, **files: str) -> Path:
    (root / "constant").mkdir(parents=True)
    for name, text in files.items():
        (root / "constant" / name).write_text(_HEADER + text)
    return root


def test_a_tissue_reads_its_myocardium_and_cell_model(tmp_path):
    case = read_electro_case(_case(
        tmp_path, electroProperties=_TISSUE_ROOT,
        myocardiumProperties="myocardiumModel monodomain;\nverificationModel { type manufacturedFDAMonodomainVerifier; }\n",
        ionicProperties='note "a value with { an unbalanced brace";\nionicModel TNNP;\noutputVariables { export (Vm Cai); }\n',
    ))
    assert model_of(case) == "monodomain"
    assert ionic_model_names(case) == ("TNNP",)
    assert ionic_export_list(case) == ("Vm", "Cai")
    assert verification_model_type(case) == "manufacturedFDAMonodomainVerifier"


def test_ionic_properties_wins_over_its_owner_file(tmp_path):
    case = read_electro_case(_case(
        tmp_path, electroProperties=_TISSUE_ROOT,
        myocardiumProperties="myocardiumModel monodomain;\nionicModel Stewart;\ntissue myocyte;\n",
        ionicProperties="ionicModel TNNP;\n",
    ))
    assert ionic_model_names(case) == ("TNNP",)
    assert case.cell_model()["tissue"] == "myocyte"


def test_ionic_models_blocks_name_one_model_each(tmp_path):
    case = read_electro_case(_case(
        tmp_path, electroProperties=_TISSUE_ROOT, myocardiumProperties="myocardiumModel bidomain;\n",
        ionicProperties="ionicModels { left { cellZone l; ionicModel TNNP; } right { cellZone r; ionicModel Stewart; } }\n",
    ))
    assert ionic_model_names(case) == ("TNNP", "Stewart")


def test_an_eikonal_tissue_reads_no_cell_model(tmp_path):
    case = read_electro_case(_case(
        tmp_path, electroProperties=_TISSUE_ROOT, myocardiumProperties="myocardiumModel eikonal;\n",
        ionicProperties="ionicModel TNNP;\n",
    ))
    assert IONIC not in case.read
    assert ionic_model_names(case) == ()


def test_a_single_cell_reads_its_root_as_the_cell_model_owner_and_its_active_tension(tmp_path):
    case = read_electro_case(_case(
        tmp_path, electroProperties="electroModel singleCell;\nactiveTension yes;\nwriteAfterTime 0;\n",
        ionicProperties="ionicModel TWorld;\n",
        activeTensionProperties="activeTensionModel LandNiedererTWorld;\noutputVariables { export (Ta); }\n",
    ))
    assert model_of(case) == "singleCell"
    assert case.read == ("electroProperties", IONIC, ACTIVE_TENSION)
    assert case.cell_model()["writeAfterTime"] == 0
    assert active_tension_model_name(case) == "LandNiedererTWorld"
    assert active_tension_export_list(case) == ("Ta",)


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


def test_an_electromechanical_model_reads_active_tension(tmp_path):
    assert ACTIVE_TENSION in files_read({"electroModel": "electrophysiology", "myocardiumModel": "eikonal"}, electromechanical=True)


def test_a_case_without_a_root_has_no_electro_files(tmp_path):
    assert read_electro_case(_case(tmp_path)) is None
