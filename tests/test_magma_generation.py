"""Tests for magma generation, and searches over every small magma.

The searches live here because only tests need them. They check the generator,
the property checks and the equation evaluator together, against counts and
implications that are known independently.
"""

from __future__ import annotations

import pytest
import tla_bridge
from tla_bridge import MAX_EXHAUSTIVE_SIZE, generate_all_magmas

from data_models import Magma
from equation_analyzer import parse_equation
from etp_equations import ETPEquations

try:
    import magma_core
except ImportError:
    magma_core = None

PROPERTIES = {
    "associative": lambda m: m.is_associative(),
    "commutative": lambda m: m.is_commutative(),
    "has_identity": lambda m: m.has_identity() is not None,
    "idempotent": lambda m: m.is_idempotent(),
}


def is_group(magma) -> bool:
    """An associative magma with an identity, where every element has an inverse."""
    e = magma.has_identity()
    elements = range(magma.size)
    return (
        e is not None
        and magma.is_associative()
        and all(any(magma.op(a, b) == e == magma.op(b, a) for b in elements) for a in elements)
    )


def find_property_counterexamples(premise: str, conclusion: str, max_size: int) -> list:
    """Every magma of size 2 to ``max_size`` with the first property but not the second."""
    return [
        m
        for size in range(2, max_size + 1)
        for m in generate_all_magmas(size)
        if PROPERTIES[premise](m) and not PROPERTIES[conclusion](m)
    ]


def search_counterexample(
    premises: list[str], conclusion: str, max_size: int = MAX_EXHAUSTIVE_SIZE
) -> list[list[int]] | None:
    """The first table where every premise holds and the conclusion fails.

    None means that no magma of size 2 to ``max_size`` separates the laws.
    """
    laws = [parse_equation(text) for text in premises]
    target = parse_equation(conclusion)
    for size in range(2, max_size + 1):
        for m in generate_all_magmas(size):
            table = [list(row) for row in m.operation]
            if all(law.holds_in(table, size) for law in laws) and not target.holds_in(table, size):
                return table
    return None


@pytest.fixture(
    params=[
        "python",
        pytest.param(
            "rust",
            marks=[
                pytest.mark.cross_language,
                pytest.mark.skipif(magma_core is None, reason="magma_core not built"),
            ],
        ),
    ]
)
def backend(request, monkeypatch):
    """Generate magmas in pure Python, then with the Rust extension."""
    generate = magma_core.generate_all_magmas if request.param == "rust" else None
    monkeypatch.setattr(tla_bridge, "_rust_generate", generate)
    generate_all_magmas.cache_clear()
    yield request.param
    generate_all_magmas.cache_clear()


class TestGenerateAllMagmas:
    def test_size_2(self):
        magmas = generate_all_magmas(2)
        assert len(magmas) == 16  # 2^(2^2) = 16

    def test_size_3(self):
        magmas = generate_all_magmas(3)
        assert len(magmas) == 19683  # 3^(3^2) = 3^9

    def test_too_large_raises(self):
        with pytest.raises(ValueError, match="too large"):
            generate_all_magmas(5)

    def test_caching(self):
        """Second call should return same object (cached)."""
        result1 = generate_all_magmas(2)
        result2 = generate_all_magmas(2)
        assert result1 is result2


@pytest.mark.parametrize(
    ("size", "associative", "commutative", "has_identity", "idempotent", "monoids", "groups"),
    [(2, 8, 8, 4, 4, 4, 2), (3, 113, 729, 243, 729, 33, 3)],
)
def test_property_census(
    backend, size, associative, commutative, has_identity, idempotent, monoids, groups
):
    """The number of labelled magmas with each property, over all of one size."""
    magmas = generate_all_magmas(size)
    counts = {name: sum(map(holds, magmas)) for name, holds in PROPERTIES.items()}
    assert counts == {
        "associative": associative,
        "commutative": commutative,
        "has_identity": has_identity,
        "idempotent": idempotent,
    }
    assert sum(m.is_associative() and m.has_identity() is not None for m in magmas) == monoids
    assert sum(map(is_group, magmas)) == groups


@pytest.mark.cross_language
@pytest.mark.skipif(magma_core is None, reason="magma_core not built")
@pytest.mark.parametrize("size", [2, 3])
def test_rust_counts_monoids_and_groups_like_python(size):
    magmas = [Magma(size, m.operation) for m in magma_core.generate_all_magmas(size)]
    counts = magma_core.count_properties(size)
    monoids = sum(m.is_associative() and m.has_identity() is not None for m in magmas)
    assert (counts.monoid, counts.group) == (monoids, sum(map(is_group, magmas)))


@pytest.mark.parametrize(
    ("premise", "conclusion", "count"),
    [("commutative", "associative", 668), ("has_identity", "commutative", 162)],
)
def test_property_counterexample_count(backend, premise, conclusion, count):
    found = find_property_counterexamples(premise, conclusion, 3)
    assert len(found) == count
    if backend == "rust":
        limit = 20_000  # More than all 19,699 magmas of size 2 and 3.
        assert len(magma_core.find_counterexamples(premise, conclusion, 3, limit)) == count


class TestSearchCounterexample:
    """Feature: a search over every small magma separates two ETP laws, or finds none."""

    @pytest.fixture(scope="class")
    @classmethod
    def laws(cls) -> ETPEquations:
        return ETPEquations("research/data/etp/equations.txt")

    def test_commutativity_does_not_imply_associativity(self, backend, laws):
        table = search_counterexample([laws[43].text], laws[4512].text, max_size=2)
        assert table is not None
        witness = Magma(2, table)
        assert witness.is_commutative() and not witness.is_associative()

    def test_every_premise_must_hold(self, backend, laws):
        """Commutative and associative together still do not give x = x * x."""
        table = search_counterexample([laws[43].text, laws[4512].text], laws[3].text)
        assert table is not None
        witness = Magma(len(table), table)
        assert witness.is_commutative() and witness.is_associative()
        assert not witness.is_idempotent()

    def test_no_counterexample_to_a_true_implication(self, backend, laws):
        assert search_counterexample([laws[4].text], laws[3].text) is None


@pytest.mark.parametrize(
    ("table", "x", "y", "holds"),
    [
        ([[0, 0], [0, 1]], 0, 1, True),
        ([[0, 1], [0, 1]], 0, 1, False),
        ([[0, 1], [0, 1]], 1, 1, True),
    ],
)
def test_evaluate_both_sides_under_one_assignment(table, x, y, holds):
    law = parse_equation("x * y = y * x")
    left, right = (side.evaluate(table, {"x": x, "y": y}) for side in (law.lhs, law.rhs))
    assert (left == right) is holds
