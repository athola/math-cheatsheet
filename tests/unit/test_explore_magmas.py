"""Tests for tla/python/explore_magmas.py, in pure Python and with the Rust extension."""

from __future__ import annotations

import json

import explore_magmas
import pytest
import tla_bridge

try:
    import magma_core
except ImportError:
    magma_core = None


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
    rust = magma_core if request.param == "rust" else None
    monkeypatch.setattr(explore_magmas, "_rust", rust)
    monkeypatch.setattr(tla_bridge, "_rust_generate", rust and rust.generate_all_magmas)
    tla_bridge.generate_all_magmas.cache_clear()
    yield request.param
    tla_bridge.generate_all_magmas.cache_clear()


class _LimitedRust:
    """Stands in for the extension, which stops searching at ``limit`` results."""

    def __init__(self, matches: int):
        self.matches = matches

    def find_counterexamples(self, premise, conclusion, max_size, limit):
        magma = tla_bridge.Magma(size=2, operation=[[1, 1], [1, 0]])
        return [magma] * min(self.matches, limit)


def test_rust_search_limit_does_not_truncate_the_count(monkeypatch):
    monkeypatch.setattr(explore_magmas, "_rust", _LimitedRust(668))
    found = explore_magmas.find_implication_counterexamples("commutative", "associative", 3)
    assert len(found) == 668


@pytest.mark.parametrize(
    ("premise", "conclusion", "count"),
    [("commutative", "associative", 668), ("has_identity", "commutative", 162)],
)
def test_counterexample_count_is_exact(backend, premise, conclusion, count):
    found = explore_magmas.find_implication_counterexamples(premise, conclusion, 3)
    assert len(found) == count
    witness = found[-1].magma
    if premise == "commutative":
        assert witness.is_commutative() and not witness.is_associative()
    else:
        assert witness.has_identity() is not None and not witness.is_commutative()


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (2, {"associative": 8, "commutative": 8, "has_identity": 4, "monoids": 4, "groups": 2}),
        (
            3,
            {
                "associative": 113,
                "commutative": 729,
                "has_identity": 243,
                "monoids": 33,
                "groups": 3,
            },
        ),
    ],
)
def test_property_census(backend, size, expected):
    total = size ** (size * size)
    assert explore_magmas.analyze_magmas(size) == {"size": size, "total": total, **expected}


def test_unknown_property_raises(backend):
    with pytest.raises(ValueError, match="Unknown property"):
        explore_magmas.find_implication_counterexamples("flexible", "associative", 2)


def test_unsearchable_size_raises(backend):
    with pytest.raises(ValueError, match="too large"):
        explore_magmas.find_implication_counterexamples("commutative", "associative", 4)


def test_main_writes_the_counts(backend, monkeypatch, tmp_path, capsys):
    (tmp_path / "MagmaSpecifications").mkdir()
    monkeypatch.setattr(explore_magmas, "__file__", str(tmp_path / "python" / "explore_magmas.py"))
    explore_magmas.main()

    saved = json.loads((tmp_path / "MagmaSpecifications" / "exploration_results.json").read_text())
    assert saved["implication_tests"] == {
        "commutative_implies_associative": 668,
        "identity_implies_commutative": 162,
    }
    assert saved["analysis"]["3"]["groups"] == 3
    assert "Counterexamples found: 668" in capsys.readouterr().out
