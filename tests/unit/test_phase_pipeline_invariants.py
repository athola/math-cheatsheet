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
    _size_2_satisfactions,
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
    def test_phase4_counterexample_runs_before_phase6_rewrite(self):
        """Phase 4 (FALSE via concrete counterexample) must precede Phase 6.

        Pair: commutativity ⇏ associativity. Phase 4's canonical CM
        magma (commutative non-associative) is the correct witness.
        Phase 6 must not try to rewrite its way to a false TRUE here
        because commutativity oriented as a rewrite doesn't close
        associativity.

        If Phase 6 ever returns TRUE on this pair, either the rewrite
        engine is unsound or Phase 4 was removed from the pipeline.
        """
        h = parse_equation("x * y = y * x")
        t = parse_equation("(x * y) * z = x * (y * z)")
        result = analyze_implication(h, t)
        assert result.verdict == ImplicationVerdict.FALSE, (
            f"Commutativity ⇏ associativity produced {result.verdict} at "
            f"{result.phase} — Phase 4 counterexample must still fire."
        )
        # Phase 4/4b should win; Phase 6 must not.
        assert result.phase != "Phase 6", (
            f"Phase 6 claimed TRUE on a known-FALSE pair: {result.phase}. "
            "Either the rewrite soundness filter is broken or Phase 4 was "
            "reordered below Phase 6."
        )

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
    def test_size_2_satisfactions_caches_per_equation(self):
        # Clear any prior cache entries so the call count is deterministic.
        _size_2_satisfactions.cache_clear()
        h = parse_equation("x * y = y * x")
        # Wrap holds_in to count invocations from the cache function.
        original_holds_in = type(h).holds_in
        with mock.patch.object(type(h), "holds_in", autospec=True) as mocked:
            mocked.side_effect = original_holds_in
            _size_2_satisfactions(h)
            first_call_count = mocked.call_count
            assert first_call_count == 16, (
                f"First evaluation must check all 16 size-2 magmas; got {first_call_count} calls."
            )
            _size_2_satisfactions(h)
            assert mocked.call_count == first_call_count, (
                "Cached lookup must not call holds_in again;"
                f" got {mocked.call_count - first_call_count} extra calls."
            )
