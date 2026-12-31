"""Tests for src/config.py — shared configuration constants.

Feature: Centralized project configuration constants
    As a developer working across multiple modules
    I want shared constants in one place
    So that changing a value (e.g. byte limit) propagates everywhere automatically
"""

from __future__ import annotations

import pytest

from config import (
    MAX_CHEATSHEET_BYTES,
    PRICE_INPUT_PER_TOKEN,
    PRICE_OUTPUT_PER_TOKEN,
)


class TestCheatsheetConstants:
    """Feature: Cheatsheet competition constraints are defined centrally."""

    @pytest.mark.unit
    def test_max_cheatsheet_bytes_value(self):
        """
        Scenario: Byte limit matches the competition specification (10 KiB)
        Given the config module
        When I read MAX_CHEATSHEET_BYTES
        Then it equals 10240
        """
        assert MAX_CHEATSHEET_BYTES == 10_240


class TestPricingConstants:
    """Feature: LLM token pricing constants are defined centrally."""

    @pytest.mark.unit
    def test_input_price_matches_expected_rate(self):
        """
        Scenario: Input price matches $4 per 1M tokens
        Given the config module
        When I read PRICE_INPUT_PER_TOKEN
        Then it equals 4e-6
        """
        assert abs(PRICE_INPUT_PER_TOKEN - 4e-6) < 1e-12

    @pytest.mark.unit
    def test_output_price_matches_expected_rate(self):
        """
        Scenario: Output price matches $20 per 1M tokens
        Given the config module
        When I read PRICE_OUTPUT_PER_TOKEN
        Then it equals 20e-6
        """
        assert abs(PRICE_OUTPUT_PER_TOKEN - 20e-6) < 1e-12
