"""A problem's mathematics is read from a cardiac-mms checkout, so every test here needs one: a missing checkout
fails the suite rather than skipping what would have been checked against it."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from omnidriver.verifier.mms import MMS_ROOT_ENV


@pytest.fixture(scope="session", autouse=True)
def mms_root() -> Path:
    root = os.environ.get(MMS_ROOT_ENV)
    if not root or not (Path(root) / "fda_monodomain_mms.py").is_file():
        pytest.fail(
            f"{MMS_ROOT_ENV} must name a cardiac-mms checkout ({root!r} does not): git clone --branch v1 "
            f"https://github.com/svcHeidi/cardiac-mms, then export {MMS_ROOT_ENV}=<the clone>. These tests fail "
            "without it, never skip.", pytrace=False)
    return Path(root)
