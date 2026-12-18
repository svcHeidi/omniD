"""Every record whose case keeps variants (``constant/<file>.<variant>`` beside a tracked link), planned
``--strict`` on its fixture case: the staged links are the ones the case's ``Allrun`` makes for the same options,
defaults included. Nothing runs a solver."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from omnidriver.core.plugin_interface import load_plugin_context
from omnidriver.core.strict_planning import strict_plan

TUTORIALS = Path(__file__).resolve().parent / "fixtures" / "tutorials"
ELECTRO, MYOCARDIUM, IONIC, TORSO, ECG = (
    f"constant/{name}Properties" for name in ("electro", "myocardium", "ionic", "torso", "ecg")
)
LEAD_FIELD = "manufacturedSolutions/leadFieldECG"

#: (record, study, the links the Allrun makes for those options).
VARIANTS = [
    ("niederer2011Bidomain", {}, {MYOCARDIUM: "myocardiumProperties.equal"}),
    ("niederer2011Bidomain", {"conductivity": "published"}, {MYOCARDIUM: "myocardiumProperties.published"}),
    ("ionicHeterogeneity", {}, {IONIC: "ionicProperties.default"}),
    ("ionicHeterogeneity", {"variant": "overrides"}, {IONIC: "ionicProperties.overrides"}),
    ("manufacturedBathBidomain", {}, {TORSO: "torsoProperties.groundElectrode"}),
    ("manufacturedBathBidomain", {"variant": "electrodePair"}, {TORSO: "torsoProperties.electrodePair"}),
    ("manufacturedBathBidomainShell", {}, {TORSO: "torsoProperties.insulated"}),
    ("manufacturedBathBidomainShell", {"outer": "grounded"}, {TORSO: "torsoProperties.grounded"}),
    ("manufacturedMonodomainShell", {}, {ELECTRO: "electroProperties.noECG"}),
    ("manufacturedMonodomainShell", {"ecg": True}, {ELECTRO: "electroProperties.pseudoECG"}),
    ("manufacturedEikonalShell", {}, {ELECTRO: "electroProperties.noECG"}),
    ("manufacturedEikonalShell", {"ecg": True}, {ELECTRO: "electroProperties.eikonalECG"}),
    ("manufacturedEikonal1D3DSphere", {}, {ELECTRO: "electroProperties.graph"}),
    ("manufacturedEikonal1D3DSphere", {"seedProfile": "exact"}, {ELECTRO: "electroProperties.noGraph"}),
    ("manufacturedEikonal1D3DSphere", {"axes": [1, 2, 1]}, {ELECTRO: "electroProperties.noGraph"}),
    (
        "manufacturedMonodomainPseudoECG", {},
        {MYOCARDIUM: "myocardiumProperties.anisotropic", ELECTRO: "electroProperties.pseudoECG"},
    ),
    (
        "manufacturedMonodomainPseudoECG", {"field": "fda", "dimension": "2D"},
        {MYOCARDIUM: "myocardiumProperties.fda", ELECTRO: "electroProperties.noECG"},
    ),
    (
        "manufacturedEikonalECG", {},
        {MYOCARDIUM: "myocardiumProperties.rotated", ELECTRO: "electroProperties.eikonalECG", ECG: "ecgProperties.five"},
    ),
    (
        "manufacturedEikonalECG", {"conductivity": "axis", "electrodes": "all"},
        {MYOCARDIUM: "myocardiumProperties.axis", ELECTRO: "electroProperties.eikonalECG", ECG: "ecgProperties.all"},
    ),
    ("manufacturedEikonalECG", {"dimension": "2D"}, {ELECTRO: "electroProperties.noECG"}),
    (
        "manufacturedLeadFieldECG", {},
        {
            MYOCARDIUM: "myocardiumProperties.monodomain.anisotropic", IONIC: "ionicProperties.monodomain",
            TORSO: "torsoProperties.slab",
        },
    ),
    (
        "manufacturedLeadFieldECG", {"myocardium": "bidomain"},
        {MYOCARDIUM: "myocardiumProperties.bidomain.anisotropic", IONIC: "ionicProperties.bidomain"},
    ),
    (
        "manufacturedLeadFieldECG", {"conductivity": "isotropic"},
        {MYOCARDIUM: "myocardiumProperties.monodomain.isotropic", IONIC: "ionicProperties.monodomain"},
    ),
    (
        "manufacturedLeadFieldECG", {"conductivity": "unequal", "myocardium": "bidomain"},
        {MYOCARDIUM: "myocardiumProperties.bidomain.unequal", IONIC: "ionicProperties.bidomain"},
    ),
    ("manufacturedLeadFieldECG", {"problem": "wallCurrent"}, {TORSO: "torsoProperties.slab"}),
    ("manufacturedLeadFieldECG", {"problem": "layered"}, {TORSO: "torsoProperties.layered"}),
    ("manufacturedLeadFieldECG", {"problem": "layered", "alpha": 0.02}, {TORSO: "torsoProperties.layered"}),
    ("manufacturedLeadFieldECG", {"problem": "layered", "alpha": 0}, {TORSO: "torsoProperties.layeredInsulated"}),
]


def _plan(record: str, study: dict, tmp_path: Path, *, cases_root: Path = TUTORIALS) -> Path:
    """The case ``plan --strict`` stages and commits."""
    strict_plan(
        record, overrides={"cases_root": str(cases_root), **study},
        scratch_root=tmp_path / "scratch", driver_context=load_plugin_context("cardiacfoam"),
    )
    return tmp_path / "scratch" / "records" / record


def _id(value) -> str | None:
    return ",".join(f"{key}={item}" for key, item in value.items()) or "defaults" if isinstance(value, dict) else None


@pytest.mark.parametrize(("record", "study", "links"), VARIANTS, ids=_id)
def test_a_plan_links_each_variant_as_the_allrun_does(record, study, links, tmp_path):
    case = _plan(record, study, tmp_path)
    assert {document: os.readlink(case / document) for document in links} == links


def test_a_tree_an_allrun_left_re_pointed_plans_its_defaults(tmp_path):
    cases = tmp_path / "cases"
    shutil.copytree(TUTORIALS / LEAD_FIELD, cases / LEAD_FIELD, symlinks=True)
    for document, variant in ((MYOCARDIUM, "bidomain.isotropic"), (IONIC, "bidomain")):
        link = cases / LEAD_FIELD / document
        link.unlink()
        link.symlink_to(f"{link.name}.{variant}")

    case = _plan("manufacturedLeadFieldECG", {}, tmp_path, cases_root=cases)

    assert os.readlink(case / MYOCARDIUM) == "myocardiumProperties.monodomain.anisotropic"
    assert os.readlink(case / IONIC) == "ionicProperties.monodomain"


def test_a_study_key_of_a_linked_document_is_written_to_the_variant_it_links(tmp_path):
    case = _plan("niederer2011Bidomain", {"conductivity": "published", f"{MYOCARDIUM}:chi": 123456.0}, tmp_path)

    assert os.readlink(case / MYOCARDIUM) == "myocardiumProperties.published"
    assert "123456" in (case / "constant/myocardiumProperties.published").read_text()
    assert "123456" not in (case / "constant/myocardiumProperties.equal").read_text()
    native = TUTORIALS / "benchmarks/NiedererEtAl2011verification/bidomain/constant/myocardiumProperties.published"
    assert "123456" not in native.read_text()


def test_a_variant_the_case_does_not_keep_is_refused_naming_the_ones_it_keeps(tmp_path):
    with pytest.raises(Exception, match="equal.*published|published.*equal"):
        _plan("niederer2011Bidomain", {"conductivity": "measured"}, tmp_path)
