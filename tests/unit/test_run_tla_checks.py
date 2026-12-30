"""Tests for TLA+ model checking automation (issues #16, #18).

Feature: Automated TLA+ model checking
    As a developer
    I want to run TLC on all TLA+ modules with a single command
    So that I can verify formal specifications without manual toolbox steps
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Add scripts to path for import
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))

import run_tla_checks  # noqa: E402
from run_tla_checks import (  # noqa: E402
    TLCResult,
    find_tla_tools,
    parse_tlc_output,
    print_summary,
    run_all_checks,
    run_tlc,
)

PASS_OUTPUT = (
    "Model checking completed. No error has been found.\n"
    "4 states generated, 2 distinct states found.\n"
)


@pytest.fixture
def specs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with one module and its config, and a jar that is never run."""
    (tmp_path / "Spec.tla").write_text("---- MODULE Spec ----\n====\n", encoding="utf-8")
    (tmp_path / "Spec.cfg").write_text("SPECIFICATION Spec\n", encoding="utf-8")
    monkeypatch.setattr(run_tla_checks, "TLA_DIR", tmp_path)
    monkeypatch.setattr(run_tla_checks, "find_tla_tools", lambda: tmp_path / "tla2tools.jar")
    monkeypatch.setattr(run_tla_checks, "MODULES_TO_CHECK", [("Spec", "Spec.cfg")])
    return tmp_path


@pytest.fixture
def java(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Record each command and answer like a successful TLC run."""
    commands: list[list[str]] = []

    def run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=PASS_OUTPUT, stderr="")

    monkeypatch.setattr(run_tla_checks.subprocess, "run", run)
    return commands


class TestTLCOutputParsing:
    """Feature: Parse TLC model checker output into structured results."""

    @pytest.mark.unit
    def test_successful_model_check(self):
        """
        Scenario: TLC completes without errors
        Given TLC output containing 'Model checking completed. No error has been found.'
        When the output is parsed
        Then status should be 'pass'
        """
        output = (
            "TLC2 Version 2.18\n"
            "Running breadth-first search...\n"
            "Finished computing initial states: 1 distinct state generated.\n"
            "Model checking completed. No error has been found.\n"
            "4 states generated, 2 distinct states found.\n"
        )
        result = parse_tlc_output("TestModule", output, returncode=0, elapsed=1.5)

        assert result.status == "pass"
        assert result.module == "TestModule"
        assert result.elapsed_seconds == 1.5
        assert result.states_found == 4
        assert result.distinct_states == 2

    @pytest.mark.unit
    def test_failed_model_check(self):
        """
        Scenario: TLC finds a property violation
        Given TLC output containing 'Error: Invariant TypeOK is violated.'
        When the output is parsed
        Then status should be 'fail' and message should contain the error
        """
        output = (
            "TLC2 Version 2.18\n"
            "Error: Invariant TypeOK is violated.\n"
            "Error: The behavior up to this point is:\n"
        )
        result = parse_tlc_output("BadModule", output, returncode=12, elapsed=0.8)

        assert result.status == "fail"
        assert "Error" in result.message

    @pytest.mark.unit
    def test_warnings_extracted(self):
        """
        Scenario: TLC output contains warnings
        Given TLC output with 'Warning: ...' lines
        When the output is parsed
        Then warnings should be captured in the result
        """
        output = "Warning: Unused variable x\nModel checking completed. No error has been found.\n"
        result = parse_tlc_output("WarnModule", output, returncode=0, elapsed=0.5)

        assert result.status == "pass"
        assert len(result.warnings) == 1
        assert "Unused variable" in result.warnings[0]

    @pytest.mark.unit
    @pytest.mark.parametrize("output", ["", "TLC2 Version 2.18\n"])
    def test_exit_zero_without_a_completion_message_is_not_a_pass(self, output: str):
        result = parse_tlc_output("Silent", output, returncode=0, elapsed=0.1)
        assert result.status == "error"
        assert print_summary([result]) == 1


class TestTLCRunnerIntegration:
    """Feature: Run TLC on TLA+ modules with proper error handling."""

    @pytest.mark.unit
    def test_missing_tools_returns_skip(self):
        """
        Scenario: tla2tools.jar is not installed
        Given the TLA+ tools jar does not exist
        When run_tlc is called
        Then it should return status 'skip' with installation instructions
        """
        with patch("run_tla_checks.find_tla_tools", return_value=None):
            result = run_tlc("TestModule")

        assert result.status == "skip"
        assert "setup_tla_tools" in result.message

    @pytest.mark.unit
    def test_missing_tla_file_returns_error(self):
        """
        Scenario: The requested .tla file doesn't exist
        Given a module name that has no corresponding .tla file
        When run_tlc is called
        Then it should return status 'error'
        """
        with patch("run_tla_checks.find_tla_tools", return_value=Path("/fake/tla2tools.jar")):
            with patch("run_tla_checks.TLA_DIR", Path("/nonexistent/dir")):
                result = run_tlc("NonexistentModule")

        assert result.status == "error"
        assert "not found" in result.message.lower()

    @pytest.mark.unit
    def test_timeout_handled_gracefully(self):
        """
        Scenario: TLC times out on a complex model
        Given TLC takes longer than the timeout
        When run_tlc is called with a short timeout
        Then it should return status 'error' with timeout message
        """
        with patch("run_tla_checks.find_tla_tools", return_value=Path("/fake/tla2tools.jar")):
            with patch.object(Path, "exists", return_value=True):
                with patch(
                    "subprocess.run", side_effect=__import__("subprocess").TimeoutExpired("java", 1)
                ):
                    result = run_tlc("SlowModule", timeout=1)

        assert result.status == "error"
        assert "timeout" in result.message.lower()

    @pytest.mark.unit
    def test_the_config_is_passed_to_tlc(self, specs: Path, java: list[list[str]]):
        """
        Scenario: A module is checked with its config
        Given a module and a config that both exist
        When run_tlc is called
        Then TLC gets both paths and its state counts are returned
        """
        result = run_tlc("Spec", config="Spec.cfg")
        assert java[0][-3:] == ["-config", str(specs / "Spec.cfg"), str(specs / "Spec.tla")]
        assert (result.status, result.states_found, result.distinct_states) == ("pass", 4, 2)

    @pytest.mark.unit
    def test_a_missing_config_is_an_error(self, specs: Path, java: list[list[str]]):
        """
        Scenario: The registered config was renamed
        Given a config name with no file
        When run_tlc is called
        Then it reports the missing file instead of checking without its properties
        """
        result = run_tlc("Spec", config="Gone.cfg")
        assert result.status == "error"
        assert "Gone.cfg" in result.message
        assert java == []

    @pytest.mark.unit
    def test_missing_java_is_an_error(self, specs: Path, monkeypatch: pytest.MonkeyPatch):
        """Given no java on PATH, When run_tlc is called, Then the message says so."""

        def run(*_args: object, **_kwargs: object) -> None:
            raise FileNotFoundError("java")

        monkeypatch.setattr(run_tla_checks.subprocess, "run", run)
        result = run_tlc("Spec")
        assert (result.status, result.message) == ("error", "Java not found in PATH")

    @pytest.mark.unit
    def test_output_without_counts_reports_zero_states(self):
        """Given TLC output without state counts, When parsed, Then both counts are 0."""
        result = parse_tlc_output("Spec", "Error: parse error\n", returncode=1, elapsed=0.1)
        assert (result.states_found, result.distinct_states) == (0, 0)
        assert run_tlc("Spec").distinct_states == 0


class TestCommandLine:
    """Feature: One command checks every registered module."""

    @pytest.mark.unit
    def test_verbose_run_shows_each_module_and_command(
        self, specs: Path, java: list[list[str]], capsys: pytest.CaptureFixture[str]
    ):
        """Given one module, When run verbosely, Then the command and verdict are shown."""
        results = run_all_checks(verbose=True)
        out = capsys.readouterr().out
        assert [r.status for r in results] == ["pass"]
        assert "Checking Spec..." in out
        assert "Running: java" in out
        assert "[OK] Spec: All properties verified" in out

    @pytest.mark.unit
    def test_json_report(self, specs: Path, java: list[list[str]], monkeypatch: pytest.MonkeyPatch):
        """
        Scenario: Save the results
        Given a passing module
        When the script runs with --json
        Then it exits 0 and the file holds the result, ending in a newline
        """
        report = specs / "report.json"
        monkeypatch.setattr("sys.argv", ["run_tla_checks.py", "--json", str(report)])
        assert run_tla_checks.main() == 0
        text = report.read_text(encoding="utf-8")
        (entry,) = json.loads(text)
        assert (entry["module"], entry["status"]) == ("Spec", "pass")
        assert (entry["states"], entry["distinct_states"]) == (4, 2)
        assert text.endswith("]\n")

    @pytest.mark.unit
    def test_missing_tools_exit_one(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ):
        """Given no jar, When the script runs, Then it exits 1 and says how to get it."""
        monkeypatch.setattr(run_tla_checks, "find_tla_tools", lambda: None)
        monkeypatch.setattr("sys.argv", ["run_tla_checks.py"])
        assert run_tla_checks.main() == 1
        assert "setup_tla_tools.sh" in capsys.readouterr().out


class TestSummaryReport:
    """Feature: Generate summary reports from TLC results."""

    @pytest.mark.unit
    def test_all_pass_returns_zero(self):
        """
        Scenario: All modules pass
        Given results where all modules have status 'pass'
        When print_summary is called
        Then it should return exit code 0
        """
        results = [
            TLCResult(module="Magma", status="pass", elapsed_seconds=1.0, message="OK"),
            TLCResult(module="Model", status="pass", elapsed_seconds=2.0, message="OK"),
        ]
        assert print_summary(results) == 0

    @pytest.mark.unit
    def test_any_fail_returns_nonzero(self):
        """
        Scenario: One module fails
        Given results where one module failed
        When print_summary is called
        Then it should return non-zero exit code
        """
        results = [
            TLCResult(module="Magma", status="pass", elapsed_seconds=1.0, message="OK"),
            TLCResult(
                module="Bad", status="fail", elapsed_seconds=0.5, message="Invariant violated"
            ),
        ]
        assert print_summary(results) != 0

    @pytest.mark.unit
    def test_skipped_modules_dont_cause_failure(self):
        """
        Scenario: Some modules skipped due to missing tools
        Given results where modules are skipped but none fail
        When print_summary is called
        Then it should return exit code 0
        """
        results = [
            TLCResult(module="Magma", status="pass", elapsed_seconds=1.0, message="OK"),
            TLCResult(module="Model", status="skip", elapsed_seconds=0.0, message="No tools"),
        ]
        assert print_summary(results) == 0

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "results",
        [[], [TLCResult(module="Magma", status="skip", message="No tools")]],
        ids=["no-modules", "all-skipped"],
    )
    def test_nothing_checked_is_not_a_success(
        self, results: list[TLCResult], capsys: pytest.CaptureFixture[str]
    ):
        """
        Scenario: No module was checked
        Given results without a single pass
        When print_summary is called
        Then it returns 1, so an empty run cannot turn CI green
        """
        assert print_summary(results) == 1
        assert "No module was checked successfully" in capsys.readouterr().out

    @pytest.mark.unit
    def test_failed_modules_are_only_listed_when_there_are_any(
        self, capsys: pytest.CaptureFixture[str]
    ):
        """Given a clean run and a failed one, When summarised, Then only one lists failures."""
        print_summary([TLCResult(module="Good", status="pass")])
        assert "Failed modules" not in capsys.readouterr().out
        print_summary([TLCResult(module="Bad", status="fail", message="violated")])
        assert "Failed modules:\n  - Bad: violated" in capsys.readouterr().out


class TestToolDiscovery:
    """Feature: Locate tla2tools.jar in standard locations."""

    @pytest.mark.unit
    def test_finds_jar_in_project_tools_dir(self):
        """
        Scenario: tla2tools.jar exists in project tla/tools/ directory
        Given tla2tools.jar is at tla/tools/tla2tools.jar
        When find_tla_tools is called
        Then it should return that path
        """
        with patch.object(Path, "exists", return_value=True):
            result = find_tla_tools()
        assert result is not None

    @pytest.mark.unit
    def test_returns_none_when_not_found(self):
        """
        Scenario: tla2tools.jar is not installed anywhere
        Given no tla2tools.jar exists in any standard location
        When find_tla_tools is called
        Then it should return None
        """
        with patch.object(Path, "exists", return_value=False):
            result = find_tla_tools()
        assert result is None
