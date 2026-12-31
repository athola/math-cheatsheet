"""Tests for scripts/generate_lean_proofs.py."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

# Add scripts to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))

import generate_lean_proofs as glp  # noqa: E402
from generate_lean_proofs import (  # noqa: E402
    generate_counterexample_theorem,
    generate_proofs,
    main,
)
from lean_toolchain import require_lean

ASSOCIATIVE = "x ◇ (y ◇ z) = (x ◇ y) ◇ z"
COMMUTATIVE = "x ◇ y = y ◇ x"
IDEMPOTENT = "x ◇ x = x"


class TestCounterexampleTheorem:
    """A FALSE implication with a finite counterexample becomes a theorem."""

    @pytest.mark.unit
    def test_theorem_is_complete_and_named_after_the_pair(self):
        source = generate_counterexample_theorem(3, 2, ASSOCIATIVE, COMMUTATIVE)
        assert source is not None
        assert "theorem e3_not_implies_e2" in source
        assert "def op_e3_e2 " in source
        assert "by decide" in source
        assert "sorry" not in source

    @pytest.mark.unit
    def test_true_implication_has_no_theorem(self):
        assert generate_counterexample_theorem(2, 2, COMMUTATIVE, COMMUTATIVE) is None

    @pytest.fixture
    def generated(self, tmp_path: Path) -> tuple[dict, Path]:
        """Generate every pair of a 4-equation corpus."""
        equations = tmp_path / "equations.txt"
        equations.write_text(
            "\n".join(["x = x", COMMUTATIVE, ASSOCIATIVE, IDEMPOTENT]) + "\n", encoding="utf-8"
        )
        matrix = tmp_path / "implications.csv"
        matrix.write_text("3,-3,-3,-3\n3,3,-3,-3\n3,-3,3,-3\n3,-3,-3,3\n", encoding="utf-8")
        out = tmp_path / "out"
        return generate_proofs(str(equations), str(matrix), str(out)), out

    @pytest.mark.unit
    def test_generated_file_holds_the_proved_theorems(self, generated: tuple[dict, Path]):
        stats, out = generated
        source = (out / "Counterexamples.lean").read_text(encoding="utf-8")
        assert "e3_not_implies_e2" in source
        assert "sorry" not in source
        # Only "idempotent does not imply associative" lacks a two-element witness.
        assert source.count("\ntheorem ") == stats["proven_false"] == 8
        assert stats["unproven_false"] == 1
        assert stats["total"] == 12
        definitions = [line for line in source.splitlines() if line.startswith("def op_")]
        assert len(set(definitions)) == stats["proven_false"], "operation names clash"

    @pytest.mark.cross_language
    def test_generated_file_is_accepted_by_lean(self, generated: tuple[dict, Path]):
        """Given every FALSE pair of the corpus, When Lean checks the file, Then it accepts it."""
        require_lean()
        source = (generated[1] / "Counterexamples.lean").read_text(encoding="utf-8")
        # Core Lean decides over Fin on its own; Mathlib would need a lake project.
        source = source.replace("import Mathlib.Data.Fin.Basic\n", "")
        result = subprocess.run(
            ["lean", "--stdin"], input=source, capture_output=True, text=True, timeout=120
        )
        assert result.returncode == 0, result.stdout + result.stderr


class TestCommandLine:
    """Feature: Choose which pairs become proof files."""

    @pytest.fixture
    def run(self, equations_file: Path, oracle_csv: Path, tmp_path: Path, monkeypatch, capsys):
        """Run main() on the five shared laws; returns the folder and the output."""

        def _run(*options: str) -> tuple[Path, str]:
            out = tmp_path / "out"
            paths = ["--equations", str(equations_file), "--oracle", str(oracle_csv)]
            argv = ["generate_lean_proofs.py", *paths, "--output", str(out), *options]
            monkeypatch.setattr("sys.argv", argv)
            assert main() == 0
            return out, capsys.readouterr().out

        return _run

    @pytest.mark.unit
    def test_all_pairs(self, run):
        """The printed counts cover every pair, and each theorem is in the file."""
        out, printed = run()
        assert [path.name for path in out.iterdir()] == ["Counterexamples.lean"]
        source = (out / "Counterexamples.lean").read_text(encoding="utf-8")
        assert "Examined 20 pairs" in printed
        assert f"FALSE, with a theorem:   {source.count(chr(10) + 'theorem ')}\n" in printed

    @pytest.mark.unit
    def test_sample_limits_the_number_of_pairs(self, run):
        _, printed = run("--sample", "3")
        assert "Examined 3 pairs" in printed

    @pytest.mark.unit
    def test_phase_selects_the_pairs(self, run):
        """E2 (x = y) implies the other four laws; P1 already settles the target x = x."""
        out, printed = run("--phase", "P2")
        assert "Examined 3 pairs" in printed
        assert "TRUE, not proved here:   3" in printed
        assert list(out.iterdir()) == [], "no counterexample, so no file"


@pytest.mark.unit
def test_a_large_sample_is_not_capped(monkeypatch, tmp_path):
    """The first 50 laws have only 2,450 pairs, which used to be the silent limit."""
    monkeypatch.setattr(glp, "ImplicationOracle", lambda _path: None)
    monkeypatch.setattr(
        glp,
        "DecisionProcedure",
        lambda *_a: SimpleNamespace(predict=lambda *_p: SimpleNamespace(prediction=True, phase="")),
    )
    equations = "research/data/etp/equations.txt"
    assert generate_proofs(equations, "", str(tmp_path), sample_size=3000)["total"] == 3000
