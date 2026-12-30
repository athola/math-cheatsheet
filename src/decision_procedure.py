"""Multi-phase decision procedure for equational implications.

Given (hypothesis_id, target_id), returns a TRUE/FALSE prediction. Phases run
in this order, and the first one to answer wins:

  0: Self-implication (identical equations → TRUE)
  1: Tautology target (E1: x=x → TRUE)
  2: Collapse hypothesis (oracle-labeled → TRUE)
  3: Tautology hypothesis + non-tautology target → FALSE
  5a: Equivalence class lookup (same oracle row → TRUE)
  5: Substitution instance (→ TRUE)
  5b/5c: Proof or counterexample from equation_analyzer (→ TRUE/FALSE)
  5d: Proof by equational completion, chained through other laws (→ TRUE)
  4: New variables in target (→ FALSE, heuristic)
  6: Default (→ FALSE)

Phases 2 and 5a read their labels from the answer matrix, so accuracy measured
with an oracle is not accuracy on unseen equations. Phases 4 and 6 are guesses:
they run last so that they never override a proof.
"""

from __future__ import annotations

import logging
import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import cached_property
from typing import Final, Literal, get_args

import numpy as np

from equation_analyzer import (
    Equation,
    ImplicationVerdict,
    analyze_implication,
)
from etp_equations import ETPEquations
from implication_oracle import ImplicationOracle
from proof_cache import load_or_prove

logger = logging.getLogger(__name__)

# Below this many equations, starting worker processes costs more than it saves.
_PARALLEL_FROM: Final = 200


# The closed set of phase labels (#53). P5b and P5c carry the analyzer phase in
# parentheses, for example ``P5b-structural(Phase 6)``.
DecisionPhase = Literal[
    "P0-self",
    "P1-taut-target",
    "P2-collapse",
    "P3-taut-hyp",
    "P4-new-vars",
    "P5-substitution",
    "P5a-equiv-class",
    "P5b-structural",
    "P5c-structural",
    "P5d-completion",
    "P6-default",
]

_VALID_PHASES: Final[tuple[str, ...]] = get_args(DecisionPhase)


@dataclass(frozen=True)
class PredictionResult:
    """Outcome of one decision-procedure call (immutable, #43).

    ``phase`` must be a :data:`DecisionPhase`, optionally followed by a
    parenthesised detail; anything else raises ``ValueError`` (#53).
    """

    prediction: bool
    phase: str
    reason: str

    def __post_init__(self) -> None:
        if self.phase.split("(", 1)[0] not in _VALID_PHASES:
            raise ValueError(
                f"PredictionResult.phase {self.phase!r} is not in the closed taxonomy"
                f" {_VALID_PHASES}. Add new phases to DecisionPhase."
            )


class DecisionProcedure:
    """Predict whether hypothesis implies target using structural rules."""

    def __init__(
        self,
        equations: ETPEquations,
        oracle: ImplicationOracle | None = None,
    ):
        self.equations = equations
        self.oracle = oracle
        self._structures: dict[int, Equation] = {}
        # Ground truth, when an oracle is available
        self._collapse_ids: frozenset[int] = frozenset(
            eq_id for eq_id in equations.ids() if oracle is not None and oracle.is_collapse(eq_id)
        )

    @property
    def collapse_ids(self) -> frozenset[int]:
        return self._collapse_ids

    def predict(self, h_id: int, t_id: int) -> PredictionResult:
        """Run the full decision procedure.

        Raises ``KeyError`` if either id is not in the equation catalog.

        Logs the deciding phase at ``DEBUG`` level for every call
        (regression #30). Enable via ``logging.getLogger('decision_procedure')
        .setLevel(logging.DEBUG)``.
        """
        unknown = [eq_id for eq_id in (h_id, t_id) if eq_id not in self.equations]
        if unknown:
            raise KeyError(f"predict: unknown equation id(s) {unknown}")
        result = self._predict(h_id, t_id)
        logger.debug("E%d => E%d : %s (%s)", h_id, t_id, result.prediction, result.phase)
        return result

    def _predict(self, h_id: int, t_id: int) -> PredictionResult:
        """Actual decision logic; public ``predict`` wraps with logging."""
        phases = [
            self._phase_0_self,
            self._phase_1_taut_target,
            self._phase_2_collapse,
            self._phase_3_taut_hyp,
            self._phase_5a_equiv_class,
            self._phase_5_substitution,
            self._phase_5bc_structural,
            self._phase_5d_completion,
            self._phase_4_new_vars,
        ]
        for phase_fn in phases:
            result = phase_fn(h_id, t_id)
            if result is not None:
                return result
        return PredictionResult(False, "P6-default", "No rule matched, default FALSE")

    def _phase_0_self(self, h_id: int, t_id: int) -> PredictionResult | None:
        if h_id == t_id:
            return PredictionResult(True, "P0-self", "Identical equations")
        return None

    def _phase_1_taut_target(self, h_id: int, t_id: int) -> PredictionResult | None:
        if self.equations[t_id].is_tautology:
            return PredictionResult(True, "P1-taut-target", "Target is tautology")
        return None

    def _phase_2_collapse(self, h_id: int, t_id: int) -> PredictionResult | None:
        if h_id in self._collapse_ids:
            return PredictionResult(True, "P2-collapse", "Hypothesis is collapse")
        return None

    def _phase_3_taut_hyp(self, h_id: int, t_id: int) -> PredictionResult | None:
        if self.equations[h_id].is_tautology:
            return PredictionResult(False, "P3-taut-hyp", "Tautology implies only itself")
        return None

    def _phase_4_new_vars(self, h_id: int, t_id: int) -> PredictionResult | None:
        new_vars = self.equations.vars_in_target_not_in_hypothesis(h_id, t_id)
        if new_vars:
            return PredictionResult(
                False,
                "P4-new-vars",
                f"Target has new variable(s) {sorted(new_vars)}; heuristic default FALSE, no proof",
            )
        return None

    def _phase_5_substitution(self, h_id: int, t_id: int) -> PredictionResult | None:
        if self.equations.is_substitution_instance(h_id, t_id):
            return PredictionResult(
                True, "P5-substitution", "Target is substitution instance of hypothesis"
            )
        return None

    def _phase_5a_equiv_class(self, h_id: int, t_id: int) -> PredictionResult | None:
        # Equations with identical implication row profiles mutually imply each other.
        # Proof: if rows are identical then matrix[h,t] == matrix[t,t] == TRUE (diagonal).
        if self.oracle is None:
            return None
        h_class = self.oracle.equivalence_class(h_id)
        t_class = self.oracle.equivalence_class(t_id)
        if h_class is not None and t_class is not None and h_class == t_class:
            return PredictionResult(
                True, "P5a-equiv-class", "Same equivalence class (identical row profiles)"
            )
        return None

    def _structure(self, eq_id: int) -> Equation:
        """The analyzer's form of an equation, kept because it remembers its models."""
        structure = self._structures.get(eq_id)
        if structure is None:
            equation = self.equations[eq_id]
            structure = self._structures[eq_id] = Equation(equation.lhs, equation.rhs)
        return structure

    def _phase_5bc_structural(self, h_id: int, t_id: int) -> PredictionResult | None:
        result = analyze_implication(self._structure(h_id), self._structure(t_id))
        if result.verdict is ImplicationVerdict.UNKNOWN:
            return None
        if result.verdict is ImplicationVerdict.TRUE:
            return PredictionResult(True, f"P5b-structural({result.phase})", result.reason)
        return PredictionResult(False, f"P5c-structural({result.phase})", result.reason)

    @cached_property
    def _provable(self) -> np.ndarray:
        """``[h, t]`` by position in ``ids()``; built the first time it is needed."""
        laws = [self.equations[eq_id] for eq_id in self.equations.ids()]
        return load_or_prove([(law.lhs, law.rhs) for law in laws])

    @cached_property
    def _position(self) -> dict[int, int]:
        return {eq_id: i for i, eq_id in enumerate(self.equations.ids())}

    def _phase_5d_completion(self, h_id: int, t_id: int) -> PredictionResult | None:
        if self._provable[self._position[h_id], self._position[t_id]]:
            return PredictionResult(
                True, "P5d-completion", "Derived from the hypothesis by equational completion"
            )
        return None

    def predict_bool(self, h_id: int, t_id: int) -> bool:
        """Simple bool prediction for accuracy evaluation."""
        return self.predict(h_id, t_id).prediction

    def evaluate(self) -> dict[str, object]:
        """Evaluate against the oracle's full matrix, on all cores when it is large."""
        if not self.oracle:
            raise ValueError("Need oracle for evaluation")

        ids = self.equations.ids()
        if len(ids) < _PARALLEL_FROM:
            return self.oracle.accuracy_of(self.predict_bool)

        self._provable  # Computed once here instead of once in every worker.
        with ProcessPoolExecutor(
            max_workers=os.cpu_count(), initializer=_worker_init, initargs=(self,)
        ) as pool:
            rows = dict(zip(ids, pool.map(_worker_row, ids, chunksize=8)))
        return self.oracle.accuracy_of(lambda h_id, t_id: rows[h_id][self._position[t_id]])


def _worker_init(procedure: DecisionProcedure) -> None:
    global _worker_procedure
    _worker_procedure = procedure


_worker_procedure: DecisionProcedure


def _worker_row(h_id: int) -> list[bool]:
    return [
        _worker_procedure.predict_bool(h_id, t_id) for t_id in _worker_procedure.equations.ids()
    ]


if __name__ == "__main__":
    print("Loading data...")
    eqs = ETPEquations("research/data/etp/equations.txt")
    oracle = ImplicationOracle("research/data/etp/implications.csv")
    proc = DecisionProcedure(eqs, oracle)

    print(f"Equations: {len(eqs)}")
    print(f"Collapse equations: {len(proc.collapse_ids)}")

    print("\nEvaluating full 22M matrix...")
    t0 = time.time()
    result = proc.evaluate()
    elapsed = time.time() - t0

    print(f"Time: {elapsed:.1f}s")
    print(f"Accuracy: {result['accuracy']:.4f}")
    print(f"  TP={result['tp']:,}  FP={result['fp']:,}")
    print(f"  TN={result['tn']:,}  FN={result['fn']:,}")
    print(f"  Precision={result['precision']:.4f}  Recall={result['recall']:.4f}")
