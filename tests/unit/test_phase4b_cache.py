"""Tests for the models an equation remembers for Phase 4b (issue #34).

Feature: per-equation size-2 satisfiability
    Phase 4b tests each equation pair against all 16 size-2 magmas. Because
    ``Equation.holds_in`` is deterministic, the set of satisfying magmas
    depends only on the equation, not on the pair it appears in. Caching
    per-equation turns the per-pair cost from O(16 × evaluations) into
    O(1) after the first encounter.

Acceptance criteria (from #34):
- Satisfiability cache computed once per equation (not per pair).
- Phase 4b uses cache instead of per-pair evaluation.
- No accuracy regression.
"""

from __future__ import annotations

import gc
import weakref
from unittest import mock

import pytest

from equation_analyzer import (
    ALL_SIZE_2_MAGMAS,
    Equation,
    ImplicationVerdict,
    analyze_implication,
    parse_equation,
)


class TestSatisfactionCacheSemantics:
    """The cached lookup must return the same result as per-pair evaluation."""

    @pytest.mark.unit
    def test_cache_returns_same_indices_as_direct_evaluation(self):
        """For each of the 16 2-element magmas, the cache must agree with
        the direct ``Equation.holds_in`` call."""
        eq = parse_equation("x * y = y * x")  # commutativity
        cached = eq.size_2_models
        direct = frozenset(
            i for i, magma in enumerate(ALL_SIZE_2_MAGMAS) if eq.holds_in(magma.table, magma.size)
        )
        assert cached == direct


class TestPhase4bUsesCache:
    @pytest.mark.unit
    def test_a_repeated_pair_evaluates_nothing(self):
        h, t = parse_equation("x = x * x"), parse_equation("x = x * (y * x)")
        first = analyze_implication(h, t)
        assert first.phase == "Phase 4b"
        with mock.patch.object(Equation, "holds_in", side_effect=AssertionError("evaluated")):
            assert analyze_implication(h, t) == first


class TestPhase4bRegression:
    """Pre-#34 behaviour on known pairs must be preserved."""

    @pytest.mark.unit
    def test_commutativity_not_implies_associativity(self):
        h = parse_equation("x * y = y * x")
        t = parse_equation("(x * y) * z = x * (y * z)")
        result = analyze_implication(h, t)
        assert result.verdict == ImplicationVerdict.FALSE

    @pytest.mark.unit
    def test_idempotence_with_rewrite_is_true(self):
        h = parse_equation("x = x * x")
        t = parse_equation("x = (x * x) * x")
        result = analyze_implication(h, t)
        assert result.verdict == ImplicationVerdict.TRUE


class TestModelsAreReleased:
    """Long-running consumers cannot leak memory with each new equation (#58)."""

    @pytest.mark.unit
    def test_models_go_away_with_the_equation(self):
        eq = parse_equation("x * x = x")
        assert eq.size_2_models
        alive = weakref.ref(eq)
        del eq
        gc.collect()
        assert alive() is None
