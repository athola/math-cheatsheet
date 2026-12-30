"""Tests for Lean proof template generation (issue #15).

Feature: Automated Lean proof generation scaffolding
    As a researcher
    I want to generate Lean 4 proof stubs from decision procedure results
    So that I can systematically expand formal verification coverage
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

# Add scripts to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))

from generate_lean_proofs import (  # noqa: E402
    generate_counterexample_theorem,
    generate_false_witness_template,
    generate_proofs,
    generate_true_proof_template,
    main,
)
from lean_toolchain import require_lean


class TestTrueProofTemplate:
    """Feature: Generate Lean proof templates for TRUE implications."""

    @pytest.mark.unit
    def test_template_contains_theorem_name(self):
        """
        Scenario: Generate a TRUE proof template
        Given equation IDs 43 and 4512
        When a TRUE proof template is generated
        Then it should contain a properly named theorem
        """
        result = generate_true_proof_template(
            43, 4512, "P5-substitution", "Target is specialization"
        )
        assert "e43_implies_e4512" in result
        assert "sorry" in result  # Proof stub

    @pytest.mark.unit
    def test_template_includes_phase_info(self):
        """
        Scenario: Template includes decision procedure metadata
        Given a prediction with phase P2-collapse
        When the template is generated
        Then it should document the phase and reason
        """
        result = generate_true_proof_template(2, 100, "P2-collapse", "Hypothesis is collapse")
        assert "P2-collapse" in result
        assert "collapse" in result.lower()


class TestFalseWitnessTemplate:
    """Feature: Generate Lean counterexample witnesses for FALSE implications."""

    @pytest.mark.unit
    def test_false_template_uses_negation(self):
        """
        Scenario: FALSE template uses negation in theorem statement
        Given a FALSE implication
        When the template is generated
        Then it should contain ¬ (negation) in the type
        """
        result = generate_false_witness_template(100, 200, "P4-new-vars", "New variable z")
        assert "not_implies" in result
        assert "sorry" in result

    @pytest.mark.unit
    def test_false_template_documents_counterexample(self):
        """
        Scenario: FALSE template documents the counterexample reason
        Given a FALSE prediction from counterexample testing
        When the template is generated
        Then it should include the counterexample info
        """
        result = generate_false_witness_template(
            6, 3, "P5c-structural(Phase 4)", "Counterexample: LP"
        )
        assert "Counterexample" in result
        assert "e6_not_implies_e3" in result


ASSOCIATIVE = "x ◇ (y ◇ z) = (x ◇ y) ◇ z"
COMMUTATIVE = "x ◇ y = y ◇ x"
IDEMPOTENT = "x ◇ x = x"


class TestCounterexampleTheorem:
    """A FALSE implication with a finite counterexample is proved, not stubbed."""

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
        assert stats["false_proofs"] == 1
        total = stats["true_proofs"] + stats["false_proofs"] + stats["proven_false"]
        assert total == stats["total"] == 12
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
        """
        Scenario: Generate every pair
        Given five laws
        When the script runs
        Then the printed counts match the theorems in the files
        """
        out, printed = run()
        true_count = (out / "TrueImplications.lean").read_text(encoding="utf-8").count("\ntheorem ")
        false_count = (out / "Counterexamples.lean").read_text(encoding="utf-8").count("\ntheorem ")
        assert f"Generated {true_count} TRUE proof stubs" in printed
        assert f"Generated {false_count} complete FALSE proofs" in printed
        assert true_count + false_count == 5 * 4

    @pytest.mark.unit
    def test_sample_limits_the_number_of_pairs(self, run):
        """Given --sample 3, When the script runs, Then three theorems are written."""
        out, _ = run("--sample", "3")
        text = "".join(path.read_text(encoding="utf-8") for path in out.iterdir())
        assert text.count("\ntheorem ") == 3

    @pytest.mark.unit
    def test_phase_selects_the_pairs(self, run):
        """Given --phase P2, When the script runs, Then only that phase is written."""
        out, _ = run("--phase", "P2")
        (path,) = out.iterdir()
        phases = [
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if "Decision procedure phase" in line
        ]
        assert phases
        assert all("phase: P2" in line for line in phases)
