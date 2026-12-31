"""Property test: the analyzer's verdicts hold for generated equations (#59)."""

from hypothesis import given, settings
from hypothesis import strategies as st

from equation_analyzer import (
    ALL_SIZE_2_MAGMAS,
    CounterexampleMagma,
    Equation,
    ImplicationVerdict,
    analyze_implication,
)
from term import Term, op, var

VARIABLES = st.sampled_from("xyz").map(var)
TERMS = st.recursive(VARIABLES, lambda sub: st.builds(op, sub, sub), max_leaves=4)
EQUATIONS = st.builds(Equation, TERMS, TERMS)


@st.composite
def implications(draw) -> tuple[Equation, Equation]:
    """A pair (H, T). Half the targets are instances of H, so that TRUE is common."""
    h = draw(EQUATIONS)
    if draw(st.booleans()):
        return h, draw(EQUATIONS)
    values: dict[str, Term] = {name: draw(TERMS) for name in "xyz"}
    sides = [h.lhs.substitute(values), h.rhs.substitute(values)]
    return h, Equation(*(sides[::-1] if draw(st.booleans()) else sides))


@st.composite
def size_3_magmas(draw) -> CounterexampleMagma:
    row = st.tuples(*[st.integers(0, 2)] * 3)
    return CounterexampleMagma("generated", 3, draw(st.tuples(row, row, row)))


@settings(max_examples=300, deadline=None)
@given(pair=implications(), magma=size_3_magmas())
def test_verdicts_hold_in_explicit_magmas(pair, magma):
    h, t = pair
    result = analyze_implication(h, t)
    if result.verdict is ImplicationVerdict.TRUE:
        for m in (*ALL_SIZE_2_MAGMAS, magma):
            assert not m.satisfies(h) or m.satisfies(t), f"{h} => {t}: {result.phase}, {m}"
    elif result.verdict is ImplicationVerdict.FALSE and result.phase != "Phase 1e":
        witness = result.counterexample
        assert witness is not None
        assert witness.satisfies(h) and not witness.satisfies(t)


@settings(max_examples=100, deadline=None)
@given(pair=st.tuples(EQUATIONS, st.fixed_dictionaries({name: TERMS for name in "xyz"})))
def test_generated_instances_are_true(pair):
    h, values = pair
    t = Equation(h.lhs.substitute(values), h.rhs.substitute(values))
    assert analyze_implication(h, t).verdict is ImplicationVerdict.TRUE
