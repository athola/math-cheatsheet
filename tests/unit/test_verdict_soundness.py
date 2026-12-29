"""Soundness of the structural analyzer, checked against explicit magmas.

These run in the default CI selection. A TRUE verdict must survive every
magma we can enumerate, and a FALSE verdict must come with a magma that
satisfies the hypothesis and breaks the target.
"""

import pytest

from equation_analyzer import (
    ALL_SIZE_2_MAGMAS,
    AnalysisResult,
    CounterexampleMagma,
    ImplicationVerdict,
    _detect_determined_operation,
    analyze_implication,
    parse_equation,
)
from term import is_instance, parse_equation_terms

TRUE, FALSE, UNKNOWN = (
    ImplicationVerdict.TRUE,
    ImplicationVerdict.FALSE,
    ImplicationVerdict.UNKNOWN,
)

# Chosen to reach every phase: tautology, collapse, projections, constant
# laws (sound and unsound shapes), idempotence, commutativity, associativity.
LAWS = [
    "x = x",
    "x = y",
    "x = y * z",
    "x * y = x",
    "x * y = y",
    "x * y = z * w",
    "x * x = y * z",
    "x * x = x",
    "x = x * x",
    "x = x * (y * y)",
    "x * y = y * x",
    "a * b = b * a",
    "x * y = x * z",
    "x * x = y * y",
    "x * (y * z) = (x * y) * z",
    "(x * y) * z = x * (y * z)",
    "(x * y) * z = (x * z) * y",
    "x * (y * z) = (w * u) * v",
    "(x * y) * x = z * (w * z)",
    "x * (x * y) = y",
    "(x * y) * x = x * (y * x)",
    "x = (((x * x) * x) * x) * x",
]

# 2*2 = 1 and every other product is 0: products of products are always 0,
# so ``x*(y*z) = (w*u)*v`` holds although the operation is not constant.
NOT_CONSTANT = CounterexampleMagma("not constant", 3, ((0, 0, 0), (0, 0, 0), (0, 0, 1)))


def _analyze(h: str, t: str) -> AnalysisResult:
    return analyze_implication(parse_equation(h), parse_equation(t))


@pytest.mark.parametrize("h_text", LAWS)
def test_verdicts_are_backed_by_magmas(h_text: str):
    h = parse_equation(h_text)
    models = [m for m in (*ALL_SIZE_2_MAGMAS, NOT_CONSTANT) if m.satisfies(h)]
    for t_text in LAWS:
        t = parse_equation(t_text)
        result = analyze_implication(h, t)
        if result.verdict is TRUE:
            broken = [m for m in models if not m.satisfies(t)]
            assert not broken, f"{h} => {t} claimed by {result.phase}, refuted by {broken[0]}"
        elif result.verdict is FALSE and result.phase != "Phase 1e":
            witness = result.counterexample
            assert witness is not None, f"{h} => {t}: {result.phase} gave FALSE without a witness"
            assert witness.satisfies(h) and not witness.satisfies(t)


class TestConstantLaw:
    @pytest.mark.parametrize(
        "h_text",
        # ETP equations 4379, 4582 and 4694.
        ["x * (y * z) = w * (u * v)", "x * (y * z) = (w * u) * v", "(x * y) * z = (w * u) * v"],
    )
    def test_products_of_products_do_not_force_a_constant(self, h_text: str):
        assert NOT_CONSTANT.satisfies(parse_equation(h_text))
        assert not NOT_CONSTANT.satisfies(parse_equation("x * y = z * w"))
        assert _detect_determined_operation(parse_equation(h_text)) is None
        assert _analyze(h_text, "x * y = z * w").verdict is not TRUE

    @pytest.mark.parametrize("h_text", ["x * y = z * w", "x * y = z * z", "(z * w) * z = x * y"])
    def test_bare_product_of_distinct_variables_forces_a_constant(self, h_text: str):
        assert _analyze(h_text, "(x * y) * z = w * (u * v)").verdict is TRUE


class TestInstances:
    @pytest.mark.parametrize(
        ("h_text", "t_text"),
        [
            ("x * y = y * x", "a * b = b * a"),
            ("x * y = y * x", "(x * y) * z = z * (x * y)"),
            ("x = x * x", "x * y = (x * y) * (x * y)"),
            ("x * (y * z) = (x * y) * z", "x * (x * x) = (x * x) * x"),
        ],
    )
    def test_substitution_instances_are_true(self, h_text: str, t_text: str):
        assert _analyze(h_text, t_text).verdict is TRUE

    def test_one_binding_is_shared_across_both_sides(self):
        # Each side matches on its own, but x would need two values.
        assert _analyze("x * y = y * x", "x * y = z * x").verdict is not TRUE

    def test_swapped_sides_match_up_to_renaming(self):
        h, t = "x * (y * z) = (x * y) * z", "(a * b) * c = a * (b * c)"
        assert _analyze(h, t).verdict is TRUE
        # Rewriting proves this pair too, so check the matcher on its own.
        assert is_instance(parse_equation_terms(h), parse_equation_terms(t))


class TestNoGuessing:
    @pytest.mark.parametrize(
        ("h_text", "t_text"),
        [
            # Commutativity proves this through a congruence step under z.
            ("x * y = y * x", "z * (x * y) = z * (y * x)"),
            # New variable in the target, still a consequence.
            ("x * y = y * x", "(x * y) * z = (y * x) * z"),
            # Needs a rewrite below the root after one at the root.
            ("x * y = y * x", "(x * y) * x = x * (y * x)"),
        ],
    )
    def test_consequences_of_commutativity(self, h_text: str, t_text: str):
        assert _analyze(h_text, t_text).verdict is not FALSE

    def test_meeting_cycles_prove_the_target(self):
        # Rotating four factors is a cycle of length 4. The two sides sit
        # halfway round from each other and stop at different terms.
        h, t = "x * (y * (z * w)) = y * (z * (w * x))", "x * (y * (z * w)) = z * (w * (x * y))"
        assert not is_instance(parse_equation_terms(h), parse_equation_terms(t))
        result = _analyze(h, t)
        assert (result.verdict, result.phase) == (TRUE, "Phase 6")

    def test_undecided_pair_is_unknown(self):
        # True, but every step is below the root and rewriting at the root
        # never gets there.
        result = _analyze("x * y = y * x", "z * (x * y) = z * (y * x)")
        assert (result.verdict, result.phase) == (UNKNOWN, "Phase 8")


@pytest.mark.parametrize(
    ("size", "table"),
    [
        (1, ((0, 0), (1, 1))),
        (0, ()),
        (2, ((0, -1), (-1, 0))),
        (2, ((5, 5), (5, 5))),
        (2, ((0, 1), (0,))),
        (2, ((0, 1.0), (0, 1))),
    ],
)
def test_counterexample_magma_rejects_malformed_tables(size, table):
    with pytest.raises(ValueError):
        CounterexampleMagma("bad", size, table)


def test_size_3_not_constant_is_the_smallest_witness():
    """No size-2 magma separates E4582 from the constant law."""
    h, t = parse_equation("x * (y * z) = (w * u) * v"), parse_equation("x * y = z * w")
    assert all(m.satisfies(t) for m in ALL_SIZE_2_MAGMAS if m.satisfies(h))
