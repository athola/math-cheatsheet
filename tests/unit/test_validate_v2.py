"""Tests for the rule matching in experiments/validation/validate_v2.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "experiments" / "validation" / "validate_v2.py"


def _validator():
    spec = importlib.util.spec_from_file_location("validate_v2", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.V2Validator()


def test_associativity_to_commutativity_uses_its_rule():
    """The verdict was already False, but from the 50% default, not from Rule 4."""
    predicted, confidence, reasoning = _validator().predict_v2("(x*y)*z = x*(y*z)", "x*y = y*x")
    assert (predicted, confidence) == (False, 0.95)
    assert reasoning.startswith("Rule 4")


def test_all_sample_cases_still_pass():
    assert _validator().run_validation()["accuracy"] == 1.0
