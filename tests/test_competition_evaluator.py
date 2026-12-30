"""Tests for CompetitionEvaluator.

Uses small synthetic fixtures (5x5 matrix) for fast tests.
Real 22M evaluation tests are marked @pytest.mark.slow.
"""

import json
from dataclasses import FrozenInstanceError, fields, replace
from pathlib import Path
from unittest import mock

import pytest

import competition_evaluator as ce
import decision_procedure
from competition_evaluator import (
    ComparisonReport,
    CompetitionEvaluator,
    EvalResult,
    _load_problems,
    build_parser,
)
from decision_procedure import PredictionResult

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def evaluator(equations_file: Path, oracle_csv: Path) -> CompetitionEvaluator:
    return CompetitionEvaluator(str(equations_file), str(oracle_csv))


@pytest.fixture
def competition_file(tmp_path: Path) -> Path:
    """Create a small JSONL competition problem file."""
    problems = [
        {"hypothesis_id": 2, "target_id": 3, "answer": True},
        {"hypothesis_id": 3, "target_id": 4, "answer": False},
        {"hypothesis_id": 1, "target_id": 3, "answer": False},
        {"hypothesis_id": 4, "target_id": 1, "answer": True},
        {"hypothesis_id": 3, "target_id": 2, "answer": False},
    ]
    path = tmp_path / "test_problems.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        for p in problems:
            f.write(json.dumps(p) + "\n")
    return path


@pytest.fixture
def synthetic_json_file(tmp_path: Path) -> Path:
    """Create a small synthetic_problems.json file (list format)."""
    problems = [
        {
            "id": 1,
            "equation_1_id": 2,
            "equation_2_id": 3,
            "answer": True,
            "difficulty": "normal",
        },
        {
            "id": 2,
            "equation_1_id": 3,
            "equation_2_id": 4,
            "answer": False,
            "difficulty": "normal",
        },
        {
            "id": 3,
            "equation_1_id": 1,
            "equation_2_id": 3,
            "answer": False,
            "difficulty": "hard",
        },
    ]
    path = tmp_path / "synthetic_problems.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(problems, f)
    return path


# ---------------------------------------------------------------------------
# EvalResult
# ---------------------------------------------------------------------------


class TestEvalResult:
    def test_from_counts_basic(self):
        result = EvalResult.from_counts(tp=10, fp=2, tn=80, fn=8, elapsed_seconds=1.5)
        assert result.total == 100
        assert result.accuracy == pytest.approx(0.90)
        assert result.precision == pytest.approx(10 / 12)
        assert result.recall == pytest.approx(10 / 18)
        assert result.elapsed_seconds == 1.5

    def test_from_counts_all_correct(self):
        result = EvalResult.from_counts(tp=50, fp=0, tn=50, fn=0, elapsed_seconds=0.1)
        assert result.accuracy == pytest.approx(1.0)
        assert result.precision == pytest.approx(1.0)
        assert result.recall == pytest.approx(1.0)

    def test_from_counts_zero_positives(self):
        result = EvalResult.from_counts(tp=0, fp=0, tn=100, fn=0, elapsed_seconds=0.1)
        assert result.accuracy == pytest.approx(1.0)
        assert result.precision == 0.0  # no positive predictions
        assert result.recall == 0.0  # no actual positives

    def test_recall_when_most_true_pairs_are_missed(self):
        """Given 1 true pair found and 3 missed, When scored, Then recall is 1/4, not 0."""
        result = EvalResult.from_counts(tp=1, fp=0, tn=0, fn=3, elapsed_seconds=0.1)
        assert result.recall == pytest.approx(0.25)

    def test_from_counts_zero_total(self):
        result = EvalResult.from_counts(tp=0, fp=0, tn=0, fn=0, elapsed_seconds=0.0)
        assert result.accuracy == 0.0
        assert result.total == 0

    def test_confusion_matrix_structure(self):
        result = EvalResult.from_counts(tp=5, fp=3, tn=7, fn=2, elapsed_seconds=0.5)
        cm = result.confusion_matrix
        assert cm["predicted_true"]["actual_true"] == 5
        assert cm["predicted_true"]["actual_false"] == 3
        assert cm["predicted_false"]["actual_true"] == 2
        assert cm["predicted_false"]["actual_false"] == 7

    def test_f1_score(self):
        result = EvalResult.from_counts(tp=10, fp=2, tn=80, fn=8, elapsed_seconds=1.0)
        expected_f1 = 2 * result.precision * result.recall / (result.precision + result.recall)
        assert result.f1 == pytest.approx(expected_f1)

    def test_f1_zero_when_no_predictions(self):
        result = EvalResult.from_counts(tp=0, fp=0, tn=100, fn=0, elapsed_seconds=0.1)
        assert result.f1 == 0.0


# ---------------------------------------------------------------------------
# evaluate_full_matrix
# ---------------------------------------------------------------------------


class TestEvaluateFullMatrix:
    def test_returns_eval_result(self, evaluator: CompetitionEvaluator):
        result = evaluator.evaluate_full_matrix()
        assert isinstance(result, EvalResult)

    def test_total_matches_matrix_size(self, evaluator: CompetitionEvaluator):
        result = evaluator.evaluate_full_matrix()
        # 5x5 matrix = 25 cells, all should be evaluated (all 3 or -3)
        assert result.total == 25

    def test_accuracy_is_reasonable(self, evaluator: CompetitionEvaluator):
        result = evaluator.evaluate_full_matrix()
        # With a 5x5 test matrix the procedure should do well
        assert result.accuracy > 0.5

    def test_counts_sum_to_total(self, evaluator: CompetitionEvaluator):
        result = evaluator.evaluate_full_matrix()
        assert result.tp + result.fp + result.tn + result.fn == result.total

    def test_elapsed_time_recorded(self, evaluator: CompetitionEvaluator):
        result = evaluator.evaluate_full_matrix()
        assert result.elapsed_seconds >= 0.0

    def test_phase_breakdown_present(self, evaluator: CompetitionEvaluator):
        result = evaluator.evaluate_full_matrix()
        assert result.phase_breakdown is not None
        # At minimum P0-self should be present (diagonal)
        assert "P0-self" in result.phase_breakdown


# ---------------------------------------------------------------------------
# evaluate_competition_problems
# ---------------------------------------------------------------------------


class TestEvaluateCompetitionProblems:
    def test_returns_eval_result(self, evaluator: CompetitionEvaluator, competition_file: Path):
        result = evaluator.evaluate_competition_problems(str(competition_file))
        assert isinstance(result, EvalResult)

    def test_total_matches_problem_count(
        self, evaluator: CompetitionEvaluator, competition_file: Path
    ):
        result = evaluator.evaluate_competition_problems(str(competition_file))
        assert result.total == 5

    def test_counts_sum_to_total(self, evaluator: CompetitionEvaluator, competition_file: Path):
        result = evaluator.evaluate_competition_problems(str(competition_file))
        assert result.tp + result.fp + result.tn + result.fn == result.total

    def test_handles_json_format(self, evaluator: CompetitionEvaluator, synthetic_json_file: Path):
        """Should handle both JSONL and JSON array format."""
        result = evaluator.evaluate_competition_problems(str(synthetic_json_file))
        assert result.total == 3


# ---------------------------------------------------------------------------
# evaluate_by_category
# ---------------------------------------------------------------------------


class TestEvaluateByCategory:
    def test_returns_dict_of_eval_results(self, evaluator: CompetitionEvaluator):
        categories = evaluator.evaluate_by_category()
        assert isinstance(categories, dict)
        for key, val in categories.items():
            assert isinstance(key, str)
            assert isinstance(val, EvalResult)

    def test_categories_cover_all_pairs(self, evaluator: CompetitionEvaluator):
        categories = evaluator.evaluate_by_category()
        total = sum(er.total for er in categories.values())
        # Should cover all 25 pairs in 5x5 matrix
        assert total == 25

    def test_known_categories_present(self, evaluator: CompetitionEvaluator):
        categories = evaluator.evaluate_by_category()
        # Our small test set has collapse (eq2) and tautology (eq1)
        category_names = set(categories.keys())
        # At least "collapse" should be there since eq2 is collapse
        assert "collapse" in category_names

    def test_per_category_timing_is_measured_not_averaged(
        self, evaluator: CompetitionEvaluator, monkeypatch: pytest.MonkeyPatch
    ):
        """elapsed_seconds per category must reflect actual work in that category.

        Regression test for #45: previously elapsed was computed as
        ``total / n_categories`` so every category got the same number regardless
        of size. Using a monotonic counter clock, we verify the recorded times
        track distinct call counts, not an even division.
        """
        tick = {"n": 0}

        def fake_time() -> float:
            tick["n"] += 1
            return float(tick["n"])

        monkeypatch.setattr(ce.time, "time", fake_time)
        categories = evaluator.evaluate_by_category()
        times = sorted(r.elapsed_seconds for r in categories.values())
        # With the fake clock, every elapsed reading is a positive integer count
        # of clock ticks. An averaged implementation would produce identical
        # fractional values across all categories; a measured implementation
        # yields at least one category with a different integer count.
        assert any(t != times[0] for t in times), (
            "All per-category times identical under monotonic fake clock"
            " — implementation is averaging, not measuring."
        )


# ---------------------------------------------------------------------------
# Large matrices are scored on all cores
# ---------------------------------------------------------------------------


def test_parallel_scoring_gives_the_same_results(
    evaluator: CompetitionEvaluator, monkeypatch: pytest.MonkeyPatch
):
    def untimed(scores: tuple[EvalResult, dict[str, EvalResult]]):
        overall, categories = scores
        return (
            replace(overall, elapsed_seconds=0.0),
            {name: replace(r, elapsed_seconds=0.0) for name, r in categories.items()},
        )

    serial = untimed(evaluator.evaluate_matrix_with_categories())
    assert 0 < serial[0].tp < serial[0].total
    monkeypatch.setattr(decision_procedure, "_PARALLEL_FROM", 1)
    with mock.patch.object(
        ce, "ProcessPoolExecutor", wraps=decision_procedure.ProcessPoolExecutor
    ) as pool:
        assert untimed(evaluator.evaluate_matrix_with_categories()) == serial
    pool.assert_called_once()


def test_competition_mode_fails_when_there_are_no_problem_files(
    equations_file: Path, oracle_csv: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    argv = ["x", "--mode", "competition"]
    argv += ["--equations", str(equations_file), "--oracle", str(oracle_csv)]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit, match="No usable problem files"):
        ce.main()


def test_competition_mode_skips_a_saved_error_page(
    equations_file: Path,
    oracle_csv: Path,
    competition_file: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    """A failed download leaves the server's message where the problems should be."""
    folder = tmp_path / "research" / "data" / "etp" / "competition"
    folder.mkdir(parents=True)
    (folder / "normal.jsonl").write_text("Invalid username or password.\n", encoding="utf-8")
    competition_file.rename(folder / "hard.jsonl")
    monkeypatch.chdir(tmp_path)
    argv = ["x", "--mode", "competition"]
    argv += ["--equations", str(equations_file), "--oracle", str(oracle_csv)]
    monkeypatch.setattr("sys.argv", argv)
    ce.main()
    out = capsys.readouterr().out
    assert "Skipped" in out and "normal.jsonl is not a problem file" in out
    assert "Total pairs:  5" in out


# ---------------------------------------------------------------------------
# compare_versions
# ---------------------------------------------------------------------------


class TestCompareVersions:
    def test_compare_two_results(self):
        r1 = EvalResult.from_counts(tp=80, fp=5, tn=10, fn=5, elapsed_seconds=1.0)
        r2 = EvalResult.from_counts(tp=85, fp=3, tn=10, fn=2, elapsed_seconds=0.8)
        report = CompetitionEvaluator.compare_versions([("v1", r1), ("v2", r2)])
        assert isinstance(report, ComparisonReport)
        assert len(report.results) == 2
        assert report.best_version == "v2"

    def test_compare_single_result(self):
        r1 = EvalResult.from_counts(tp=50, fp=5, tn=40, fn=5, elapsed_seconds=1.0)
        report = CompetitionEvaluator.compare_versions([("only", r1)])
        assert report.best_version == "only"

    def test_compare_identifies_best_accuracy(self):
        low = EvalResult.from_counts(tp=50, fp=10, tn=30, fn=10, elapsed_seconds=2.0)
        high = EvalResult.from_counts(tp=90, fp=2, tn=5, fn=3, elapsed_seconds=1.0)
        report = CompetitionEvaluator.compare_versions([("low", low), ("high", high)])
        assert report.best_version == "high"


# ---------------------------------------------------------------------------
# CLI argument parsing
# ---------------------------------------------------------------------------


class TestCLIParsing:
    def test_default_mode_is_full(self):
        parser = build_parser()
        args = parser.parse_args([])
        assert args.mode == "full"

    def test_competition_mode(self):
        parser = build_parser()
        args = parser.parse_args(["--mode", "competition", "--problems", "test.jsonl"])
        assert args.mode == "competition"
        assert args.problems == "test.jsonl"

    def test_compare_mode(self):
        parser = build_parser()
        args = parser.parse_args(["--mode", "compare"])
        assert args.mode == "compare"

    def test_custom_data_paths(self):
        parser = build_parser()
        args = parser.parse_args(["--equations", "eq.txt", "--oracle", "impl.csv"])
        assert args.equations == "eq.txt"
        assert args.oracle == "impl.csv"


# ---------------------------------------------------------------------------
# Report formatting
# ---------------------------------------------------------------------------


class TestReportFormatting:
    def test_eval_result_report_string(self):
        result = EvalResult.from_counts(tp=10, fp=2, tn=80, fn=8, elapsed_seconds=1.5)
        report = result.report()
        assert "Accuracy" in report
        assert "Precision" in report
        assert "Recall" in report
        assert "F1" in report
        assert "TP" in report

    def test_comparison_report_string(self):
        r1 = EvalResult.from_counts(tp=80, fp=5, tn=10, fn=5, elapsed_seconds=1.0)
        r2 = EvalResult.from_counts(tp=85, fp=3, tn=10, fn=2, elapsed_seconds=0.8)
        report = CompetitionEvaluator.compare_versions([("v1", r1), ("v2", r2)])
        text = report.report()
        assert "v1" in text
        assert "v2" in text
        assert "Best" in text


# ---------------------------------------------------------------------------
# Scoring against known predictions
# ---------------------------------------------------------------------------


class _StubProcedure:
    """Predicts TRUE for the listed pairs only, so expected counts are exact."""

    def __init__(self, true_pairs: set[tuple[int, int]]):
        self.true_pairs = true_pairs
        self.calls = 0
        self.collapse_ids: frozenset[int] = frozenset()

    def predict(self, h_id: int, t_id: int) -> PredictionResult:
        self.calls += 1
        return PredictionResult((h_id, t_id) in self.true_pairs, "P6-default", "stub")

    def predict_bool(self, h_id: int, t_id: int) -> bool:
        return self.predict(h_id, t_id).prediction


def _counts(result: EvalResult) -> tuple[int, int, int, int]:
    return (result.tp, result.fp, result.tn, result.fn)


class TestScoring:
    """The fixture matrix has 13 TRUE cells out of 25."""

    @pytest.fixture
    def stub(self, evaluator: CompetitionEvaluator) -> _StubProcedure:
        # Three correct TRUE predictions (one on the collapse row) and one wrong.
        stub = _StubProcedure({(1, 1), (2, 5), (3, 1), (3, 4)})
        evaluator.procedure = stub  # type: ignore[assignment]
        return stub

    def test_full_matrix_counts(self, evaluator: CompetitionEvaluator, stub: _StubProcedure):
        assert _counts(evaluator.evaluate_full_matrix()) == (3, 1, 11, 10)

    def test_category_counts(self, evaluator: CompetitionEvaluator, stub: _StubProcedure):
        assert _counts(evaluator.evaluate_by_category()["collapse"]) == (1, 0, 0, 4)

    def test_overall_time_is_the_time_waited(
        self,
        evaluator: CompetitionEvaluator,
        stub: _StubProcedure,
        monkeypatch: pytest.MonkeyPatch,
    ):
        """Rows scored at the same time must not have their times added up."""
        ticks = iter(range(1000))
        monkeypatch.setattr(ce.time, "time", lambda: float(next(ticks)))
        overall, categories = evaluator.evaluate_matrix_with_categories()
        # Five rows of two readings each, between a first and a last reading.
        assert overall.elapsed_seconds == 11.0
        assert sum(r.elapsed_seconds for r in categories.values()) == 5.0

    def test_competition_counts(
        self, evaluator: CompetitionEvaluator, stub: _StubProcedure, competition_file: Path
    ):
        result = evaluator.evaluate_competition_problems(str(competition_file))
        assert _counts(result) == (0, 1, 2, 2)

    def test_full_mode_predicts_each_pair_once(
        self,
        evaluator: CompetitionEvaluator,
        stub: _StubProcedure,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        monkeypatch.setattr(ce, "CompetitionEvaluator", lambda *_a: evaluator)
        monkeypatch.setattr("sys.argv", ["competition_evaluator", "--mode", "full"])
        ce.main()
        assert stub.calls == 25
        assert "Category breakdown" in capsys.readouterr().out


class TestLoadProblemsValidation:
    """A malformed record must be rejected, not scored as a prediction."""

    @pytest.mark.parametrize(
        ("record", "message"),
        [
            ({"answer": True}, "missing hypothesis/target id"),
            ({"hypothesis_id": 1, "answer": True}, "missing hypothesis/target id"),
            ({"hypothesis_id": "1", "target_id": 2, "answer": True}, "non-integer hypothesis_id"),
            ({"hypothesis_id": 1, "target_id": True, "answer": True}, "non-integer target_id"),
            ({"hypothesis_id": 1, "target_id": 2}, "missing 'answer'"),
            ({"hypothesis_id": 1, "target_id": 2, "answer": "FALSE"}, "non-boolean 'answer'"),
            ({"hypothesis_id": 1, "target_id": 2, "answer": None}, "non-boolean 'answer'"),
        ],
    )
    def test_malformed_record_is_rejected(self, tmp_path: Path, record: dict, message: str):
        good = {"hypothesis_id": 1, "target_id": 2, "answer": True}
        path = tmp_path / "problems.jsonl"
        path.write_text(json.dumps(good) + "\n" + json.dumps(record) + "\n", encoding="utf-8")
        with pytest.raises(ValueError, match=f"record 1 .*{message}"):
            _load_problems(path)


def test_load_problems_reads_an_object_with_a_problems_list(tmp_path: Path):
    path = tmp_path / "problems.json"
    record = {"equation_1_id": 1, "equation_2_id": 2, "answer": False}
    path.write_text(json.dumps({"count": 1, "problems": [record]}, indent=2), encoding="utf-8")
    assert _load_problems(path) == [{"hypothesis_id": 1, "target_id": 2, "answer": False}]


def test_load_problems_reads_a_single_jsonl_record(tmp_path: Path):
    path = tmp_path / "problems.jsonl"
    record = {"hypothesis_id": 1, "target_id": 2, "answer": True}
    path.write_text(json.dumps(record), encoding="utf-8")
    assert _load_problems(path) == [record]


def test_elapsed_time_is_a_duration(tmp_path, evaluator):
    """Given one problem, When evaluated, Then the time is a duration, not a clock reading."""
    path = tmp_path / "one.jsonl"
    path.write_text('{"hypothesis_id": 3, "target_id": 1, "answer": true}\n', encoding="utf-8")
    result = evaluator.evaluate_competition_problems(str(path))
    assert (result.tp, result.total) == (1, 1)
    assert 0 <= result.elapsed_seconds < 60


@pytest.mark.parametrize(
    "result",
    [
        EvalResult.from_counts(tp=1, fp=0, tn=0, fn=0, elapsed_seconds=0.1),
        PredictionResult(prediction=True, phase="P2-collapse", reason="collapse"),
    ],
    ids=["evaluation", "prediction"],
)
def test_results_cannot_be_changed(result):
    """Given a result, When a field is set, Then it raises, so that reports stay as measured."""
    field = fields(result)[0].name
    with pytest.raises(FrozenInstanceError):
        setattr(result, field, None)
