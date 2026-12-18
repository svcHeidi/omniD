"""The predictor on a case it cannot read, which no plan reaches: it predicts nothing and never raises. Each case is
a fixture copied with one edit; the pipeline over the records is ``test_record_artifacts``."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.artifacts_predictor import predict_cardiac_artifacts

ROTOR = Path(__file__).resolve().parent / "fixtures" / "tutorials" / "electrophysiologyProtocols" / "rotorInstability"


def _without_a_root(case: Path) -> None:
    (case / "constant" / "electroProperties").unlink()


def _with_an_unknown_model(case: Path) -> None:
    path = case / "constant" / "myocardiumProperties"
    edited = re.sub(r"myocardiumModel\s+monodomain;", "myocardiumModel totallyMadeUp;", path.read_text(), count=1)
    assert edited != path.read_text()
    path.write_text(edited)


@pytest.mark.parametrize("edit", [_without_a_root, _with_an_unknown_model])
def test_a_case_the_predictor_cannot_read_predicts_nothing_and_never_raises(edit, tmp_path):
    case = Path(shutil.copytree(ROTOR, tmp_path / "case", symlinks=True))
    edit(case)
    assert predict_cardiac_artifacts(case, None) == ()
