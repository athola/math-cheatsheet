"""Tests for Lean proof template generation (issue #15).

Feature: Automated Lean proof generation scaffolding
    As a researcher
    I want to generate Lean 4 proof stubs from decision procedure results
    So that I can systematically expand formal verification coverage
"""

from __future__ import annotations

import shutil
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
)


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
        assert source.count("\ntheorem ") == stats["proven_false"] >= 3
        total = stats["true_proofs"] + stats["false_proofs"] + stats["proven_false"]
        assert total == stats["total"] == 12
        definitions = [line for line in source.splitlines() if line.startswith("def op_")]
        assert len(set(definitions)) == stats["proven_false"], "operation names clash"

    @pytest.mark.slow
    def test_generated_file_is_accepted_by_lean(self, generated: tuple[dict, Path]):
        if shutil.which("lean") is None:
            pytest.skip("lean is not on PATH")
        source = (generated[1] / "Counterexamples.lean").read_text(encoding="utf-8")
        # Core Lean decides over Fin on its own; Mathlib would need a lake project.
        source = source.replace("import Mathlib.Data.Fin.Basic\n", "")
        result = subprocess.run(
            ["lean", "--stdin"], input=source, capture_output=True, text=True, timeout=120
        )
        assert result.returncode == 0, result.stdout + result.stderr
