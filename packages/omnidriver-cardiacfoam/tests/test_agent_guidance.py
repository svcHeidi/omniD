"""cardiacFOAM's agent guidance is package data, served without a source checkout."""
from __future__ import annotations

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin


def test_the_guidance_is_read_from_the_package():
    (item,) = CardiacFoamPlugin().get_agent_guidance()
    assert item["title"] and "purkinjeGraph" in item["text"]
