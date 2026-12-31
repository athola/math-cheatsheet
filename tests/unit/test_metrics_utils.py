"""Tests for src/metrics_utils.py — shared confusion-matrix utilities.

Feature: Shared confusion-matrix tracking
    As evaluation code across multiple modules
    I want a single update_confusion function
    So that classification logic stays consistent everywhere
"""

from __future__ import annotations

import pytest

from metrics_utils import update_confusion


class TestUpdateConfusion:
    """Feature: update_confusion increments the correct cell."""

    @pytest.mark.unit
    def test_true_positive(self):
        """
        Scenario: Predicted TRUE, actual TRUE → tp increments
        Given a counts dict and predicted=True, actual=True
        When update_confusion is called
        Then tp increases by 1 and others are unchanged
        """
        counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
        update_confusion(counts, predicted=True, actual=True)
        assert counts == {"tp": 1, "fp": 0, "tn": 0, "fn": 0}

    @pytest.mark.unit
    def test_false_positive(self):
        """
        Scenario: Predicted TRUE, actual FALSE → fp increments
        Given a counts dict and predicted=True, actual=False
        When update_confusion is called
        Then fp increases by 1
        """
        counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
        update_confusion(counts, predicted=True, actual=False)
        assert counts == {"tp": 0, "fp": 1, "tn": 0, "fn": 0}

    @pytest.mark.unit
    def test_false_negative(self):
        """
        Scenario: Predicted FALSE, actual TRUE → fn increments
        Given a counts dict and predicted=False, actual=True
        When update_confusion is called
        Then fn increases by 1
        """
        counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
        update_confusion(counts, predicted=False, actual=True)
        assert counts == {"tp": 0, "fp": 0, "tn": 0, "fn": 1}

    @pytest.mark.unit
    def test_true_negative(self):
        """
        Scenario: Predicted FALSE, actual FALSE → tn increments
        Given a counts dict and predicted=False, actual=False
        When update_confusion is called
        Then tn increases by 1
        """
        counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
        update_confusion(counts, predicted=False, actual=False)
        assert counts == {"tp": 0, "fp": 0, "tn": 1, "fn": 0}

    @pytest.mark.unit
    def test_accumulates_across_multiple_calls(self):
        """
        Scenario: Multiple calls accumulate correctly
        Given a sequence of (predicted, actual) pairs
        When update_confusion is called for each
        Then the final counts match the expected totals
        """
        counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
        pairs = [
            (True, True),  # tp
            (True, True),  # tp
            (False, False),  # tn
            (True, False),  # fp
            (False, True),  # fn
        ]
        for predicted, actual in pairs:
            update_confusion(counts, predicted=predicted, actual=actual)
        assert counts == {"tp": 2, "fp": 1, "tn": 1, "fn": 1}

    @pytest.mark.unit
    def test_only_mutates_one_cell(self):
        """
        Scenario: Each call mutates exactly one cell
        Given non-zero initial counts
        When update_confusion is called
        Then only one cell changes
        """
        counts = {"tp": 5, "fp": 3, "tn": 7, "fn": 2}
        before = dict(counts)
        update_confusion(counts, predicted=True, actual=True)
        changed = [k for k in counts if counts[k] != before[k]]
        assert changed == ["tp"]
