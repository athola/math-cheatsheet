#!/usr/bin/env python3
"""Enforce a minimum decision-procedure accuracy threshold.

Intended for CI (#23). Two checks must both reach the threshold:

1. A seeded random sample of the ETP implication matrix, scored through
   ``DecisionProcedure``. The procedure doesn't get the labels computed from the
   matrix, so this says how much it can prove, not how much it can look up.
2. The curated known-answer problems, run through the harness, whose
   "Accuracy: X.XX%" line is parsed.

Usage:
    python scripts/check_accuracy_gate.py [--threshold PCT] [--cheatsheet PATH]
                                          [--sample N] [--seed N]

Exit status: 0 when both checks pass, 1 when either is below the threshold,
2 when one of them cannot be measured.
"""

from __future__ import annotations

import argparse
import random
import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
for _dir in (PROJECT_ROOT / "src", PROJECT_ROOT / "scripts"):
    if str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

from competition_sim import sample_pairs, wilson_ci  # noqa: E402

from decision_procedure import DecisionProcedure  # noqa: E402
from etp_equations import ETPEquations  # noqa: E402
from implication_oracle import ImplicationOracle  # noqa: E402

ETP_DIR = PROJECT_ROOT / "research" / "data" / "etp"


def run_harness(cheatsheet: Path) -> str:
    """Invoke the accuracy harness and capture its stdout."""
    proc = subprocess.run(
        [sys.executable, "-m", "cheatsheet_harness", "accuracy", str(cheatsheet)],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
        env=None,
    )
    output = proc.stdout + proc.stderr
    if proc.returncode != 0:
        print(output, file=sys.stderr)
        raise SystemExit(f"Harness exited with status {proc.returncode} — see output above.")
    return output


def parse_accuracy_pct(text: str) -> float | None:
    """Extract the accuracy as a percentage from the harness output."""
    m = re.search(r"Accuracy[^0-9]*([0-9]+(?:\.[0-9]+)?)\s*%", text)
    if m:
        return float(m.group(1))
    m = re.search(r"Accuracy[^0-9]*(0?\.[0-9]+)\b", text)
    if m:
        return float(m.group(1)) * 100.0
    return None


def score_matrix_sample(equations: Path, matrix: Path, n: int, seed: int) -> tuple[int, int]:
    """Score ``n`` seeded random pairs of the matrix; return ``(correct, n)``."""
    oracle = ImplicationOracle(matrix)
    procedure = DecisionProcedure(ETPEquations(equations))
    pairs = sample_pairs(oracle, n, random.Random(seed))
    correct = sum(procedure.predict_bool(h_id, t_id) == actual for h_id, t_id, actual in pairs)
    return correct, n


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enforce a minimum accuracy threshold.")
    parser.add_argument(
        "--threshold",
        type=float,
        default=98.0,
        help="Minimum acceptable accuracy percentage (default: 98.0).",
    )
    parser.add_argument(
        "--cheatsheet",
        type=Path,
        default=PROJECT_ROOT / "cheatsheet" / "competition-v1.txt",
        help="Path to the cheatsheet file.",
    )
    parser.add_argument(
        "--sample",
        type=int,
        default=50_000,
        help="Matrix pairs to score (default: 50000, about +/-0.2 points at 95%% confidence).",
    )
    parser.add_argument("--seed", type=int, default=0, help="Sampling seed (default: 0).")
    parser.add_argument("--equations", type=Path, default=ETP_DIR / "equations.txt")
    parser.add_argument("--matrix", type=Path, default=ETP_DIR / "implications.csv")
    args = parser.parse_args(argv)
    if args.sample <= 0:
        parser.error("--sample must be positive")

    for path in (args.cheatsheet, args.equations, args.matrix):
        if not path.is_file():
            print(f"File not found: {path}", file=sys.stderr)
            return 2

    output = run_harness(args.cheatsheet)
    print(output)
    curated_pct = parse_accuracy_pct(output)
    if curated_pct is None:
        print("Could not parse accuracy from harness output.", file=sys.stderr)
        return 2

    correct, total = score_matrix_sample(args.equations, args.matrix, args.sample, args.seed)
    low, high = wilson_ci(correct, total)
    matrix_pct = 100 * correct / total

    print(f"Curated problems: {curated_pct:.2f}%")
    print(
        f"Matrix sample:    {matrix_pct:.3f}% ({correct}/{total}, seed {args.seed},"
        f" 95% CI [{100 * low:.2f}%, {100 * high:.2f}%])"
    )
    print(f"Threshold:        {args.threshold:.2f}%")

    failed = False
    for name, pct in (("curated problems", curated_pct), ("matrix sample", matrix_pct)):
        if pct < args.threshold:
            print(
                f"FAIL: accuracy on {name} {pct:.3f}% is below threshold {args.threshold:.2f}%",
                file=sys.stderr,
            )
            failed = True
    if failed:
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
