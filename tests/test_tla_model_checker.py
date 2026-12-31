"""Tests for TLAModelChecker, which runs TLC from Python."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from tla_model_checker import TLAModelChecker

from data_models import Magma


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

    @pytest.mark.unit
    def test_timeout_is_not_a_violation(self, tmp_path):
        """Given TLC never finishes, When checked, Then RuntimeError names the module."""
        (tmp_path / "Magma.tla").write_text("---- MODULE Magma ----\n====\n")
        checker = TLAModelChecker(tla_dir=str(tmp_path))
        jar = Path("/fake/tla2tools.jar")
        with (
            patch.object(TLAModelChecker, "_find_tla_tools", return_value=jar),
            patch("subprocess.run", side_effect=subprocess.TimeoutExpired("java", 120)),
            pytest.raises(RuntimeError, match="timed out after 120s for module Magma"),
        ):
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
