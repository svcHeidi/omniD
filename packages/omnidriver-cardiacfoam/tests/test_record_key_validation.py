"""``record_key_validation.record_key_validator`` against the checked-in catalog
data, with no case on disk; ``test_record_key_validation_native.py`` runs it
against a real native case.
"""

from __future__ import annotations

import pytest

from omnidriver.core.tutorial_records import TutorialRecordError
from omnidriver.cardiacfoam.record_key_validation import record_key_validator


# ---------------------------------------------------------------------------
# Rule 1: the cardiacFOAM electro files and constant/physicsProperties, checked
# against the catalog.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "document", ["constant/ionicProperties", "constant/electroProperties", "constant/myocardiumProperties"],
)
def test_a_cell_model_key_validates_in_every_file_the_cell_model_reads(document):
    value_kind, validated = record_key_validator(document, ("singleCellStimulus", "stim_amplitude"), 0.4)
    assert value_kind == "scalar"
    assert validated is True


def test_a_key_of_the_ecg_file_is_not_accepted_in_the_files_the_cell_model_reads():
    for document in ("constant/ionicProperties", "constant/electroProperties", "constant/myocardiumProperties"):
        with pytest.raises(TutorialRecordError) as excinfo:
            record_key_validator(document, ("ECG", "ecgSolver"), "pseudoECG")
        assert excinfo.value.code == "unknown_key"


def test_catalogued_myocardium_properties_key_validates_true():
    value_kind, validated = record_key_validator(
        "constant/myocardiumProperties", ("conductivitySource",), "uniform",
    )
    assert value_kind == "enum"
    assert validated is True


def test_a_selector_validates_in_the_file_that_holds_it():
    assert record_key_validator("constant/electroProperties", ("electroModel",), "singleCell") == ("enum", True)
    assert record_key_validator("constant/myocardiumProperties", ("myocardiumModel",), "monodomain") == ("enum", True)


def test_catalogued_physics_properties_key_validates_true():
    value_kind, validated = record_key_validator(
        "constant/physicsProperties", ("type",), "electroModel",
    )
    assert value_kind == "enum"
    assert validated is True


def test_misspelled_ionic_properties_key_is_refused_by_name():
    with pytest.raises(TutorialRecordError) as excinfo:
        record_key_validator(
            "constant/ionicProperties", ("singleCellStimulus", "stim_amplitud"), 0.4,
        )
    message = str(excinfo.value)
    assert "constant/ionicProperties" in message
    assert "stim_amplitud" in message
    assert excinfo.value.code == "unknown_key"


def test_an_ecg_domain_key_validates_at_the_top_level_under_its_instance_label():
    """``ECG`` is the case's own label for one domain of ecgProperties."""
    value_kind, validated = record_key_validator(
        "constant/ecgProperties", ("ECG", "ecgSolver"), "pseudoECG",
    )
    assert value_kind == "enum"
    assert validated is True


def test_an_ecg_domain_key_nested_under_another_block_is_refused():
    """The solver reads each domain's entry at the top level of ecgProperties: a study that nests it in a block
    would change nothing."""
    with pytest.raises(TutorialRecordError) as excinfo:
        record_key_validator(
            "constant/ecgProperties", ("verificationModel", "ECG", "ecgSolver"), "pseudoECG",
        )
    assert excinfo.value.code == "unknown_key"


def test_a_block_the_file_does_not_declare_around_a_catalogued_key_is_refused():
    with pytest.raises(TutorialRecordError):
        record_key_validator(
            "constant/ionicProperties",
            ("bogusBlock", "singleCellStimulus", "stim_amplitude"),
            0.4,
        )


def test_a_value_of_the_wrong_kind_is_refused():
    with pytest.raises(ValueError) as excinfo:
        record_key_validator(
            "constant/ionicProperties",
            ("singleCellStimulus", "stim_amplitude"),
            "not-a-number",
        )
    assert "scalar" in str(excinfo.value)


def test_a_dynamic_path_binding_is_checked_against_its_declared_domain():
    """ionicConstantOverrides.<scope> has a closed domain: in-domain validates, out-of-domain refused."""
    value_kind, validated = record_key_validator(
        "constant/ionicProperties",
        ("ionicConstantOverrides", "global", "scale", "gNa"),
        1.1,
    )
    assert validated is True
    assert value_kind == "scalar"

    with pytest.raises(ValueError):
        record_key_validator(
            "constant/ionicProperties",
            ("ionicConstantOverrides", "not_a_real_scope", "scale", "gNa"),
            1.1,
        )


@pytest.mark.parametrize("value", [{"xMax": 0.01}, {"xMin": 0}, {}])
def test_a_whole_patch_map_validates_member_by_member(value):
    """An empty map is real: ``groundPatches {}`` is the native electrodePair state."""
    for name in ("groundPatches", "surfaceCurrentPatches"):
        assert record_key_validator(
            "constant/torsoProperties", (name,), value,
        ) == ("mapping", True)


def test_a_patch_map_member_of_the_wrong_kind_is_refused_by_name():
    with pytest.raises(ValueError) as excinfo:
        record_key_validator(
            "constant/torsoProperties", ("groundPatches",), {"xMin": "zero"},
        )
    assert "groundPatches.xMin" in str(excinfo.value)


def test_a_map_at_a_key_with_no_catalogued_members_is_refused():
    with pytest.raises(TutorialRecordError) as excinfo:
        record_key_validator(
            "constant/torsoProperties", ("groundPatchez",), {"xMin": 0},
        )
    assert "groundPatchez" in str(excinfo.value)


# ---------------------------------------------------------------------------
# Rule 2: any other document under system/ -- accepted, validated=False.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, expected_kind",
    [
        (True, "boolean"),
        (5, "integer"),
        (1e-5, "scalar"),
        # "word" refuses whitespace, so a whitespace-containing string is "string".
        ("80 80 80", "string"),
        ("Gauss linear", "string"),
        ("leastSquares", "word"),
        ((40, 6, 14), "integer_list"),
        ([40, 6, 14], "integer_list"),
        ((1.5, 2.5), "scalar_list"),
    ],
)
def test_system_document_key_accepted_unvalidated(value, expected_kind):
    value_kind, validated = record_key_validator(
        "system/controlDict", ("someKey",), value,
    )
    assert validated is False
    assert value_kind == expected_kind


def test_a_catalogued_control_dict_key_is_validated_by_kind_and_bounds():
    assert record_key_validator("system/controlDict", ("deltaT",), 1e-5) == ("scalar", True)
    with pytest.raises(ValueError, match="must be a number"):
        record_key_validator("system/controlDict", ("deltaT",), "abc")
    with pytest.raises(ValueError, match="must be more than 0"):
        record_key_validator("system/controlDict", ("deltaT",), 0)
    assert record_key_validator("system/controlDict", ("endTime",), 0.2) == ("scalar", True)


@pytest.mark.parametrize(("document", "key_path"), [
    ("constant/myocardiumProperties", ("chi",)),
    ("constant/myocardiumProperties", ("cm",)),
    ("constant/conductionSystemProperties", ("his", "chi")),
    ("constant/conductionSystemProperties", ("his", "cm")),
])
def test_surface_to_volume_ratio_and_capacitance_are_positive(document, key_path):
    assert record_key_validator(document, key_path, 0.5) == ("scalar", True)
    for value in (0, -1):
        with pytest.raises(ValueError, match="must be more than 0") as caught:
            record_key_validator(document, key_path, value)
        assert (caught.value.code, caught.value.rule) == ("catalog_rule", {"exclusive_minimum": 0})


def test_a_number_spelled_as_text_is_read_and_a_directive_is_left_to_openfoam():
    assert record_key_validator("system/controlDict", ("deltaT",), "1e-5") == ("scalar", True)
    with pytest.raises(ValueError, match="must be more than 0"):
        record_key_validator("system/controlDict", ("deltaT",), "0")
    for computed in ("$dt", '#eval{ 2*$dt }', '#calc "2*$dt"'):
        assert record_key_validator("system/controlDict", ("deltaT",), computed) == ("scalar", True)
    assert record_key_validator("constant/prePacingProperties", ("maxBeats",), "5") == ("integer", True)
    with pytest.raises(ValueError, match="must be an integer"):
        record_key_validator("constant/prePacingProperties", ("maxBeats",), "5.5")


def test_a_control_dict_key_the_catalogue_lacks_is_written_as_asked():
    assert record_key_validator("system/controlDict", ("writePrecision",), 8) == ("integer", False)


def test_pre_pacing_keys_are_validated_at_the_root_and_in_a_region_block():
    document = "constant/prePacingProperties"
    assert record_key_validator(document, ("maxBeats",), 5) == ("integer", True)
    assert record_key_validator(document, ("regions", "epicardialCells", "tolerance"), 1e-3) == ("scalar", True)
    assert record_key_validator(document, ("singleCellStimulus", "stim_start"), 20) == ("scalar", True)
    assert record_key_validator(document, ("singleCellStimulus",), {"stim_start": 0}) == ("mapping", True)
    assert record_key_validator(document, ("regions", "epicardialCells", "singleCellStimulus"), {"nstim2": 0}) == ("mapping", True)
    with pytest.raises(ValueError, match="singleCellStimulus.stim_start does not fit"):
        record_key_validator(document, ("singleCellStimulus",), {"stim_start": "soon"})
    with pytest.raises(TutorialRecordError, match="singleCellStimulus.stim_startt"):
        record_key_validator(document, ("singleCellStimulus",), {"stim_startt": 0})
    with pytest.raises(ValueError, match="must be an integer"):
        record_key_validator(document, ("regions", "epicardialCells", "maxBeats"), "many")
    with pytest.raises(ValueError, match="not a valid word|whitespace"):
        record_key_validator(document, ("regions", "not a name", "maxBeats"), 5)
    with pytest.raises(TutorialRecordError, match="prePacingProperties"):
        record_key_validator(document, ("maxBeatz",), 5)


def test_system_block_mesh_dict_hex_cell_counts_is_unvalidated():
    """A direct ``document:key`` study naming this key with pre-joined text."""
    value_kind, validated = record_key_validator(
        "system/blockMeshDict", ("hex_cell_counts",), "200 30 70",
    )
    assert value_kind == "string"
    assert validated is False


def test_system_block_mesh_dict_hex_cell_counts_tuple_is_unvalidated():
    """The typed shape ``block_mesh_resolution_axis`` produces."""
    value_kind, validated = record_key_validator(
        "system/blockMeshDict", ("hex_cell_counts",), (200, 30, 70),
    )
    assert value_kind == "integer_list"
    assert validated is False


# ---------------------------------------------------------------------------
# Rule 3: anything else -- refused by name, so a typo can never slip through
# as "unvalidated".
# ---------------------------------------------------------------------------


def test_a_near_miss_document_name_is_refused_not_treated_as_unvalidated():
    with pytest.raises(TutorialRecordError) as excinfo:
        record_key_validator("constant/electroPropertie", ("electroModel",), "x")
    message = str(excinfo.value)
    assert "constant/electroPropertie" in message


def test_an_unrelated_document_is_refused():
    with pytest.raises(TutorialRecordError):
        record_key_validator("constant/mesh.json", ("cells",), 5)


def test_every_record_declares_how_omnidriver_check_exercises_it():
    from omnidriver.cardiacfoam.records import TUTORIAL_RECORDS

    assert all(record.conformance is not None for record in TUTORIAL_RECORDS.values())
    quantity = TUTORIAL_RECORDS["niederer2011"].conformance.quantity
    assert quantity.reference.name == "niederer2011.json" and not quantity.reference.is_absolute()


def test_a_case_variable_is_written_as_asked_and_unvalidated():
    """cardiacFOAM's key check skips a keyword beginning with ``_`` at any depth (the reviewed ``case_variables``)."""
    assert record_key_validator(
        "constant/electroProperties", ("_leadFieldVerifier", "reference"), "layered",
    ) == ("word", False)
