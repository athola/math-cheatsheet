"""Property-based invariant tests for data model serialization and consistency.

Verifies that a serialized Counterexample keeps its whole magma.

BDD Scenarios:
  Feature: Data model integrity
  Scenario: Given ANY valid data model instance, THEN structural invariants hold
"""

import pytest
from hypothesis import given
from strategies import magmas

from data_models import (
    Counterexample,
    Magma,
)

# ── Feature: Counterexample invariants ──────────────────────────
# Given: ANY Counterexample
# Then: Structure includes valid magma


@pytest.mark.property
class TestCounterexampleInvariants:
    """Scenario: Counterexample structure is consistent."""

    @given(m=magmas(max_size=3))
    def test_counterexample_to_dict_includes_magma(self, m: Magma):
        """to_dict includes magma carrier and operation."""
        cx = Counterexample(
            premise_id=1,
            conclusion_id=2,
            magma=m,
            red_flags={"test"},
            assignment={"x": 0},
        )
        d = cx.to_dict()

        assert "magma" in d
        assert "carrier" in d["magma"]
        assert "operation" in d["magma"]
        assert d["magma"]["carrier"] == m.elements
        assert len(d["magma"]["operation"]) == m.size * m.size

    @given(m=magmas(max_size=3))
    def test_counterexample_operation_entries(self, m: Magma):
        """Each operation entry has a, b, and result fields."""
        cx = Counterexample(premise_id=1, conclusion_id=2, magma=m)
        d = cx.to_dict()

        for entry in d["magma"]["operation"]:
            assert "a" in entry
            assert "b" in entry
            assert "result" in entry
            assert 0 <= entry["a"] < m.size
            assert 0 <= entry["b"] < m.size
            assert 0 <= entry["result"] < m.size
