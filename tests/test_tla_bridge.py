"""Tests for tla_bridge.py - TLA+ Python bridge functions.

Feature: TLA+ bridge utilities for equation evaluation and counterexample search
    As a competition evaluator
    I want Python functions that evaluate equations in magmas and search for counterexamples
    So that the TLA+ bridge provides working utilities, not just stubs.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import tla_bridge
from tla_bridge import (
    TLAModelChecker,
    evaluate_equation,
    get_counterexample,
    search_counterexample,
)

from data_models import Counterexample, Magma

_ETP_PATH = Path(__file__).resolve().parent.parent / "research" / "data" / "etp" / "equations.txt"
_HAS_ETP = _ETP_PATH.exists()


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────


def _commutative_magma() -> Magma:
    """2-element commutative magma: a◇b = min(a,b)."""
    return Magma(size=2, operation=[[0, 0], [0, 1]])


def _non_commutative_magma() -> Magma:
    """2-element non-commutative magma: 0◇1=1, 1◇0=0."""
    return Magma(size=2, operation=[[0, 1], [0, 1]])


# ──────────────────────────────────────────────────────────────────────────────
# evaluate_equation
# ──────────────────────────────────────────────────────────────────────────────


class TestEvaluateEquation:
    """Feature: evaluate an equation in a magma under a specific variable assignment."""

    @pytest.mark.unit
    def test_commutativity_holds_with_matching_assignment(self):
        """
        Scenario: Commutativity holds for a specific assignment in a commutative magma
        Given a commutative magma and assignment x=0, y=1
        When I evaluate 'x ◇ y = y ◇ x'
        Then the result should be True (0◇1 == 1◇0 in a min-magma)
        """
        result = evaluate_equation(_commutative_magma(), "x ◇ y = y ◇ x", {"x": 0, "y": 1})
        assert result is True

    @pytest.mark.unit
    def test_commutativity_fails_on_non_commutative_magma(self):
        """
        Scenario: Commutativity fails in a non-commutative magma
        Given a non-commutative magma where 0◇1=1 but 1◇0=0
        And assignment x=0, y=1
        When I evaluate 'x ◇ y = y ◇ x'
        Then the result should be False
        """
        result = evaluate_equation(_non_commutative_magma(), "x ◇ y = y ◇ x", {"x": 0, "y": 1})
        assert result is False

    @pytest.mark.unit
    def test_tautology_always_holds(self):
        """
        Scenario: x = x holds under any element assignment
        Given a non-commutative magma
        When I evaluate 'x = x' for every element
        Then the result is always True
        """
        magma = _non_commutative_magma()
        for x in range(magma.size):
            assert evaluate_equation(magma, "x = x", {"x": x}) is True

    @pytest.mark.unit
    def test_star_notation_accepted(self):
        """
        Scenario: Star notation is accepted as alternative to ◇
        Given the equation string 'x * y = y * x' (using * instead of ◇)
        When I evaluate it on a commutative magma
        Then it parses and evaluates correctly
        """
        result = evaluate_equation(_commutative_magma(), "x * y = y * x", {"x": 0, "y": 1})
        assert result is True

    @pytest.mark.unit
    def test_single_element_magma(self):
        """
        Scenario: Single-element magma satisfies every equation
        Given a 1-element magma (trivial)
        When I evaluate any equation with assignment x=0, y=0
        Then the result is True
        """
        trivial = Magma(size=1, operation=[[0]])
        assert evaluate_equation(trivial, "x ◇ y = y ◇ x", {"x": 0, "y": 0}) is True
        assert (
            evaluate_equation(trivial, "x ◇ (y ◇ z) = (x ◇ y) ◇ z", {"x": 0, "y": 0, "z": 0})
            is True
        )


# ──────────────────────────────────────────────────────────────────────────────
# search_counterexample
# ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not _HAS_ETP, reason="equations.txt not available")
class TestSearchCounterexample:
    """Feature: find a counterexample magma witnessing a FALSE ETP implication."""

    @pytest.mark.unit
    def test_tautology_implies_itself_no_counterexample(self):
        """
        Scenario: eq1 (x=x) implies itself — no counterexample exists
        Given the trivially true implication eq1 => eq1
        When I search for a counterexample
        Then None is returned
        """
        result = search_counterexample([1], 1, max_size=2)
        assert result is None

    @pytest.mark.unit
    def test_commutativity_does_not_imply_associativity(self):
        """
        Scenario: eq43 (commutativity) does NOT imply eq4512 (associativity)
        Given the FALSE implication eq43 => eq4512
        When I search for a counterexample up to size 2
        Then a Counterexample is returned
        And its magma is commutative but not associative
        """
        result = search_counterexample([43], 4512, max_size=2)
        assert result is not None
        assert isinstance(result, Counterexample)

        m = result.magma
        # Witness must satisfy commutativity (eq43)
        for a in range(m.size):
            for b in range(m.size):
                assert m.op(a, b) == m.op(b, a), "Witness must be commutative"
        # Witness must violate associativity (eq4512)
        is_assoc = all(
            m.op(m.op(a, b), c) == m.op(a, m.op(b, c))
            for a in range(m.size)
            for b in range(m.size)
            for c in range(m.size)
        )
        assert not is_assoc, "Witness must not be associative"

    @pytest.mark.unit
    def test_conclusion_id_recorded_correctly(self):
        """
        Scenario: Returned counterexample records the target equation ID
        Given eq43 => eq4512 search
        When a counterexample is found
        Then its conclusion_id equals 4512
        """
        result = search_counterexample([43], 4512, max_size=2)
        assert result is not None
        assert result.conclusion_id == 4512

    @pytest.mark.unit
    def test_invalid_equation_id_raises(self):
        """
        Scenario: Equation ID 0 is out of range (equations are 1-indexed)
        Given an invalid equation ID of 0
        When search_counterexample is called
        Then ValueError is raised mentioning 'out of range'
        """
        with pytest.raises(ValueError, match="out of range"):
            search_counterexample([0], 1, max_size=2)

    @pytest.mark.unit
    def test_default_max_size_searches_to_the_end(self):
        """
        Scenario: No counterexample exists and the caller accepts the defaults
        Given eq1 => eq1, whose search visits every size
        When search_counterexample is called without max_size
        Then None is returned, with or without the Rust extension
        """
        assert search_counterexample([1], 1) is None

    @pytest.mark.unit
    @pytest.mark.parametrize("rust", [None, MagicMock()], ids=["python", "rust"])
    def test_unsearchable_size_raises_instead_of_returning_none(self, monkeypatch, rust):
        """
        Scenario: The requested size cannot be searched exhaustively
        Given max_size=4
        When search_counterexample is called with or without Rust
        Then ValueError is raised, because None would mean "searched, none found"
        """
        monkeypatch.setattr(tla_bridge, "_rust_generate", rust)
        with pytest.raises(ValueError, match="max_size=4 too large"):
            search_counterexample([1], 1, max_size=4)

    @pytest.mark.unit
    def test_missing_equations_file_raises(self, monkeypatch, tmp_path):
        """
        Scenario: equations.txt is not there
        Then FileNotFoundError is raised rather than None ("none found") returned
        """
        monkeypatch.setattr(tla_bridge, "_ETP_EQUATIONS_PATH", tmp_path / "equations.txt")
        with pytest.raises(FileNotFoundError):
            search_counterexample([43], 4512)


# ──────────────────────────────────────────────────────────────────────────────
# TLAModelChecker.check_property
# ──────────────────────────────────────────────────────────────────────────────


class TestTLAModelCheckerCheckProperty:
    """Feature: invoke TLC model checker and parse its result."""

    def _checker(self, tla_dir: str = "/fake/tla") -> TLAModelChecker:
        return TLAModelChecker(tla_dir=tla_dir)

    @pytest.mark.unit
    def test_raises_runtime_error_when_jar_not_found(self):
        """
        Scenario: tla2tools.jar is not installed
        Given _find_tla_tools() returns None
        When check_property is called
        Then RuntimeError is raised with setup instructions
        """
        checker = self._checker()
        with patch.object(TLAModelChecker, "_find_tla_tools", return_value=None):
            with pytest.raises(RuntimeError, match="tla2tools"):
                checker.check_property("Magma", "TypeOK", {})

    @pytest.mark.unit
    def test_raises_file_not_found_when_tla_missing(self, tmp_path):
        """
        Scenario: The requested .tla file does not exist in tla_dir
        Given a valid jar path but no .tla file
        When check_property is called
        Then FileNotFoundError is raised
        """
        checker = TLAModelChecker(tla_dir=str(tmp_path))
        with patch.object(
            TLAModelChecker, "_find_tla_tools", return_value=Path("/fake/tla2tools.jar")
        ):
            with pytest.raises(FileNotFoundError):
                checker.check_property("NonExistent", "SomeProp", {})

    @pytest.mark.unit
    def test_returns_true_none_when_tlc_passes(self, tmp_path):
        """
        Scenario: TLC verifies all properties successfully
        Given TLC output contains 'No error has been found'
        When check_property is called
        Then (True, None) is returned
        """
        (tmp_path / "Magma.tla").write_text("---- MODULE Magma ----\n====\n")
        checker = TLAModelChecker(tla_dir=str(tmp_path))

        mock_proc = MagicMock()
        mock_proc.stdout = "Model checking completed. No error has been found.\n"
        mock_proc.stderr = ""
        mock_proc.returncode = 0

        with patch.object(
            TLAModelChecker, "_find_tla_tools", return_value=Path("/fake/tla2tools.jar")
        ):
            with patch("subprocess.run", return_value=mock_proc):
                result, trace = checker.check_property("Magma", "TypeOK", {"N": 2})

        assert result is True
        assert trace is None

    @pytest.mark.unit
    def test_returns_false_with_trace_when_tlc_finds_violation(self, tmp_path):
        """
        Scenario: TLC finds a property violation
        Given TLC output contains 'Error: Invariant ... is violated'
        When check_property is called
        Then (False, trace_string) is returned where trace contains 'Error'
        """
        (tmp_path / "Magma.tla").write_text("---- MODULE Magma ----\n====\n")
        checker = TLAModelChecker(tla_dir=str(tmp_path))

        mock_proc = MagicMock()
        mock_proc.stdout = "Error: Invariant TypeOK is violated.\nState 1: x = 1\n"
        mock_proc.stderr = ""
        mock_proc.returncode = 12

        with patch.object(
            TLAModelChecker, "_find_tla_tools", return_value=Path("/fake/tla2tools.jar")
        ):
            with patch("subprocess.run", return_value=mock_proc):
                result, trace = checker.check_property("Magma", "TypeOK", {})

        assert result is False
        assert trace is not None
        assert "Error" in trace

    @pytest.mark.unit
    def test_config_generation_includes_constants(self):
        """
        Scenario: Generated TLC config file contains CONSTANTS section
        Given constants dict {"N": 2, "Elements": {0}, "Flag": True, "Name": "a"}
        When _generate_config is called for the invariant TypeOK
        Then it is a valid TLC config that names the behaviour and the invariant
        """
        checker = self._checker()
        constants = {"N": 2, "Elements": {0}, "Flag": True, "Name": "a"}
        assert checker._generate_config("TypeOK", constants) == (
            "SPECIFICATION Spec\n"
            "INVARIANT TypeOK\n"
            "CONSTANTS\n"
            "    N = 2\n"
            "    Elements = {0}\n"
            "    Flag = TRUE\n"
            '    Name = "a"\n'
        )

    @pytest.mark.unit
    def test_constant_that_tlc_cannot_read_raises(self):
        with pytest.raises(TypeError, match="cannot express"):
            self._checker()._generate_config("TypeOK", {"T": (0, 1)})

    @pytest.mark.unit
    @pytest.mark.parametrize("exit_code", [10, 75, 150, 151, 255])
    def test_raises_when_tlc_reaches_no_verdict(self, tmp_path, exit_code):
        """
        Scenario: TLC stops on a parse, configuration or evaluation error
        Given TLC exits with a code other than success or invariant violation
        When check_property is called
        Then RuntimeError is raised instead of reporting a violated property
        """
        (tmp_path / "Magma.tla").write_text("---- MODULE Magma ----\n====\n")
        checker = TLAModelChecker(tla_dir=str(tmp_path))
        proc = MagicMock(stdout="Error: Parsing failed.\n", stderr="", returncode=exit_code)

        with patch.object(
            TLAModelChecker, "_find_tla_tools", return_value=Path("/fake/tla2tools.jar")
        ):
            with patch("subprocess.run", return_value=proc):
                with pytest.raises(RuntimeError, match="could not check TypeOK"):
                    checker.check_property("Magma", "TypeOK", {})


_REPO_SPECS = Path(__file__).resolve().parent.parent / "tla" / "MagmaSpecifications"

_COUNTER_SPEC = """---- MODULE Counter ----
EXTENDS Naturals
CONSTANT N
VARIABLE x
Init == x = 0
Next == x < N /\\ x' = x + 1
Spec == Init /\\ [][Next]_x
Bounded == x <= N
Small == x < 2
====
"""

_TABLE_SPEC = """---- MODULE Table ----
EXTENDS TLC
VARIABLE x
op == {table}
Spec == x = 0 /\\ [][UNCHANGED x]_x
IsXor == op = [p \\in {{0, 1}} \\X {{0, 1}} |-> IF p[1] = p[2] THEN 0 ELSE 1]
====
"""


def _tlc_available() -> bool:
    jar = TLAModelChecker(tla_dir=str(_REPO_SPECS))._find_tla_tools()
    return jar is not None and shutil.which("java") is not None


@pytest.mark.skipif(not _tlc_available(), reason="java or tla2tools.jar not installed")
class TestCheckPropertyWithRealTLC:
    """Feature: check_property agrees with the real TLC. Runs only where TLC is installed."""

    @pytest.fixture
    def checker(self, tmp_path, monkeypatch):
        jar = TLAModelChecker(tla_dir=str(_REPO_SPECS))._find_tla_tools()
        monkeypatch.setattr(TLAModelChecker, "_find_tla_tools", lambda self: jar)
        (tmp_path / "Counter.tla").write_text(_COUNTER_SPEC)
        return TLAModelChecker(tla_dir=str(tmp_path))

    def test_size2check_passes_and_leaves_no_files(self, checker, tmp_path):
        shutil.copy(_REPO_SPECS / "Size2Check.tla", tmp_path)
        assert checker.check_property("Size2Check", "TypeOK", {}) == (True, None)
        assert {p.name for p in tmp_path.iterdir()} == {"Counter.tla", "Size2Check.tla"}

    def test_verdict_depends_on_the_property(self, checker):
        assert checker.check_property("Counter", "Bounded", {"N": 5}) == (True, None)
        holds, trace = checker.check_property("Counter", "Small", {"N": 5})
        assert holds is False
        assert trace is not None and "Invariant Small is violated" in trace and "x = 2" in trace

    def test_unknown_property_is_not_a_violation(self, checker):
        with pytest.raises(RuntimeError, match="exit code 151"):
            checker.check_property("Counter", "NoSuchOperator", {"N": 5})

    def test_unparsable_module_is_not_a_violation(self, checker, tmp_path):
        (tmp_path / "Bad.tla").write_text("---- MODULE Bad ----\nSpec == CASE x THEN\n====\n")
        with pytest.raises(RuntimeError, match="exit code 150"):
            checker.check_property("Bad", "TypeOK", {})

    def test_exported_magma_is_readable_by_tlc(self, checker, tmp_path):
        table = Magma(size=2, operation=[[0, 1], [1, 0]]).to_tla()
        (tmp_path / "Table.tla").write_text(_TABLE_SPEC.format(table=table))
        assert checker.check_property("Table", "IsXor", {}) == (True, None)


# ──────────────────────────────────────────────────────────────────────────────
# get_counterexample / COUNTEREXAMPLES cache
# ──────────────────────────────────────────────────────────────────────────────


class TestGetCounterexample:
    """Feature: look up known counterexamples from the module-level cache."""

    @pytest.mark.unit
    def test_returns_none_when_pair_not_in_cache(self):
        """
        Scenario: No counterexample stored for this pair
        Given COUNTEREXAMPLES has no entry for (99999, 99998)
        When get_counterexample(99999, 99998) is called
        Then None is returned
        """
        result = get_counterexample(99999, 99998)
        assert result is None

    @pytest.mark.unit
    def test_returns_magma_from_populated_cache(self):
        """
        Scenario: Counterexample stored in cache is retrieved correctly
        Given COUNTEREXAMPLES[(43, 4512)] is pre-populated with a known magma
        When get_counterexample(43, 4512) is called
        Then the stored magma is returned unchanged
        """
        magma = Magma(size=2, operation=[[0, 1], [0, 0]])
        tla_bridge.COUNTEREXAMPLES[(43, 4512)] = magma
        try:
            result = get_counterexample(43, 4512)
            assert result is magma
        finally:
            del tla_bridge.COUNTEREXAMPLES[(43, 4512)]


@pytest.mark.unit
@pytest.mark.skipif(not _HAS_ETP, reason="equations.txt not available")
@pytest.mark.parametrize(("premises", "recorded"), [([43], 43), ([43, 1], -1)])
def test_only_a_single_premise_is_recorded(premises: list[int], recorded: int):
    """Given one or several premises, When refuted, Then only a lone one is named."""
    result = search_counterexample(premises, 4512, max_size=2)
    assert result is not None
    assert result.premise_id == recorded
