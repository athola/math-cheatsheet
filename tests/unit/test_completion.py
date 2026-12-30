"""Tests for the completion prover behind phase P5d."""

import random
from pathlib import Path

import numpy as np
import pytest

from completion import _Rewriter, provable_implications
from decision_procedure import DecisionProcedure
from equation_analyzer import ALL_SIZE_2_MAGMAS, CounterexampleMagma, parse_equation
from etp_equations import ETPEquations

CATALOG = Path(__file__).parents[2] / "research" / "data" / "etp" / "equations.txt"


def prove(*texts: str) -> np.ndarray:
    laws = [parse_equation(text) for text in texts]
    return provable_implications([(law.lhs, law.rhs) for law in laws])


@pytest.mark.unit
@pytest.mark.parametrize(
    ("h", "t"),
    [
        # The law overlapped with itself.
        ("x = x * (x * y)", "x = x * x"),
        # An instance of the hypothesis, up to renaming and swapped sides.
        ("x * y = y * x", "(a * a) * b = b * (a * a)"),
        # An instance of a lemma that is not in the list.
        ("x = x * (y * x)", "x * x = (x * x) * x"),
        # Both sides of the target simplify to the same term.
        ("x = x * y", "x * y = (x * x) * x"),
        # Commutativity used below the root.
        ("x * y = y * x", "(x * y) * x = x * (y * x)"),
        # A constant operation: z on the right is not bound by the left side.
        ("x * x = y * z", "(x * y) * x = x * (y * y)"),
        # Both constant on every pair of arguments.
        ("x * y = z * w", "x * (y * z) = (w * u) * v"),
    ],
)
def test_proves_and_does_not_prove_the_converse(h: str, t: str):
    assert prove(h, t).tolist() == [[True, True], [False, True]]


@pytest.mark.unit
def test_equivalent_laws_prove_each_other():
    """The two forms of the semisymmetric law."""
    assert prove("x = y * (x * y)", "x = (y * x) * y").all()


@pytest.mark.unit
def test_collapse_law_implies_everything():
    """x = (y*x)*(z*w) forces one element, which no single rewrite shows."""
    assert prove("x = (y * x) * (z * w)", "x = y", "x * y = y * x")[0].all()


@pytest.mark.unit
def test_collapse_law_implies_targets_of_any_size():
    assert prove("x = (y * x) * (z * w)", "((((x * x) * x) * x) * x) * x = x")[0].all()


@pytest.mark.unit
@pytest.mark.parametrize(
    "law",
    [
        "x = y * ((x * y) * (z * y))",
        "x = y * ((z * y) * (x * y))",
        "x = (y * x) * ((z * x) * y)",
        "x = (y * (x * z)) * (x * y)",
        "x = ((y * x) * (y * z)) * y",
        "x = ((y * z) * (y * x)) * y",
    ],
)
def test_a_hidden_collapse_is_found(law: str):
    """These need lemmas larger than the law; each forces a single element."""
    assert prove(law, "x = y")[0].all()


@pytest.mark.unit
@pytest.mark.parametrize(
    ("hypothesis", "target"),
    [
        # A consequence is in the list as found, though it does not simplify away.
        ("x * (y * z) = (w * z) * x", "x * (y * z) = (w * u) * x"),
        # Earlier results are simplified again once there are more rules.
        ("x = y * ((z * z) * (x * y))", "x = y * ((x * (x * y)) * x)"),
        # A rule with a variable factor also applies to a product there.
        ("x = x * (x * y)", "x = x * ((x * x) * y)"),
        # A collapse law implies everything, even when x = y is not in the list.
        ("x = y * ((x * y) * (z * y))", "x * y = (z * w) * u"),
    ],
)
def test_each_part_of_the_search_is_needed(hypothesis: str, target: str):
    assert prove(hypothesis, target)[0, 1]


@pytest.mark.unit
def test_proofs_are_chained_through_other_laws():
    first, last = "x = y * (z * (x * (y * z)))", "(x * x) * x = (y * x) * y"
    middle = "(x * x) * y = (z * y) * z"
    assert not prove(first, last)[0, 1]
    assert prove(first, middle, last)[0, 2]


@pytest.mark.unit
def test_mirrored_laws_imply_mirrored_targets():
    """A projection implies the target on its own side, not the mirrored one."""
    left, right = ("x * y = x", "x = x * (x * y)"), ("x * y = y", "x = (y * x) * x")
    expected = np.eye(4, dtype=bool)
    expected[0, 1] = expected[2, 3] = True
    assert (prove(*left, *right) == expected).all()


@pytest.mark.unit
def test_implications_are_transitive():
    laws = [parse_equation(line) for line in CATALOG.read_text(encoding="utf-8").splitlines()[:60]]
    proven = provable_implications([(law.lhs, law.rhs) for law in laws]).astype(int)
    assert ((proven @ proven > 0) == (proven > 0)).all()


@pytest.mark.unit
def test_false_implications_stay_unproven():
    proven = prove("x * y = y * x", "(x * y) * z = x * (y * z)", "x * x = x", "x = x")
    expected = np.eye(4, dtype=bool)
    expected[:, 3] = True
    assert (proven == expected).all()


@pytest.mark.unit
def test_targets_beyond_the_enumerated_size_are_simplified():
    """Lemmas and instances are only looked up to four operations; this has five."""
    big = "((((x * x) * x) * x) * x) * x = x"
    assert prove("x * x = x", big).tolist() == [[True, True], [False, True]]


@pytest.mark.unit
def test_rewriting_that_does_not_terminate_is_an_error():
    """A wrong orientation must fail, not hang."""
    rewriter = _Rewriter()
    rewriter.extend([((0, 1), (1, 0), True)])
    with pytest.raises(RuntimeError, match="does not terminate"):
        rewriter.normalize((0, 1))


@pytest.mark.unit
def test_order_of_the_laws_does_not_matter():
    texts = ["x = x * (x * y)", "x = x * x", "x = y", "x * y = y * x"]
    forward, backward = prove(*texts), prove(*reversed(texts))
    assert (forward == backward[::-1, ::-1]).all()


@pytest.mark.unit
def test_every_proof_holds_in_explicit_magmas():
    """Check verdicts on a slice of the catalog without using the answer matrix."""
    rng = random.Random(0)
    size_3 = [
        CounterexampleMagma("random", 3, [[rng.randrange(3) for _ in "abc"] for _ in "abc"])
        for _ in range(40)
    ]
    laws = [parse_equation(line) for line in CATALOG.read_text(encoding="utf-8").splitlines()[:400]]
    proven = provable_implications([(law.lhs, law.rhs) for law in laws])
    assert proven.sum() > 10_000
    for magma in (*ALL_SIZE_2_MAGMAS, *size_3):
        holds = np.array([magma.satisfies(law) for law in laws])
        assert not (proven & holds[:, None] & ~holds[None, :]).any(), magma


@pytest.mark.unit
def test_decision_procedure_reports_the_phase(tmp_path: Path):
    path = tmp_path / "equations.txt"
    path.write_text("x = x * (x * y)\n\nx = x * x\n", encoding="utf-8")
    procedure = DecisionProcedure(ETPEquations(path))
    result = procedure.predict(1, 3)  # line 2 is blank, so ids have a gap
    assert (result.prediction, result.phase) == (True, "P5d-completion")
    assert procedure.predict(3, 1).prediction is False
