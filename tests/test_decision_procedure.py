"""Tests for DecisionProcedure.

Uses small synthetic fixtures for ETPEquations and ImplicationOracle
to test all phases of the decision procedure independently.
Includes slow integration tests for accuracy on the full 22M matrix.
"""

import csv
import json
import logging
from pathlib import Path
from unittest import mock

import pytest

import decision_procedure
from decision_procedure import DecisionProcedure, PredictionResult
from equation_analyzer import AnalysisResult, ImplicationVerdict
from etp_equations import ETPEquations
from implication_oracle import ImplicationOracle

DATA_DIR = Path(__file__).parent.parent / "research" / "data" / "etp"


@pytest.fixture
def make_procedure(tmp_path: Path):
    """Build a procedure over the given equations, numbered from 1."""

    def make(*equations: str, oracle: ImplicationOracle | None = None) -> DecisionProcedure:
        path = tmp_path / "custom_equations.txt"
        path.write_text("\n".join(equations), encoding="utf-8")
        return DecisionProcedure(ETPEquations(path), oracle)

    return make


@pytest.fixture
def eqs(equations_file: Path) -> ETPEquations:
    return ETPEquations(equations_file)


@pytest.fixture
def oracle(oracle_csv: Path) -> ImplicationOracle:
    return ImplicationOracle(oracle_csv)


@pytest.fixture
def proc(eqs: ETPEquations, oracle: ImplicationOracle) -> DecisionProcedure:
    return DecisionProcedure(eqs, oracle)


class TestPredictionResult:
    def test_fields(self):
        r = PredictionResult(True, "P0-self", "Identical equations")
        assert r.prediction is True
        assert r.phase == "P0-self"
        assert r.reason == "Identical equations"

    def test_phase_with_structural_suffix_accepted(self):
        # P5b/P5c-structural carry a parenthesised internal-phase suffix
        # (e.g. "P5b-structural(Phase 4)") that the validator must allow.
        r = PredictionResult(True, "P5b-structural(Phase 4)", "x")
        assert r.phase.startswith("P5b-structural")

    def test_typoed_phase_rejected(self):
        # #53: a typo like "P6-defualt" must fail at construction time
        # rather than slip through string comparisons in tests/reporters.
        with pytest.raises(ValueError, match="not in the closed taxonomy"):
            PredictionResult(False, "P6-defualt", "typo")

    def test_unknown_phase_prefix_rejected(self):
        with pytest.raises(ValueError, match="not in the closed taxonomy"):
            PredictionResult(True, "P99-magical", "ought to be impossible")

    @pytest.mark.parametrize("phase", ["P0-selfish", "P6-default-ish", "P5b-structural2(x)"])
    def test_valid_prefix_is_not_enough(self, phase: str):
        with pytest.raises(ValueError, match="DecisionPhase"):
            PredictionResult(True, phase, "r")


class TestCollapsePrecomputation:
    def test_collapse_ids_detected(self, proc: DecisionProcedure):
        """Eq2 implies all 5 equations, so is_collapse returns True."""
        assert 2 in proc.collapse_ids

    def test_non_collapse_excluded(self, proc: DecisionProcedure):
        assert 1 not in proc.collapse_ids
        assert 3 not in proc.collapse_ids
        assert 4 not in proc.collapse_ids

    def test_collapse_ids_cannot_be_edited(self, proc: DecisionProcedure):
        assert isinstance(proc.collapse_ids, frozenset)


class TestPhase0SelfImplication:
    def test_identical_returns_true(self, proc: DecisionProcedure):
        result = proc.predict(3, 3)
        assert result.prediction is True
        assert result.phase == "P0-self"


class TestPhase1TautologyTarget:
    def test_tautology_target_returns_true(self, proc: DecisionProcedure):
        """Any hypothesis implies the tautology x=x."""
        result = proc.predict(3, 1)
        assert result.prediction is True
        assert result.phase == "P1-taut-target"

    def test_non_tautology_target_not_caught(self, proc: DecisionProcedure):
        result = proc.predict(3, 4)
        assert result.phase != "P1-taut-target"


class TestPhase2CollapseHypothesis:
    def test_collapse_hypothesis_returns_true(self, proc: DecisionProcedure):
        """Collapse equation implies any target."""
        result = proc.predict(2, 4)
        assert result.prediction is True
        assert result.phase == "P2-collapse"


class TestPhase3TautologyHypothesis:
    def test_tautology_hypothesis_returns_false(self, proc: DecisionProcedure):
        """Tautology implies nothing but itself (caught by P0)."""
        result = proc.predict(1, 3)
        assert result.prediction is False
        assert result.phase == "P3-taut-hyp"


class TestPhase4NewVariables:
    # This implication fails, but in none of the magmas that are tried.
    def test_undecided_target_with_new_variable_defaults_to_false(self, make_procedure):
        proc = make_procedure("x = x ◇ (x ◇ y)", "x ◇ y = x ◇ z")
        result = proc.predict(1, 2)
        assert (result.prediction, result.phase) == (False, "P4-new-vars")
        assert "z" in result.reason
        assert "heuristic" in result.reason

    @pytest.mark.parametrize(
        ("h", "t", "phase"),
        [
            ("x ◇ y = y ◇ x", "a ◇ b = b ◇ a", "P5-substitution"),
            ("x ◇ x = x ◇ y", "(x ◇ y) ◇ z = (x ◇ y) ◇ w", "P5b-structural(Phase 6)"),
        ],
    )
    def test_a_proof_beats_the_new_variable_guess(self, make_procedure, h, t, phase):
        result = make_procedure(h, t).predict(1, 2)
        assert (result.prediction, result.phase) == (True, phase)

    def test_equivalence_class_beats_the_new_variable_guess(self, make_procedure, tmp_path):
        """Two equations with the same oracle row are equivalent even when one
        uses more variables."""
        csv_path = tmp_path / "all_equivalent.csv"
        csv_path.write_text("3,4,-3\n4,3,-3\n3,3,3\n", encoding="utf-8")
        proc = make_procedure(
            "x ◇ y = y ◇ x",
            "z ◇ (x ◇ y) = z ◇ (y ◇ x)",
            "x = y",
            oracle=ImplicationOracle(csv_path),
        )
        result = proc.predict(1, 2)
        assert (result.prediction, result.phase) == (True, "P5a-equiv-class")


class TestPhase5Substitution:
    @pytest.mark.parametrize(
        ("h", "t"),
        [
            ("x ◇ (y ◇ z) = (x ◇ y) ◇ z", "x ◇ (x ◇ z) = (x ◇ x) ◇ z"),
            ("x ◇ (y ◇ z) = (x ◇ y) ◇ z", "y ◇ (y ◇ y) = (y ◇ y) ◇ y"),
            ("x ◇ y = y ◇ x", "x ◇ (x ◇ y) = (x ◇ y) ◇ x"),
        ],
    )
    def test_substitution_instance_returns_true(self, make_procedure, h, t):
        result = make_procedure(h, t).predict(1, 2)
        assert (result.prediction, result.phase) == (True, "P5-substitution")

    def test_counterexample_when_not_an_instance(self, proc: DecisionProcedure):
        """Eq3 (x◇y=y◇x) does not specialize to Eq4 (x◇y=x)."""
        result = proc.predict(3, 4)
        assert (result.prediction, result.phase) == (False, "P5c-structural(Phase 4)")
        assert "Counterexample" in result.reason


class TestStructuralTrue:
    def test_rewrite_proof_predicts_true(self, make_procedure):
        result = make_procedure("x ◇ x = x", "(x ◇ x) ◇ x = x").predict(1, 2)
        assert (result.prediction, result.phase) == (True, "P5b-structural(Phase 6)")


class TestUnknownIds:
    @pytest.mark.parametrize("pair", [(99, 100), (3, 99), (99, 3), (99, 99)])
    def test_unknown_id_raises(self, proc: DecisionProcedure, pair: tuple[int, int]):
        with pytest.raises(KeyError, match="99"):
            proc.predict(*pair)


class TestStructuralUnknownFallthrough:
    """An UNKNOWN from the analyzer falls through to the default."""

    def test_unknown_structural_verdict_falls_through_to_default(self, proc: DecisionProcedure):
        unknown_result = AnalysisResult(
            ImplicationVerdict.UNKNOWN, "Phase 8", "Inconclusive — no rule fired"
        )
        with mock.patch("decision_procedure.analyze_implication", return_value=unknown_result):
            # (3, 4) reaches P5bc only if no earlier phase fires; with the
            # synthetic fixture this is the case.
            result = proc.predict(3, 4)
        # Earlier phases may still fire, but if P5bc returns None the
        # default P6-default must produce the verdict.
        assert result.prediction is False
        assert result.phase == "P6-default"


class TestPredictBoolAndEvaluate:
    """Coverage: predict_bool one-liner and evaluate() oracle dispatch."""

    def test_predict_bool_returns_only_the_prediction(self, proc: DecisionProcedure):
        # P0-self for (1, 1) returns True regardless of phase metadata.
        assert proc.predict_bool(1, 1) is True
        # (3, 4) is FALSE per the synthetic oracle.
        assert proc.predict_bool(3, 4) is False

    def test_evaluate_returns_oracle_metrics_when_oracle_present(self, proc: DecisionProcedure):
        result = proc.evaluate()
        # Oracle.accuracy_of returns a dict with the standard keys.
        assert {"accuracy", "tp", "fp", "tn", "fn", "precision", "recall"} <= result.keys()
        # Synthetic 5x5 matrix is fully decidable; total must equal 25.
        assert result["total"] == 25

    def test_evaluate_without_oracle_raises(self, eqs: ETPEquations):
        proc_no_oracle = DecisionProcedure(eqs, oracle=None)
        with pytest.raises(ValueError, match="Need oracle for evaluation"):
            proc_no_oracle.evaluate()


class TestPhase5cStructuralFalse:
    """Test P5c: structural analysis returning FALSE via determined operation."""

    def test_determined_op_disproves(self, proc: DecisionProcedure):
        """
        Eq4 (x◇y=x) determines LP magma; Eq3 (comm) fails in LP → FALSE.
        This tests the structural delegation path (P5b/P5c) specifically.

        Assert the exact phase string: only one of P5b and P5c is right here (#56).
        """
        result = proc.predict(4, 3)
        assert result.prediction is False
        assert result.phase == "P5c-structural(Phase 5)", (
            f"P5c with Phase-5 sub-classification (determined operation) expected;"
            f" got {result.phase!r}."
        )

    def test_structural_phase_provides_reason(self, proc: DecisionProcedure):
        """Structural analysis names the determined magma in the reason.

        Every structural failure mentions a projection or a counterexample, so
        pin the determined-operation wording that Phase 5 emits here (#56).
        """
        result = proc.predict(4, 3)
        assert "left projection" in result.reason.lower()
        assert "T fails in that magma" in result.reason


class TestStructuralFallthrough:
    """Test that parse errors in structural analysis fall through gracefully."""

    def test_no_oracle_still_uses_structural(self, eqs: ETPEquations):
        """Without oracle, structural analysis still runs on parseable equations."""
        proc_no_oracle = DecisionProcedure(eqs, oracle=None)
        # Eq4 (x*y=x) → Eq3 (x*y=y*x): structural analysis should catch this
        result = proc_no_oracle.predict(4, 3)
        assert result.prediction is False


class TestPredictBool:
    def test_returns_bool(self, proc: DecisionProcedure):
        assert proc.predict_bool(2, 2) is True
        assert proc.predict_bool(1, 3) is False


class TestPredictLogging:
    """Pin DEBUG-level logging emission in DecisionProcedure.predict (#50).

    Regression #30 added ``logger.debug`` emission of the deciding phase
    for every predict call so that error analysis can replay decisions.
    Without an explicit caplog assertion, a revert of the ``logger.debug``
    line passes every other test — these tests block that revert.
    """

    def test_predict_emits_debug_log_with_phase(self, proc: DecisionProcedure, caplog):
        caplog.set_level(logging.DEBUG, logger="decision_procedure")
        proc.predict(1, 1)
        # Pattern: "E1 => E1 : True (P0-self)"
        assert any(
            "E1 => E1" in record.message and "P0-self" in record.message
            for record in caplog.records
        ), f"Expected debug log mentioning E1 => E1 and P0-self; got: {caplog.text}"
        debug_records = [r for r in caplog.records if r.levelno == logging.DEBUG]
        assert len(debug_records) >= 1

    def test_predict_logs_phase_for_each_call(self, proc: DecisionProcedure, caplog):
        """Every predict call should emit one debug record."""
        caplog.set_level(logging.DEBUG, logger="decision_procedure")
        proc.predict(1, 2)
        proc.predict(2, 3)
        proc.predict(3, 4)
        debug_records = [r for r in caplog.records if r.name == "decision_procedure"]
        assert len(debug_records) == 3

    def test_predict_default_level_does_not_log(self, proc: DecisionProcedure, caplog):
        """At default WARNING level, debug records are suppressed."""
        # Default caplog level is WARNING; do not raise it.
        proc.predict(1, 1)
        debug_records = [r for r in caplog.records if r.levelno == logging.DEBUG]
        assert len(debug_records) == 0


class TestWithoutOracle:
    def test_no_collapse_detection_without_oracle(self, eqs: ETPEquations):
        proc = DecisionProcedure(eqs, oracle=None)
        assert len(proc.collapse_ids) == 0

    def test_self_implication_still_works(self, eqs: ETPEquations):
        proc = DecisionProcedure(eqs, oracle=None)
        result = proc.predict(3, 3)
        assert result.prediction is True

    def test_evaluate_raises_without_oracle(self, eqs: ETPEquations):
        proc = DecisionProcedure(eqs, oracle=None)
        with pytest.raises(ValueError, match="Need oracle"):
            proc.evaluate()


class TestEvaluate:
    def test_evaluate_returns_metrics(self, proc: DecisionProcedure):
        result = proc.evaluate()
        assert "accuracy" in result
        assert "tp" in result
        assert "fp" in result

    def test_evaluate_accuracy_positive(self, proc: DecisionProcedure):
        result = proc.evaluate()
        assert result["accuracy"] > 0.0

    def test_parallel_evaluation_gives_the_same_metrics(
        self, proc: DecisionProcedure, monkeypatch: pytest.MonkeyPatch
    ):
        serial = proc.evaluate()
        assert 0 < serial["tp"] < serial["total"]
        monkeypatch.setattr(decision_procedure, "_PARALLEL_FROM", 1)
        with mock.patch.object(
            decision_procedure, "ProcessPoolExecutor", wraps=decision_procedure.ProcessPoolExecutor
        ) as pool:
            assert proc.evaluate() == serial
        pool.assert_called_once()


class TestPhaseEquivClass:
    """Test the equivalence class phase (P5a) in the decision procedure."""

    @pytest.fixture
    def equiv_equations_file(self, tmp_path: Path) -> Path:
        """Create equations where Eq3 and Eq4 have the same profile."""
        eq_path = tmp_path / "equations.txt"
        # 6 equations:
        #   1: x = x         (tautology)
        #   2: x = y         (collapse)
        #   3: x ◇ y = y ◇ x (commutativity)
        #   4: x ◇ x = x ◇ x (tautology-like but different from Eq1)
        #   5: x ◇ y = x     (left projection)
        #   6: x ◇ y = y     (right projection)
        eq_path.write_text(
            "x = x\nx = y\nx ◇ y = y ◇ x\nx ◇ x = x ◇ x\nx ◇ y = x\nx ◇ y = y\n",
            encoding="utf-8",
        )
        return eq_path

    @pytest.fixture
    def equiv_oracle_csv(self, tmp_path: Path) -> Path:
        """6x6 matrix where Eq3 and Eq6 have identical row profiles."""
        csv_path = tmp_path / "implications.csv"
        matrix = [
            [3, -3, -3, -3, -3, -3],  # Eq1: tautology
            [3, 3, 3, 3, 3, 3],  # Eq2: collapse
            [3, -3, 3, -3, -3, 3],  # Eq3: implies 1, 3, 6
            [3, -3, -3, 3, -3, -3],  # Eq4: implies 1, 4
            [3, -3, -3, -3, 3, -3],  # Eq5: implies 1, 5
            [3, -3, 3, -3, -3, 3],  # Eq6: same row as Eq3 → same class
        ]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            for row in matrix:
                writer.writerow(row)
        return csv_path

    @pytest.fixture
    def equiv_proc(self, equiv_equations_file: Path, equiv_oracle_csv: Path) -> DecisionProcedure:
        eqs = ETPEquations(equiv_equations_file)
        oracle = ImplicationOracle(equiv_oracle_csv)
        return DecisionProcedure(eqs, oracle)

    def test_same_class_predicts_true(self, equiv_proc: DecisionProcedure):
        """Eq3 and Eq6 have the same row profile, so 3→6 should be TRUE."""
        result = equiv_proc.predict(3, 6)
        assert result.prediction is True
        assert result.phase == "P5a-equiv-class"

    def test_same_class_symmetric(self, equiv_proc: DecisionProcedure):
        """Equivalence is symmetric: 6→3 should also be TRUE."""
        result = equiv_proc.predict(6, 3)
        assert result.prediction is True
        assert result.phase == "P5a-equiv-class"

    def test_different_class_falls_through(self, equiv_proc: DecisionProcedure):
        """Eq4 and Eq5 are in different classes, so they don't match here."""
        result = equiv_proc.predict(4, 5)
        assert result.phase != "P5a-equiv-class"

    def test_earlier_phases_take_priority(self, equiv_proc: DecisionProcedure):
        """Self-implication is caught by P0, not P5a."""
        result = equiv_proc.predict(3, 3)
        assert result.phase == "P0-self"

    def test_equiv_class_not_used_without_oracle(self, tmp_path: Path):
        """Without oracle, equiv class phase is skipped."""
        eq_path = tmp_path / "equations.txt"
        eq_path.write_text("x = x\nx = y\n", encoding="utf-8")
        eqs = ETPEquations(eq_path)
        proc = DecisionProcedure(eqs, oracle=None)
        result = proc.predict(1, 2)
        assert result.phase != "P5a-equiv-class"


@pytest.mark.slow
class TestFullMatrixAccuracy:
    """Evaluate the decision procedure against the full 22M implication matrix.

    Requires: research/data/etp/equations.txt and research/data/etp/implications.csv
    """

    @pytest.fixture(scope="class")
    @classmethod
    def full_proc(cls) -> DecisionProcedure:
        eqs_path = DATA_DIR / "equations.txt"
        csv_path = DATA_DIR / "implications.csv"
        if not eqs_path.exists() or not csv_path.exists():
            pytest.skip("Full dataset not available")
        eqs = ETPEquations(eqs_path)
        oracle = ImplicationOracle(csv_path)
        return DecisionProcedure(eqs, oracle)

    @pytest.fixture(scope="class")
    @classmethod
    def result(cls, full_proc: DecisionProcedure) -> dict[str, object]:
        return full_proc.evaluate()

    def test_accuracy_at_least_90_percent(self, result: dict[str, object]):
        """FR-003 requirement: accuracy >= 90% on the full 22M matrix."""
        accuracy = result["accuracy"]
        assert accuracy >= 0.90, f"Accuracy {accuracy:.4f} is below 90% threshold"

    def test_accuracy_at_least_98_percent(self, result: dict[str, object]):
        """The threshold of the CI accuracy gate, on every pair."""
        accuracy = result["accuracy"]
        assert accuracy >= 0.98, f"Accuracy {accuracy:.4f} is below 98%"

    def test_every_pair_is_scored_and_no_true_is_wrong(self, result: dict[str, object]):
        """TRUE is only answered with a proof, so one false positive is a bug."""
        print(result)
        assert (result["total"], result["fp"]) == (4694**2, 0)


@pytest.mark.slow
class TestCompetitionProblems:
    """Evaluate the decision procedure on the 1200 competition problems.

    Requires: research/data/etp/competition/synthetic_problems.json
    """

    @pytest.fixture(scope="class")
    @classmethod
    def competition_data(cls) -> list[dict]:
        problems_path = DATA_DIR / "competition" / "synthetic_problems.json"
        if not problems_path.exists():
            pytest.skip("Competition data not available")
        with open(problems_path, encoding="utf-8") as f:
            return json.load(f)

    @pytest.fixture(scope="class")
    @classmethod
    def full_proc(cls) -> DecisionProcedure:
        eqs_path = DATA_DIR / "equations.txt"
        csv_path = DATA_DIR / "implications.csv"
        if not eqs_path.exists() or not csv_path.exists():
            pytest.skip("Full dataset not available")
        eqs = ETPEquations(eqs_path)
        oracle = ImplicationOracle(csv_path)
        return DecisionProcedure(eqs, oracle)

    def test_competition_accuracy_at_least_93_percent(
        self, full_proc: DecisionProcedure, competition_data: list[dict]
    ):
        """FR-003 requirement: accuracy >= 93% on the 1200 competition problems."""
        correct = 0
        total = 0
        for problem in competition_data:
            h_id = problem["equation_1_id"]
            t_id = problem["equation_2_id"]
            expected = problem["answer"]
            predicted = full_proc.predict_bool(h_id, t_id)
            if predicted == expected:
                correct += 1
            total += 1

        accuracy = correct / total if total > 0 else 0.0
        assert accuracy >= 0.93, (
            f"Competition accuracy {accuracy:.4f} ({correct}/{total}) is below 93% threshold"
        )

    def test_competition_has_1200_problems(self, competition_data: list[dict]):
        """Verify we have the expected number of competition problems."""
        assert len(competition_data) == 1200

    def test_competition_normal_accuracy(
        self, full_proc: DecisionProcedure, competition_data: list[dict]
    ):
        """Track accuracy on normal-difficulty problems separately."""
        normal = [p for p in competition_data if p["difficulty"] == "normal"]
        correct = sum(
            1
            for p in normal
            if full_proc.predict_bool(p["equation_1_id"], p["equation_2_id"]) == p["answer"]
        )
        accuracy = correct / len(normal) if normal else 0.0
        # Normal problems should be easier
        assert accuracy >= 0.93, f"Normal accuracy {accuracy:.4f} below 93%"

    def test_competition_hard_accuracy(
        self, full_proc: DecisionProcedure, competition_data: list[dict]
    ):
        """Track accuracy on hard-difficulty problems separately."""
        hard = [p for p in competition_data if p["difficulty"] == "hard"]
        correct = sum(
            1
            for p in hard
            if full_proc.predict_bool(p["equation_1_id"], p["equation_2_id"]) == p["answer"]
        )
        accuracy = correct / len(hard) if hard else 0.0
        # Hard problems may have lower accuracy, but still track it
        assert accuracy >= 0.80, f"Hard accuracy {accuracy:.4f} below 80%"
