"""Tests for scripts/check_accuracy_gate.py (regression #23).

Feature: Parse accuracy from harness output and gate on a configurable
threshold. The parser must accept both ``Accuracy: 98.50%`` and
``Accuracy: 0.9850`` forms.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_accuracy_gate as gate  # noqa: E402


class TestParseAccuracyPct:
    """
    Feature: Extract accuracy as a percentage from the harness output.

    As a CI operator
    I want a single regex-based parser
    So that the harness can evolve its format without breaking the gate.
    """

    @pytest.mark.unit
    def test_percentage_form(self):
        """Scenario: harness prints ``Accuracy: 98.50%`` → parser returns 98.5."""
        assert gate.parse_accuracy_pct("Accuracy: 98.50%") == pytest.approx(98.5)

    @pytest.mark.unit
    def test_decimal_form(self):
        """Scenario: harness prints ``Accuracy: 0.9801`` → parser returns 98.01."""
        assert gate.parse_accuracy_pct("Accuracy: 0.9801") == pytest.approx(98.01)

    @pytest.mark.unit
    def test_with_surrounding_noise(self):
        """Scenario: extra output around the accuracy line is tolerated."""
        text = (
            "=== Decision Procedure Harness ===\n"
            "Phase hits: P0=4694 ...\n"
            "  Accuracy: 94.25% (1131/1200)\n"
            "Elapsed: 12.3s\n"
        )
        assert gate.parse_accuracy_pct(text) == pytest.approx(94.25)

    @pytest.mark.unit
    def test_absent_returns_none(self):
        """Scenario: no accuracy line anywhere → returns None."""
        assert gate.parse_accuracy_pct("nothing to see here") is None


class TestMain:
    """
    Feature: ``main`` exits zero on pass, non-zero on fail.

    The harness and the matrix sampler are patched so the tests do not require
    the full ETP dataset.
    """

    @pytest.fixture(autouse=True)
    def perfect_matrix_sample(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        monkeypatch.setattr(gate, "score_matrix_sample", lambda *_a: (100, 100))
        # Any existing file will do: only its presence is checked before scoring.
        monkeypatch.setattr(gate, "ETP_DIR", tmp_path)
        for name in ("equations.txt", "implications.csv"):
            (tmp_path / name).touch()

    @pytest.mark.unit
    def test_pass_when_above_threshold(self, monkeypatch: pytest.MonkeyPatch):
        """Scenario: measured 99% > threshold 98% → exit 0."""
        monkeypatch.setattr(gate, "run_harness", lambda _p: "Accuracy: 99.00%\n")
        assert gate.main(["--threshold", "98.0"]) == 0

    @pytest.mark.unit
    def test_fail_when_below_threshold(self, monkeypatch: pytest.MonkeyPatch):
        """Scenario: measured 90% < threshold 98% → exit 1."""
        monkeypatch.setattr(gate, "run_harness", lambda _p: "Accuracy: 90.00%\n")
        assert gate.main(["--threshold", "98.0"]) == 1

    @pytest.mark.unit
    def test_unparseable_returns_two(self, monkeypatch: pytest.MonkeyPatch):
        """Scenario: harness output has no accuracy line → exit 2."""
        monkeypatch.setattr(gate, "run_harness", lambda _p: "harness broke\n")
        assert gate.main(["--threshold", "98.0"]) == 2

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("curated", "correct", "expected"),
        [
            ("98.00", 9800, 0),
            ("98.00", 9799, 1),
            ("97.99", 9800, 1),
        ],
    )
    def test_both_checks_must_reach_the_threshold(
        self, monkeypatch: pytest.MonkeyPatch, curated: str, correct: int, expected: int
    ):
        """Exactly 98.00% passes; one point in ten thousand below fails."""
        monkeypatch.setattr(gate, "run_harness", lambda _p: f"Accuracy: {curated}%\n")
        monkeypatch.setattr(gate, "score_matrix_sample", lambda *_a: (correct, 10_000))
        assert gate.main(["--threshold", "98.0"]) == expected

    @pytest.mark.unit
    @pytest.mark.parametrize("flag", ["--cheatsheet", "--matrix", "--equations"])
    def test_missing_input_file_fails(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str, capsys
    ):
        monkeypatch.setattr(gate, "run_harness", lambda _p: "Accuracy: 100.00%\n")
        assert gate.main([flag, str(tmp_path / "nope")]) == 2
        assert "File not found" in capsys.readouterr().err


class TestScoreMatrixSample:
    """The sample is scored by DecisionProcedure against the matrix itself."""

    EQUATIONS = "x = x\nx = y\nx ◇ y = y ◇ x\n"
    CORRECT = "3,-3,-3\n3,3,3\n3,-3,3\n"

    def _score(self, tmp_path: Path, matrix: str, seed: int = 0) -> float:
        equations = tmp_path / "equations.txt"
        equations.write_text(self.EQUATIONS, encoding="utf-8")
        csv = tmp_path / "implications.csv"
        csv.write_text(matrix, encoding="utf-8")
        correct, total = gate.score_matrix_sample(equations, csv, 200, seed)
        assert total == 200
        return correct / total

    @pytest.mark.unit
    def test_correct_matrix_scores_everything(self, tmp_path: Path):
        assert self._score(tmp_path, self.CORRECT) == 1.0

    @pytest.mark.unit
    def test_disagreement_with_the_matrix_lowers_the_score(self, tmp_path: Path):
        """Claim that commutativity implies x = y: one cell of nine is now wrong."""
        score = self._score(tmp_path, "3,-3,-3\n3,3,3\n3,3,-3\n")
        assert 0.6 < score < 1.0

    @pytest.mark.unit
    def test_labels_from_the_matrix_are_not_used(self, tmp_path: Path):
        """A row that is all TRUE would be a collapse label, and always right."""
        assert self._score(tmp_path, "3,-3,-3\n3,3,3\n3,3,3\n") < 1.0

    @pytest.mark.unit
    def test_same_seed_repeats(self, tmp_path: Path):
        wrong = "3,-3,-3\n3,3,3\n3,3,-3\n"
        assert self._score(tmp_path, wrong, 5) == self._score(tmp_path, wrong, 5)


class TestRunHarness:
    """Cover ``run_harness`` subprocess invocation and SystemExit path (#51).

    Previously the only paths exercised were through patched ``run_harness``;
    the function's own ``subprocess.run`` invocation and the
    ``raise SystemExit`` branch on non-zero return code had no coverage.
    """

    @pytest.mark.unit
    def test_returns_combined_stdout_and_stderr_on_success(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        """A zero-status subprocess returns its stdout+stderr concatenated."""
        captured: dict = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["cwd"] = kwargs.get("cwd")
            captured["check"] = kwargs.get("check")
            return SimpleNamespace(returncode=0, stdout="Accuracy: 99.10%\n", stderr="info\n")

        monkeypatch.setattr(gate.subprocess, "run", fake_run)
        result = gate.run_harness(tmp_path / "cheatsheet.txt")
        assert "Accuracy: 99.10%" in result
        assert "info" in result
        # The harness must be invoked via ``-m cheatsheet_harness accuracy``.
        assert "cheatsheet_harness" in " ".join(captured["cmd"])
        # check=False so we control the failure path ourselves.
        assert captured["check"] is False

    @pytest.mark.unit
    def test_nonzero_returncode_raises_systemexit(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        """A non-zero subprocess return must surface as SystemExit (not return)."""

        def fake_run(cmd, **kwargs):
            return SimpleNamespace(returncode=2, stdout="boom\n", stderr="traceback\n")

        monkeypatch.setattr(gate.subprocess, "run", fake_run)
        with pytest.raises(SystemExit, match="status 2"):
            gate.run_harness(tmp_path / "cheatsheet.txt")
