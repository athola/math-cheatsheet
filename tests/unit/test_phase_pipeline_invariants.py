"""Tests for the order of the phases in ``analyze_implication``.

Every TRUE is a proof and every FALSE has a witness, so no order can change a
verdict from right to wrong. Order still decides which phase gets the credit and
how much work is done, and these tests pin that. Soundness itself is checked in
``test_verdict_soundness.py``.
"""

from __future__ import annotations

from unittest import mock

import pytest

from equation_analyzer import (
    ImplicationVerdict,
    analyze_implication,
    parse_equation,
)


class TestPhaseOrderingInvariants:
    @pytest.mark.unit
    @pytest.mark.parametrize(
        "t_text", ["x = ((x * x) * x) * x", "x = ((((x * x) * x) * x) * x) * x"]
    )
    def test_rewriting_proves_targets_much_larger_than_the_hypothesis(self, t_text: str):
        """Size is not evidence against an implication (#28)."""
        result = analyze_implication(parse_equation("x = x * x"), parse_equation(t_text))
        assert (result.verdict, result.phase) == (ImplicationVerdict.TRUE, "Phase 6")

    @pytest.mark.unit
    def test_phase1b_tautology_beats_everything(self):
        """A tautology target is settled before any search."""
        # Large H, trivial T.
        h = parse_equation("((x * y) * z) * (w * v) = x * (y * (z * (w * v)))")
        t = parse_equation("x = x")
        result = analyze_implication(h, t)
        assert result.verdict == ImplicationVerdict.TRUE
        assert result.phase == "Phase 1b", f"Tautology short-circuit missed: {result.phase}."


class TestPhase4bCacheCallReduction:
    """Pin the cache complexity claim with a holds_in call counter
    so a regression that bypasses the cache (or stops being hashable) shows
    up as a failing assertion rather than a silent perf regression.
    """

    @pytest.mark.unit
    @pytest.mark.parametrize(("models", "count"), [("size_2_models", 16), ("canonical_models", 7)])
    def test_an_equation_checks_each_magma_once(self, models: str, count: int):
        h = parse_equation("x * y = y * x")
        with mock.patch.object(type(h), "holds_in", autospec=True, return_value=True) as holds:
            assert getattr(h, models) == getattr(h, models) == frozenset(range(count))
        assert holds.call_count == count
