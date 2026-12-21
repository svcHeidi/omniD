"""The cardiacFOAM tutorials the tests drive: the checkout ``OMNIDRIVER_NATIVE_TUTORIALS`` supplies, whichever version
it is. Nothing is copied; a test module that imports this fails without it, never skips."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from omnidriver.cardiacfoam.cardiacfoam_plugin import CardiacFoamPlugin

VARIABLE = CardiacFoamPlugin.get_profile().cxx_mapping.source_root_variable
TUTORIALS = Path(os.environ.get(VARIABLE, ""))
if not os.environ.get(VARIABLE) or not (TUTORIALS / "electrophysiologyProtocols").is_dir():
    pytest.fail(
        f"{VARIABLE} must name the tutorials folder of a cardiacFOAM checkout ({os.environ.get(VARIABLE)!r} is not one). "
        "These tests drive its cases and fail without it, never skip.", pytrace=False)
