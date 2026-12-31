"""Tests for scripts/demo.py — unified magma demo script.

Feature: Demonstrate magma properties and counterexamples
    As a developer exploring the codebase
    I want a single entry point for interactive magma demos
    So that I can quickly explore properties and counterexamples without hunting for scripts
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tla" / "python"))

import demo  # noqa: E402
from demo import count_properties, find_counterexamples  # noqa: E402

# ──────────────────────────────────────────────────────────────────────────────
# count_properties
# ──────────────────────────────────────────────────────────────────────────────


class TestCountProperties:
    """Feature: count_properties tallies algebraic properties across all magmas of a size."""

    @pytest.mark.unit
    def test_total_is_correct_for_size_3(self):
        """
        Scenario: size-3 magmas total 3^(3^2) = 19683
        Given size=3
        When count_properties is called
        Then total == 19683
        """
        assert count_properties(3)["total"] == 19683


# ──────────────────────────────────────────────────────────────────────────────
# find_counterexamples
# ──────────────────────────────────────────────────────────────────────────────


class TestFindCounterexamples:
    """Feature: find_counterexamples locates magmas that witness classic non-implications."""

    @pytest.mark.unit
    def test_returns_dict_with_required_keys(self):
        """
        Scenario: find_counterexamples returns the three classic non-implication groups
        Given size=3
        When find_counterexamples(3) is called
        Then keys comm_not_assoc, assoc_not_comm, idemp_not_comm are present
        """
        result = find_counterexamples(3)
        assert {"comm_not_assoc", "assoc_not_comm", "idemp_not_comm"} <= result.keys()

    @pytest.mark.unit
    def test_comm_not_assoc_witnesses_exist(self):
        """
        Scenario: There exist commutative-but-not-associative magmas of size 3
        Given size=3
        When find_counterexamples is called
        Then comm_not_assoc is non-empty and each element is commutative but not associative
        """
        result = find_counterexamples(3)
        witnesses = result["comm_not_assoc"]
        assert len(witnesses) > 0
        for m in witnesses:
            assert m.is_commutative()
            assert not m.is_associative()

    @pytest.mark.unit
    def test_assoc_not_comm_witnesses_exist(self):
        """
        Scenario: There exist associative-but-not-commutative magmas of size 3
        Given size=3
        When find_counterexamples is called
        Then assoc_not_comm is non-empty and each element is associative but not commutative
        """
        result = find_counterexamples(3)
        witnesses = result["assoc_not_comm"]
        assert len(witnesses) > 0
        for m in witnesses:
            assert m.is_associative()
            assert not m.is_commutative()

    @pytest.mark.unit
    def test_idemp_not_comm_witnesses_exist(self):
        """
        Scenario: There exist idempotent-but-not-commutative magmas of size 3
        Given size=3
        When find_counterexamples is called
        Then idemp_not_comm is non-empty and each element is idempotent but not commutative
        """
        result = find_counterexamples(3)
        witnesses = result["idemp_not_comm"]
        assert len(witnesses) > 0
        for m in witnesses:
            assert m.is_idempotent()
            assert not m.is_commutative()


class TestCommandLine:
    """Feature: The demo prints what the chosen mode asks for."""

    @pytest.fixture
    def run(self, monkeypatch, capsys):
        """Run main() with size-2 witnesses, as all magmas of size 3 take seconds."""
        monkeypatch.setattr(demo, "find_counterexamples", lambda _size: find_counterexamples(2))

        def _run(*argv: str) -> str:
            monkeypatch.setattr("sys.argv", ["demo.py", *argv])
            demo.main()
            return capsys.readouterr().out

        return _run

    @pytest.mark.unit
    def test_properties_mode(self, run):
        """Given --mode properties, When run, Then only the counts of that size are shown."""
        out = run("--mode", "properties", "--sizes", "2")
        assert "Size 2: 16 magmas | assoc=8 comm=8 identity=4 idemp=4" in out
        assert "Witnesses" not in out

    @pytest.mark.unit
    def test_counterexamples_mode(self, run):
        """Given --mode counterexamples, When run, Then each kind has a count and a table."""
        out = run("--mode", "counterexamples")
        assert "Magma Property Counts" not in out
        for label, key in (
            ("Comm but not Assoc", "comm_not_assoc"),
            ("Assoc but not Comm", "assoc_not_comm"),
            ("Idemp but not Comm", "idemp_not_comm"),
        ):
            witnesses = find_counterexamples(2)[key]
            assert f"{label}: {len(witnesses)} counterexamples" in out
            assert witnesses[0].cayley_table_str() in out

    @pytest.mark.unit
    def test_no_witness_prints_no_table(self, run, monkeypatch):
        """Given no witness, When run, Then the count is 0 and there is no table."""
        empty = {"comm_not_assoc": [], "assoc_not_comm": [], "idemp_not_comm": []}
        monkeypatch.setattr(demo, "find_counterexamples", lambda _size: empty)
        out = run("--mode", "all", "--sizes", "2")
        assert out.count(": 0 counterexamples") == 3
        assert "Cayley table" not in out
        assert "Size 2:" in out
