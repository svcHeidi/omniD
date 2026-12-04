"""What the utilities write comes from the records, and the guidance is package data, read without a source checkout."""

from omnidriver.cond2cardiac import Cond2CardiacPlugin


def test_generated_output_globs_come_from_the_records() -> None:
    globs = Cond2CardiacPlugin().get_generated_output_globs(None, {})

    assert "0/Conductivity" in globs
    assert "constant/polyMesh/sets/LVEndoFaces" in globs
    assert "0/phiRV" in globs, "an output written only under some settings is still not an input"


def test_guidance_is_read_from_the_package() -> None:
    (item,) = Cond2CardiacPlugin().get_agent_guidance()

    assert item["title"]
    assert "idealizedHeart/mesh" in item["text"]
    assert "system/<utility>Dict:<dotted.key>" in item["text"]
