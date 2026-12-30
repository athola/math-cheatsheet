"""Competition evaluator for the decision procedure.

Evaluates the DecisionProcedure against:
- The full 22M implication matrix (batch mode)
- Competition problem sets (JSONL / JSON files)
- Breakdown by equation category

Reports accuracy, precision, recall, F1, and confusion matrix.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import decision_procedure
from decision_procedure import DecisionProcedure
from etp_equations import ETPEquations
from implication_oracle import ImplicationOracle
from metrics_utils import update_confusion


@dataclass(frozen=True)
class EvalResult:
    """Evaluation result with standard classification metrics.

    Frozen (#43) so consumer code cannot mutate metrics after a report is
    produced. Prefer :meth:`from_counts` — the bare constructor requires every
    derived metric (accuracy, precision, recall, f1, confusion_matrix) to be
    supplied consistently, which is easy to get wrong (#43).
    """

    accuracy: float
    precision: float
    recall: float
    f1: float
    tp: int
    fp: int
    tn: int
    fn: int
    total: int
    confusion_matrix: dict
    elapsed_seconds: float
    phase_breakdown: dict[str, dict] | None = None

    @classmethod
    def from_counts(
        cls,
        tp: int,
        fp: int,
        tn: int,
        fn: int,
        elapsed_seconds: float,
        phase_breakdown: dict[str, dict] | None = None,
    ) -> EvalResult:
        """Build an EvalResult from raw confusion matrix counts."""
        total = tp + fp + tn + fn
        accuracy = (tp + tn) / total if total > 0 else 0.0
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        confusion_matrix = {
            "predicted_true": {"actual_true": tp, "actual_false": fp},
            "predicted_false": {"actual_true": fn, "actual_false": tn},
        }
        return cls(
            accuracy=accuracy,
            precision=precision,
            recall=recall,
            f1=f1,
            tp=tp,
            fp=fp,
            tn=tn,
            fn=fn,
            total=total,
            confusion_matrix=confusion_matrix,
            elapsed_seconds=elapsed_seconds,
            phase_breakdown=phase_breakdown,
        )

    def report(self) -> str:
        """Format a human-readable report."""
        lines = [
            "Evaluation Results",
            "=" * 50,
            f"  Total pairs:  {self.total:,}",
            f"  Accuracy:     {self.accuracy:.4f}  ({self.accuracy:.2%})",
            f"  Precision:    {self.precision:.4f}",
            f"  Recall:       {self.recall:.4f}",
            f"  F1:           {self.f1:.4f}",
            "",
            "Confusion Matrix:",
            f"  TP={self.tp:,}  FP={self.fp:,}",
            f"  FN={self.fn:,}  TN={self.tn:,}",
            f"  Time: {self.elapsed_seconds:.2f}s",
        ]
        if self.phase_breakdown:
            lines.append("")
            lines.append("Phase Breakdown:")
            for phase, stats in sorted(self.phase_breakdown.items()):
                total_p = stats.get("total", 0)
                acc = stats.get("accuracy", 0.0)
                lines.append(f"  {phase:30s}  n={total_p:>8,}  acc={acc:.4f}")
        return "\n".join(lines)


@dataclass
class ComparisonReport:
    """Comparison of multiple evaluation runs."""

    results: list[tuple[str, EvalResult]]
    best_version: str

    def report(self) -> str:
        """Format a human-readable comparison report."""
        lines = [
            "Version Comparison",
            "=" * 60,
        ]
        for name, r in self.results:
            lines.append(
                f"  {name:20s}  acc={r.accuracy:.4f}  prec={r.precision:.4f}"
                f"  rec={r.recall:.4f}  f1={r.f1:.4f}  ({r.elapsed_seconds:.1f}s)"
            )
        lines.append("")
        lines.append(f"Best: {self.best_version}")
        return "\n".join(lines)


# One hypothesis row: its counts, its counts per phase, and the seconds it took.
RowScore = tuple[dict[str, int], dict[str, dict[str, int]], float]


def _no_counts() -> dict[str, int]:
    return {"tp": 0, "fp": 0, "tn": 0, "fn": 0}


def _add_counts(total: dict[str, int], counts: dict[str, int]) -> None:
    for cell, n in counts.items():
        total[cell] += n


class CompetitionEvaluator:
    """Evaluate the decision procedure against oracle and competition data."""

    def __init__(self, equations_path: str, oracle_path: str):
        self.equations = ETPEquations(equations_path)
        self.oracle = ImplicationOracle(oracle_path)
        self.procedure = DecisionProcedure(self.equations, self.oracle)

    def evaluate_full_matrix(self) -> EvalResult:
        """Evaluate against the full implication matrix with phase breakdown."""
        return self.evaluate_matrix_with_categories()[0]

    def evaluate_matrix_with_categories(self) -> tuple[EvalResult, dict[str, EvalResult]]:
        """Evaluate the full matrix once; return the overall and per-category results.

        Categories come from oracle.classify(): collapse, tautology, weak, mid, strong.

        A large matrix is scored on all cores. The overall ``elapsed_seconds`` is
        the time waited. Per category it is the sum of the time each hypothesis
        row takes, so the categories can add up to more than the overall time.
        """
        start = time.time()
        phase_stats: dict[str, dict] = {}
        category_counts: dict[str, dict[str, int]] = {}
        category_elapsed: dict[str, float] = {}

        for h_id, (counts, phases, elapsed) in zip(self.oracle._eq_ids, self._score_rows()):
            cat = self.oracle.classify(h_id)
            _add_counts(category_counts.setdefault(cat, _no_counts()), counts)
            for phase, phase_counts in phases.items():
                _add_counts(phase_stats.setdefault(phase, _no_counts()), phase_counts)
            category_elapsed[cat] = category_elapsed.get(cat, 0.0) + elapsed

        # Compute per-phase accuracy
        for ps in phase_stats.values():
            ps["total"] = sum(ps.values())
            ps["accuracy"] = (ps["tp"] + ps["tn"]) / ps["total"]

        categories = {
            cat: EvalResult.from_counts(
                tp=counts["tp"],
                fp=counts["fp"],
                tn=counts["tn"],
                fn=counts["fn"],
                elapsed_seconds=category_elapsed[cat],
            )
            for cat, counts in category_counts.items()
        }
        overall = EvalResult.from_counts(
            tp=sum(c["tp"] for c in category_counts.values()),
            fp=sum(c["fp"] for c in category_counts.values()),
            tn=sum(c["tn"] for c in category_counts.values()),
            fn=sum(c["fn"] for c in category_counts.values()),
            elapsed_seconds=time.time() - start,
            phase_breakdown=phase_stats,
        )
        return overall, categories

    def _score_rows(self) -> Iterable[RowScore]:
        """Score every hypothesis row in order, on all cores when there are many."""
        rows = range(len(self.oracle._eq_ids))
        if len(rows) < decision_procedure._PARALLEL_FROM:
            yield from map(self._score_row, rows)
            return

        self.procedure._provable  # Computed once here instead of once in every worker.
        with ProcessPoolExecutor(
            max_workers=os.cpu_count(), initializer=_worker_init, initargs=(self,)
        ) as pool:
            yield from pool.map(_worker_row, rows, chunksize=8)

    def _score_row(self, row: int) -> RowScore:
        counts = _no_counts()
        phases: dict[str, dict[str, int]] = {}
        h_id = self.oracle._eq_ids[row]
        start = time.time()
        for col, t_id in enumerate(self.oracle._col_eq_ids):
            actual = self.oracle.decode_truth(int(self.oracle._matrix[row, col]))
            if actual is None:
                continue
            result = self.procedure.predict(h_id, t_id)
            update_confusion(counts, result.prediction, actual)
            update_confusion(
                phases.setdefault(result.phase, _no_counts()), result.prediction, actual
            )
        return counts, phases, time.time() - start

    def evaluate_competition_problems(self, problems_path: str) -> EvalResult:
        """Evaluate against a JSONL or JSON competition problem file.

        Supports two formats:
        - JSONL: one JSON object per line with hypothesis_id, target_id, answer
        - JSON array: list of objects with equation_1_id, equation_2_id, answer
        """
        path = Path(problems_path)
        problems = _load_problems(path)

        t0 = time.time()
        counts: dict[str, int] = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}

        for prob in problems:
            h_id = prob["hypothesis_id"]
            t_id = prob["target_id"]
            actual = prob["answer"]
            predicted = self.procedure.predict_bool(h_id, t_id)
            update_confusion(counts, predicted, actual)

        elapsed = time.time() - t0
        return EvalResult.from_counts(
            tp=counts["tp"],
            fp=counts["fp"],
            tn=counts["tn"],
            fn=counts["fn"],
            elapsed_seconds=elapsed,
        )

    def evaluate_by_category(self) -> dict[str, EvalResult]:
        """Evaluate full matrix, broken down by hypothesis equation category."""
        return self.evaluate_matrix_with_categories()[1]

    @staticmethod
    def compare_versions(
        labeled_results: list[tuple[str, EvalResult]],
    ) -> ComparisonReport:
        """Compare multiple evaluation results and identify the best."""
        if not labeled_results:
            raise ValueError("Need at least one result to compare")

        best_name = max(labeled_results, key=lambda x: x[1].accuracy)[0]
        return ComparisonReport(results=labeled_results, best_version=best_name)


def _worker_init(evaluator: CompetitionEvaluator) -> None:
    global _worker_evaluator
    _worker_evaluator = evaluator


_worker_evaluator: CompetitionEvaluator


def _worker_row(row: int) -> RowScore:
    return _worker_evaluator._score_row(row)


def _load_problems(path: Path) -> list[dict]:
    """Load problems from JSONL, a JSON array or an object with a "problems" list."""
    content = path.read_text(encoding="utf-8").strip()

    try:
        document = json.loads(content)
    except json.JSONDecodeError:
        document = None  # several documents, so JSONL

    if isinstance(document, list):
        raw = document
    elif isinstance(document, dict) and "problems" in document:
        raw = document["problems"]
    else:
        # JSONL: one JSON object per line
        raw = []
        for line in content.splitlines():
            line = line.strip()
            if line:
                try:
                    raw.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"{path} is not a problem file; it contains {line[:80]!r}"
                    ) from exc

    # Normalize field names, validating each record. A missing id would reach the
    # procedure as ``None`` and predict TRUE through the ``None == None``
    # self-implication check, and a string answer such as "FALSE" is truthy.
    problems = []
    for idx, obj in enumerate(raw):
        prob: dict = {}
        h = obj.get("hypothesis_id")
        prob["hypothesis_id"] = h if h is not None else obj.get("equation_1_id")
        t = obj.get("target_id")
        prob["target_id"] = t if t is not None else obj.get("equation_2_id")
        if prob["hypothesis_id"] is None or prob["target_id"] is None:
            raise ValueError(
                f"Problem record {idx} is missing hypothesis/target id "
                f"(need hypothesis_id/equation_1_id and target_id/equation_2_id): {obj!r}"
            )
        for key in ("hypothesis_id", "target_id"):
            if type(prob[key]) is not int:
                raise ValueError(f"Problem record {idx} has a non-integer {key}: {obj!r}")
        if "answer" not in obj:
            raise ValueError(f"Problem record {idx} is missing 'answer': {obj!r}")
        if not isinstance(obj["answer"], bool):
            raise ValueError(f"Problem record {idx} has a non-boolean 'answer': {obj!r}")
        prob["answer"] = obj["answer"]
        problems.append(prob)
    return problems


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Evaluate the decision procedure against oracle and competition data"
    )
    parser.add_argument(
        "--mode",
        choices=["full", "competition", "compare"],
        default="full",
        help="Evaluation mode (default: full)",
    )
    parser.add_argument(
        "--equations",
        default="research/data/etp/equations.txt",
        help="Path to equations file",
    )
    parser.add_argument(
        "--oracle",
        default="research/data/etp/implications.csv",
        help="Path to implication matrix CSV",
    )
    parser.add_argument(
        "--problems",
        default=None,
        help="Path to competition problems file (JSONL or JSON)",
    )
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    print("Loading data...")
    evaluator = CompetitionEvaluator(args.equations, args.oracle)
    print(f"  Equations: {len(evaluator.equations)}")
    print(f"  Collapse:  {len(evaluator.procedure.collapse_ids)}")

    if args.mode == "full":
        print("\nEvaluating full matrix...")
        result, categories = evaluator.evaluate_matrix_with_categories()
        print(result.report())

        print("\n\nCategory breakdown:")
        print("=" * 60)
        for cat, cat_result in sorted(categories.items()):
            print(
                f"  {cat:12s}  n={cat_result.total:>8,}  "
                f"acc={cat_result.accuracy:.4f}  "
                f"prec={cat_result.precision:.4f}  "
                f"rec={cat_result.recall:.4f}"
            )

    elif args.mode == "competition":
        if not args.problems:
            folder = Path("research/data/etp/competition")
            names = ("normal.jsonl", "hard.jsonl", "synthetic_problems.json")
            scored = 0
            for path in (folder / name for name in names if (folder / name).exists()):
                print(f"\nEvaluating: {path}")
                try:
                    print(evaluator.evaluate_competition_problems(str(path)).report())
                    scored += 1
                except ValueError as exc:
                    print(f"Skipped: {exc}")
                print()
            if not scored:
                raise SystemExit(f"No usable problem files in {folder}; use --problems")
        else:
            result = evaluator.evaluate_competition_problems(args.problems)
            print(result.report())

    elif args.mode == "compare":
        print("\nRunning full matrix evaluation for comparison...")
        result = evaluator.evaluate_full_matrix()
        report = CompetitionEvaluator.compare_versions([("current", result)])
        print(report.report())


if __name__ == "__main__":
    main()
