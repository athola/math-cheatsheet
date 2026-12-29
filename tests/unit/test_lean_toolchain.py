"""Tests for the helper that turns a missing Lean toolchain into a skip or a failure."""

from __future__ import annotations

import pytest
from lean_toolchain import require_lean


@pytest.fixture
def no_lean(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("REQUIRE_LEAN", raising=False)


def test_missing_lean_skips_locally(no_lean):
    with pytest.raises(pytest.skip.Exception, match="not installed"):
        require_lean()


def test_missing_lean_fails_when_required(no_lean, monkeypatch):
    monkeypatch.setenv("REQUIRE_LEAN", "1")
    with pytest.raises(pytest.fail.Exception, match="not on PATH"):
        require_lean()


def test_present_lean_lets_the_test_run(no_lean, monkeypatch, tmp_path):
    lean = tmp_path / "lean"
    lean.write_text("#!/bin/sh\n")
    lean.chmod(0o755)
    monkeypatch.setenv("REQUIRE_LEAN", "1")
    require_lean()
