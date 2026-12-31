"""Parse and analyze all 4694 ETP equations.

Each equation is a universally quantified identity over magmas (sets with
a binary operation ◇). Line N of equations.txt is Equation N.

Structural features extracted:
- Variable set and count
- Term depth
- Collapse detection (forces |M|=1)
- Tautology detection (LHS == RHS)
- Whether LHS is a single variable
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Literal

from implication_oracle import ImplicationOracle
from term import Term, forces_collapse, is_instance, op, parse_equation_terms, var

__all__ = [
    "Term",
    "op",
    "var",
    "parse_equation",
    "Equation",
    "ETPEquations",
    "StructuralClass",
]

StructuralClass = Literal["tautology", "collapse", "trivial_lhs", "trivial_rhs", "balanced"]


@dataclass(frozen=True)
class Equation:
    """A parsed equation. Structural features are computed once, on demand."""

    id: int
    text: str
    lhs: Term
    rhs: Term

    @cached_property
    def variables(self) -> frozenset[str]:
        return frozenset(self.lhs.variables() | self.rhs.variables())

    @property
    def var_count(self) -> int:
        return len(self.variables)

    @cached_property
    def max_depth(self) -> int:
        return max(self.lhs.depth(), self.rhs.depth())

    @property
    def lhs_is_var(self) -> bool:
        return self.lhs.is_var

    @property
    def rhs_is_var(self) -> bool:
        return self.rhs.is_var

    @cached_property
    def is_tautology(self) -> bool:
        return self.lhs == self.rhs


def parse_equation(eq_id: int, text: str) -> Equation:
    """Parse an equation string like ``x ◇ y = y ◇ x``."""
    text = text.strip()
    try:
        lhs, rhs = parse_equation_terms(text)
    except ValueError as exc:
        raise ValueError(f"Failed to parse equation {eq_id}: {exc}") from exc
    return Equation(id=eq_id, text=text, lhs=lhs, rhs=rhs)


class ETPEquations:
    """All 4694 ETP equations, parsed and indexed."""

    def __init__(self, equations_path: str | Path):
        self.equations: dict[int, Equation] = {}
        self._load(Path(equations_path))

    def _load(self, path: Path):
        """Parse every non-blank line as one equation.

        Collects all parse failures and raises them as a single
        :class:`ExceptionGroup`, so the caller sees every malformed line
        instead of just the first. Because loading happens in
        ``__init__``, callers cannot access partial results when this raises.
        """
        errors: list[ValueError] = []
        with open(path, encoding="utf-8") as f:
            for i, raw_line in enumerate(f, 1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    self.equations[i] = parse_equation(i, line)
                except ValueError as exc:
                    errors.append(exc)
        if errors:
            raise ExceptionGroup(f"{len(errors)} equation(s) failed to parse in {path}", errors)

    def __getitem__(self, eq_id: int) -> Equation:
        return self.equations[eq_id]

    def __len__(self) -> int:
        return len(self.equations)

    def __contains__(self, eq_id: int) -> bool:
        return eq_id in self.equations

    def ids(self) -> list[int]:
        return sorted(self.equations.keys())

    def is_collapse_structural(self, eq_id: int) -> bool:
        """Does the law's shape alone show that it forces ``|M| = 1``?

        See :func:`term.forces_collapse`. The oracle finds more collapse laws.
        """
        eq = self.equations[eq_id]
        return forces_collapse(eq.lhs, eq.rhs)

    def vars_in_target_not_in_hypothesis(self, h_id: int, t_id: int) -> frozenset[str]:
        """Variables in target equation not present in hypothesis."""
        h = self.equations[h_id]
        t = self.equations[t_id]
        return t.variables - h.variables

    def classify_structural(self, eq_id: int) -> StructuralClass:
        """Classify an equation by structural features alone (no oracle).

        Categories:
        - tautology: LHS == RHS (e.g. x = x)
        - collapse: forces |M|=1 (detected structurally)
        - trivial_lhs: LHS is a single variable (not tautology/collapse)
        - trivial_rhs: RHS is a single variable (not tautology/collapse)
        - balanced: both sides have operations
        """
        eq = self.equations[eq_id]
        if eq.is_tautology:
            return "tautology"
        if self.is_collapse_structural(eq_id):
            return "collapse"
        if eq.lhs_is_var:
            return "trivial_lhs"
        if eq.rhs_is_var:
            return "trivial_rhs"
        return "balanced"

    def is_substitution_instance(self, h_id: int, t_id: int) -> bool:
        """Can the target be obtained by substituting terms into the hypothesis?"""
        h, t = self.equations[h_id], self.equations[t_id]
        return is_instance((h.lhs, h.rhs), (t.lhs, t.rhs))


class ETPDataset:
    """The equations and the implication matrix, loaded together."""

    def __init__(
        self,
        equations_path: str | Path = "research/data/etp/equations.txt",
        implications_path: str | Path = "research/data/etp/implications.csv",
    ):
        self.equations = ETPEquations(equations_path)
        self.oracle = ImplicationOracle(implications_path)

    def summary(self) -> dict:
        """Return dataset-level summary statistics."""
        oracle_counts: Counter[str] = Counter()
        structural_counts: Counter[str] = Counter()
        for eq_id in self.equations.ids():
            oracle_counts[self.oracle.classify(eq_id)] += 1
            structural_counts[self.equations.classify_structural(eq_id)] += 1

        return {
            "total_equations": len(self.equations),
            "matrix_shape": self.oracle.shape,
            "classification_counts": dict(oracle_counts),
            "structural_counts": dict(structural_counts),
        }
