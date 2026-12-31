"""Tests for src/equation_parser_utils.py — shared equation tokenizer.

Feature: Shared equation tokenization
    As equation parsers in equation_analyzer and etp_equations
    I want a single tokenize_equation function
    So that operator normalization bugs are fixed once, not twice
"""

from __future__ import annotations

import re

import pytest

from equation_parser_utils import tokenize_equation
from term import parse_equation_terms


class TestTokenizeEquation:
    """Feature: tokenize_equation normalizes operators and splits equation strings."""

    @pytest.mark.unit
    def test_simple_commutative(self):
        """
        Scenario: Tokenize 'x * y = y * x'
        Given the string 'x * y = y * x'
        When tokenize_equation is called
        Then tokens are ['x', '*', 'y', '=', 'y', '*', 'x']
        """
        assert tokenize_equation("x * y = y * x") == ["x", "*", "y", "=", "y", "*", "x"]

    @pytest.mark.unit
    def test_diamond_operator_normalized(self):
        """
        Scenario: ◇ is normalized to *
        Given 'x ◇ y = y ◇ x'
        When tokenize_equation is called
        Then ◇ becomes * in the token list
        """
        assert tokenize_equation("x ◇ y = y ◇ x") == ["x", "*", "y", "=", "y", "*", "x"]

    @pytest.mark.unit
    def test_small_diamond_normalized(self):
        """
        Scenario: ⋄ (small diamond) is normalized to *
        Given 'x ⋄ y = y ⋄ x'
        When tokenize_equation is called
        Then ⋄ becomes *
        """
        assert tokenize_equation("x ⋄ y = y ⋄ x") == ["x", "*", "y", "=", "y", "*", "x"]

    @pytest.mark.unit
    def test_parentheses_preserved(self):
        """
        Scenario: Parentheses become tokens
        Given 'x * (y * z) = (x * y) * z'
        When tokenize_equation is called
        Then parens appear in the token list
        """
        tokens = tokenize_equation("x * (y * z) = (x * y) * z")
        assert "(" in tokens
        assert ")" in tokens

    @pytest.mark.unit
    def test_whitespace_ignored(self):
        """
        Scenario: Extra whitespace is stripped
        Given '  x  *  y  =  y  *  x  '
        When tokenize_equation is called
        Then the same tokens as 'x * y = y * x' are returned
        """
        assert tokenize_equation("  x  *  y  =  y  *  x  ") == ["x", "*", "y", "=", "y", "*", "x"]

    @pytest.mark.unit
    def test_multi_letter_variable(self):
        """
        Scenario: Multi-letter variable names are captured whole
        Given 'xy * z = z * xy'
        When tokenize_equation is called
        Then 'xy' appears as a single token
        """
        tokens = tokenize_equation("xy * z = z * xy")
        assert "xy" in tokens

    @pytest.mark.unit
    def test_tautology_x_equals_x(self):
        """
        Scenario: Tautology 'x = x' tokenizes correctly
        Given 'x = x'
        When tokenize_equation is called
        Then tokens are ['x', '=', 'x']
        """
        assert tokenize_equation("x = x") == ["x", "=", "x"]


class TestVariableNames:
    @pytest.mark.unit
    def test_digits_belong_to_the_name(self):
        """``x1`` and ``x2`` are different variables, not two copies of ``x``."""
        assert tokenize_equation("x1 * x2 = x2") == ["x1", "*", "x2", "=", "x2"]

    @pytest.mark.unit
    @pytest.mark.parametrize("text", ["x1 * x2 = x2 * x1", "x1*x2=x2*x1"])
    def test_numbered_commutativity_is_not_a_tautology(self, text: str):
        lhs, rhs = parse_equation_terms(text)
        assert lhs != rhs
        assert lhs.variables() == {"x1", "x2"}


class TestUnknownCharacters:
    """Dropping a character would silently change which law is analysed (#54)."""

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("text", "char", "position"),
        [("x ⊕ y", "⊕", 2), ("1x * y", "1", 0), ("x_1 * y", "_", 1), ("x * y'", "'", 5)],
    )
    def test_raises_with_location(self, text: str, char: str, position: int):
        with pytest.raises(ValueError, match=re.escape(f"{char!r} at position {position}")):
            tokenize_equation(text)
