"""Equation structure analyzer for equational implication problems.

Every TRUE is backed by a proof and every FALSE by a magma (or, in Phase 1e,
by the free magma). When neither is found the answer is UNKNOWN.

- Phase 1: Instant decisions (identity, tautology, collapse)
- Phase 5: Determined operation detection (projections, constant law)
- Phase 3: Substitution instances, including renaming and swapped sides
- Phase 4: Counterexample search in the canonical magmas
- Phase 4b: Exhaustive 2-element search
- Phase 6: Rewrite analysis (orient H as a rule, reduce both sides of T)
- Phase 8: Inconclusive (UNKNOWN)

The phases are listed in the order they run. Numbers 2 and 7 belonged to
size and variable-count heuristics that could answer FALSE for implications
that hold; they are not reused.

Based on techniques from the Equational Theories Project (Tao et al., 2024-2025)
and Birkhoff's completeness theorem for equational logic.
"""

from __future__ import annotations

import functools
import itertools
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Literal

from cayley import freeze_table
from term import (
    NodeType,
    Term,
    canonical_var_op_sides,
    is_instance,
    match_pattern,
    op,
    parse_equation_terms,
    var,
)

logger = logging.getLogger(__name__)

# Why a Phase 6 rewrite stopped (#60).
RewriteStatus = Literal["normal_form", "budget", "cycle"]

# Re-export canonical names for existing callers.
__all__ = [
    "NodeType",
    "Term",
    "Equation",
    "parse_equation",
    "var",
    "op",
]


@dataclass(frozen=True)
class Equation:
    """An equational law: lhs = rhs, universally quantified."""

    lhs: Term
    rhs: Term

    def variables(self) -> set[str]:
        return self.lhs.variables() | self.rhs.variables()

    def max_depth(self) -> int:
        return max(self.lhs.depth(), self.rhs.depth())

    def total_ops(self) -> int:
        return self.lhs.size() + self.rhs.size()

    def substitute(self, mapping: dict[str, Term]) -> Equation:
        return Equation(self.lhs.substitute(mapping), self.rhs.substitute(mapping))

    def holds_in(self, table: Sequence[Sequence[int]], n: int) -> bool:
        """Check if this equation holds in the magma with n elements."""
        variables = sorted(self.variables())
        for assignment_tuple in itertools.product(range(n), repeat=len(variables)):
            assignment = dict(zip(variables, assignment_tuple))
            if self.lhs.evaluate(table, assignment) != self.rhs.evaluate(table, assignment):
                return False
        return True

    def __str__(self) -> str:
        return f"{self.lhs} = {self.rhs}"


def parse_equation(s: str) -> Equation:
    """Parse an equation string like ``x * (y * z) = (x * y) * z``."""
    lhs, rhs = parse_equation_terms(s)
    return Equation(lhs, rhs)


# --- Canonical Counterexample Magmas ---


@dataclass(frozen=True)
class CounterexampleMagma:
    """A named finite magma, immutable and hashable (#58).

    The table is validated at construction, because "H holds and T fails here"
    is what this project calls a refutation. Lists are accepted and stored as
    tuples.
    """

    name: str
    size: int
    table: tuple[tuple[int, ...], ...]
    properties: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "table", freeze_table(self.size, self.table))
        object.__setattr__(self, "properties", tuple(self.properties))

    def satisfies(self, eq: Equation) -> bool:
        return eq.holds_in(self.table, self.size)


# The 7 canonical magmas from the v3 cheatsheet.
# Exposed as a tuple so the module-level constant cannot be mutated by callers
# (regression #41). Iteration semantics are identical to the former list.
CANONICAL_MAGMAS: tuple[CounterexampleMagma, ...] = (
    CounterexampleMagma(
        "LP (Left Projection)",
        2,
        ((0, 0), (1, 1)),
        ("associative", "idempotent", "NOT commutative"),
    ),
    CounterexampleMagma(
        "RP (Right Projection)",
        2,
        ((0, 1), (0, 1)),
        ("associative", "idempotent", "NOT commutative"),
    ),
    CounterexampleMagma(
        "C0 (Constant Zero)",
        2,
        ((0, 0), (0, 0)),
        ("associative", "commutative", "NOT idempotent"),
    ),
    CounterexampleMagma(
        "XR (XOR / Z2 addition)",
        2,
        ((0, 1), (1, 0)),
        ("commutative", "associative", "has identity", "NOT idempotent"),
    ),
    CounterexampleMagma(
        "CM (Commutative Non-Associative)",
        2,
        ((1, 1), (1, 0)),
        ("commutative", "NOT associative"),
    ),
    CounterexampleMagma(
        "N1 (Non-comm Non-assoc)",
        2,
        ((0, 0), (1, 0)),
        ("NOT commutative", "NOT associative"),
    ),
    CounterexampleMagma(
        "Z3 (Z/3Z addition)",
        3,
        ((0, 1, 2), (1, 2, 0), (2, 0, 1)),
        ("commutative", "associative", "has identity", "NOT idempotent"),
    ),
)

# All 16 possible 2-element magma tables (tuple to prevent mutation — #41).
ALL_SIZE_2_MAGMAS: tuple[CounterexampleMagma, ...] = tuple(
    CounterexampleMagma(
        f"M2_{i:04b}",
        2,
        ((i >> 3 & 1, i >> 2 & 1), (i >> 1 & 1, i & 1)),
    )
    for i in range(16)
)


# Bounded so long-running consumers cannot grow it without limit (#58); 8192
# covers the 4694-equation corpus.
@functools.lru_cache(maxsize=8192)
def _size_2_satisfactions(eq: Equation) -> frozenset[int]:
    """Indices of ``ALL_SIZE_2_MAGMAS`` that satisfy ``eq``.

    Cached per equation, so a full-corpus run evaluates each equation against
    the 16 magmas once instead of once per pair.
    """
    return frozenset(
        i for i, magma in enumerate(ALL_SIZE_2_MAGMAS) if eq.holds_in(magma.table, magma.size)
    )


@functools.lru_cache(maxsize=8192)
def _canonical_satisfactions(eq: Equation) -> frozenset[int]:
    """Indices of ``CANONICAL_MAGMAS`` that satisfy ``eq``, cached like the above."""
    return frozenset(i for i, magma in enumerate(CANONICAL_MAGMAS) if magma.satisfies(eq))


# --- Analysis Functions ---


class ImplicationVerdict(Enum):
    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class AnalysisResult:
    """Outcome of one ``analyze_implication`` call (immutable, #58).

    ``counterexample`` is set for every FALSE except Phase 1e, whose witness is
    the free magma.
    """

    verdict: ImplicationVerdict
    phase: str
    reason: str
    counterexample: CounterexampleMagma | None = None


def analyze_implication(h: Equation, t: Equation) -> AnalysisResult:
    """Decide whether ``h`` implies ``t``, or answer UNKNOWN."""

    # Phase 1: Instant decisions
    if h == t:
        return AnalysisResult(ImplicationVerdict.TRUE, "Phase 1a", "Identical equations")

    if _is_tautology(t):
        return AnalysisResult(ImplicationVerdict.TRUE, "Phase 1b", "Target is tautology")

    if _is_collapse(h):
        return AnalysisResult(ImplicationVerdict.TRUE, "Phase 1c", "Hypothesis is collapse law")

    if _is_tautology(h):
        return AnalysisResult(
            ImplicationVerdict.FALSE, "Phase 1e", "Hypothesis is tautology, T is not"
        )

    # Phase 5: H fixes the operation completely, so one magma settles T.
    determined = _detect_determined_operation(h)
    if determined is not None:
        if determined.satisfies(t):
            return AnalysisResult(
                ImplicationVerdict.TRUE,
                "Phase 5",
                f"H forces {determined.name}; T holds in that magma",
            )
        return AnalysisResult(
            ImplicationVerdict.FALSE,
            "Phase 5",
            f"H forces {determined.name}; T fails in that magma",
            determined,
        )

    # Phase 3: Substitution instances
    if is_instance((h.lhs, h.rhs), (t.lhs, t.rhs)):
        return AnalysisResult(
            ImplicationVerdict.TRUE, "Phase 3", "T is a substitution instance of H"
        )

    # Phase 4: Counterexample testing (canonical magmas)
    witnesses = _canonical_satisfactions(h) - _canonical_satisfactions(t)
    if witnesses:
        magma = CANONICAL_MAGMAS[min(witnesses)]
        return AnalysisResult(
            ImplicationVerdict.FALSE, "Phase 4", f"Counterexample: {magma.name}", magma
        )

    # Phase 4b: Exhaustive 2-element search
    witnesses = _size_2_satisfactions(h) - _size_2_satisfactions(t)
    if witnesses:
        magma = ALL_SIZE_2_MAGMAS[min(witnesses)]  # deterministic: smallest index
        return AnalysisResult(
            ImplicationVerdict.FALSE,
            "Phase 4b",
            f"Counterexample: {magma.name} table={magma.table}",
            magma,
        )

    # Phase 6: Rewrite analysis
    rewrite_proof = _phase6_rewrite(h, t)
    if rewrite_proof is not None:
        return rewrite_proof

    # A larger or deeper T, or one with new variables, may still follow from H,
    # so size is not evidence either way. Callers choose their own default.
    return AnalysisResult(
        ImplicationVerdict.UNKNOWN,
        "Phase 8",
        "Inconclusive: no proof or counterexample found",
    )


def _is_tautology(eq: Equation) -> bool:
    """Check if both sides of the equation are structurally identical."""
    return eq.lhs == eq.rhs


def _is_collapse(eq: Equation) -> bool:
    """Check if the equation forces |M|=1 (singleton/collapse).

    Covers both "x = y" and extended forms like "x = f(y,z,...)" where x
    does not appear in f.  Proof: fix any p,q ∈ M; assign the "fresh"
    variable to p and all others to q — the equation gives p = q.
    """
    if eq.lhs.node_type == NodeType.VAR and eq.lhs.name not in eq.rhs.variables():
        return True
    if eq.rhs.node_type == NodeType.VAR and eq.rhs.name not in eq.lhs.variables():
        return True
    return False


# --- Phase 6 helpers: rewrite analysis ---

# Cap on rewrite steps per orientation per side of T.
# Depth 8 is generous for single-rule systems (idempotence closes in 2 steps on
# depth-3 terms; associativity normalisation is bounded by term size) and keeps
# the worst case on a 10-token target well under a millisecond.
_PHASE6_MAX_STEPS = 8


def _rewrite_once(term: Term, rule_lhs: Term, rule_rhs: Term) -> Term | None:
    """Apply rule ``rule_lhs → rule_rhs`` at the outermost leftmost position.

    Returns the rewritten term, or None if no position matches. Tries the
    whole term first, then the left child, then the right child. This is the
    standard leftmost-outermost (normal-order) rewrite strategy — it avoids
    wasted work on sub-terms that will be rewritten at the parent.
    """
    bindings: dict[str, Term] = {}
    if match_pattern(rule_lhs, term, bindings):
        return rule_rhs.substitute(bindings)
    if term.node_type == NodeType.OP:
        left, right = term._lr()
        left_new = _rewrite_once(left, rule_lhs, rule_rhs)
        if left_new is not None:
            return op(left_new, right)
        right_new = _rewrite_once(right, rule_lhs, rule_rhs)
        if right_new is not None:
            return op(left, right_new)
    return None


def _rewrite_trail(
    term: Term, rule_lhs: Term, rule_rhs: Term, max_steps: int = _PHASE6_MAX_STEPS
) -> tuple[list[Term], RewriteStatus]:
    """Rewrite ``term`` repeatedly and return every distinct term reached, in order.

    The status says why rewriting stopped:

    - ``"normal_form"``: the rule matches nowhere in the last term.
    - ``"cycle"``: the next step would revisit a term already in the trail.
    - ``"budget"``: ``max_steps`` rewrites were made and the rule still matches.
    """
    trail = [term]
    while (next_term := _rewrite_once(trail[-1], rule_lhs, rule_rhs)) is not None:
        if next_term in trail:
            return trail, "cycle"
        if len(trail) > max_steps:
            return trail, "budget"
        trail.append(next_term)
    return trail, "normal_form"


def _rule_is_sound(rule_lhs: Term, rule_rhs: Term) -> bool:
    """A rewrite rule is sound iff every variable on the RHS appears on the LHS.

    Otherwise the rule would introduce fresh (unbound) variables — applying
    ``x → y*x`` to a concrete term would invent a ``y`` that isn't in the
    original universal quantification. We silently skip unsound orientations
    rather than signal an error, because many equations have at least one
    orientation that is sound.
    """
    return rule_rhs.variables() <= rule_lhs.variables()


def _phase6_rewrite(h: Equation, t: Equation) -> AnalysisResult | None:
    """Prove T by rewriting both of its sides with H until they meet.

    Tries each sound orientation of H. Every step replaces a term by one that H
    makes equal to it, so any term reached from both sides proves T; the sides
    need not stop at the same place. Returns None if neither orientation works.
    """
    for lhs, rhs, label in (
        (h.lhs, h.rhs, "LHS→RHS"),
        (h.rhs, h.lhs, "RHS→LHS"),
    ):
        if not _rule_is_sound(lhs, rhs):
            continue
        lhs_trail, status_lhs = _rewrite_trail(t.lhs, lhs, rhs)
        rhs_trail, status_rhs = _rewrite_trail(t.rhs, lhs, rhs)
        meeting = next((term for term in lhs_trail if term in rhs_trail), None)
        if meeting is not None:
            return AnalysisResult(
                ImplicationVerdict.TRUE,
                "Phase 6",
                f"T closes under H-rewrite ({label}): both sides reach {meeting}",
            )
        # Without two normal forms, a larger budget or another strategy might
        # still have closed T.
        if (status_lhs, status_rhs) != ("normal_form", "normal_form"):
            logger.debug(
                "Phase 6 inconclusive (%s, lhs=%s, rhs=%s) on H=%s, T=%s",
                label,
                status_lhs,
                status_rhs,
                h,
                t,
            )
    return None


_LEFT_PROJECTION, _RIGHT_PROJECTION, _CONSTANT = CANONICAL_MAGMAS[:3]


def _detect_determined_operation(eq: Equation) -> CounterexampleMagma | None:
    """Return the 2-element magma that decides every consequence of ``eq``.

    Some laws leave only one possible operation up to the carrier: a projection
    or a constant. A law then follows from ``eq`` exactly when it holds in the
    2-element copy. Returns None for every other law.

    The projection law here is ``x = x * y``. Lean's
    ``StdEqn.leftAbsorption`` is a different law, ``x * (x * y) = x * y``.
    """
    var_side, op_side = canonical_var_op_sides(eq.lhs, eq.rhs)
    if var_side is not None and op_side is not None:
        left, right = op_side._lr()
        if left.is_var and right.is_var and left != right:
            if left == var_side:
                return _LEFT_PROJECTION
            if right == var_side:
                return _RIGHT_PROJECTION
        return None

    # Constant law: with no shared variables, both sides equal one fixed value
    # c. If one side is a bare product x * y of distinct variables, every
    # product is c. Otherwise only some products are: x*(y*z) = (w*u)*v holds
    # in the 3-element magma where 2*2 = 1 and everything else is 0.
    if eq.lhs.is_var or eq.lhs.variables() & eq.rhs.variables():
        return None
    for side in (eq.lhs, eq.rhs):
        left, right = side._lr()
        if left.is_var and right.is_var and left != right:
            return _CONSTANT
    return None
