"""Tests for the rule matching in experiments/validation/validate_v2.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "experiments" / "validation" / "validate_v2.py"


def _module():
    spec = importlib.util.spec_from_file_location("validate_v2", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _validator():
    return _module().V2Validator()


def test_associativity_to_commutativity_uses_its_rule():
    """The verdict was already False, but from the 50% default, not from Rule 4."""
    predicted, confidence, reasoning = _validator().predict_v2("(x*y)*z = x*(y*z)", "x*y = y*x")
    assert (predicted, confidence) == (False, 0.95)
    assert reasoning.startswith("Rule 4")


def test_all_sample_cases_still_pass():
    assert _validator().run_validation()["accuracy"] == 1.0


@pytest.mark.parametrize(
    ("accuracy", "code", "message"),
    [(1.0, 0, "validated successfully"), (0.5, 1, "Some tests failed. Accuracy: 50.0%")],
)
def test_exit_code_follows_the_accuracy(monkeypatch, capsys, accuracy, code, message):
    """
    Scenario: A rule stops working
    Given a validation run with and without a wrong prediction
    When the script runs
    Then it exits 1 only for the wrong one, and the report shows it
    """
    module = _module()
    report = module.V2Validator().run_validation() | {"accuracy": accuracy}
    report["results"][0]["correct"] = accuracy == 1.0
    monkeypatch.setattr(module.V2Validator, "run_validation", lambda _self: report)
    assert module.main() == code
    out = capsys.readouterr().out
    assert message in out
    assert ("| ✗" in out) is (code == 1)
