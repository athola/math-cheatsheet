"""Decide what a missing ``lean`` binary means for a test that needs it."""

from __future__ import annotations

import os
import shutil

import pytest


def require_lean() -> None:
    """Skip the calling test when ``lean`` is not on PATH, or fail it in CI.

    The CI job that installs Lean sets ``REQUIRE_LEAN=1``. There a missing
    toolchain means the install broke, and a skip would hide it.
    """
    if shutil.which("lean") is not None:
        return
    if os.environ.get("REQUIRE_LEAN") == "1":
        pytest.fail("REQUIRE_LEAN=1 but lean is not on PATH")
    pytest.skip("lean toolchain not installed; skipping cross-language e2e")
