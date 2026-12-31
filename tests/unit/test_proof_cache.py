"""The prover's result is stored on disk, and only reused when it is safe to."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pytest

import proof_cache
from equation_analyzer import parse_equation
from proof_cache import load_or_prove

pytestmark = pytest.mark.unit

LAWS = [(law.lhs, law.rhs) for law in map(parse_equation, ("x = x * y", "x = x * x", "x = y"))]
PROVEN = np.array([[1, 1, 0], [0, 1, 0], [1, 1, 1]], dtype=bool)


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record each run of the prover, which is replaced by a fast stand-in."""
    calls: list[int] = []

    def prove(laws):
        calls.append(len(laws))
        return PROVEN[: len(laws), : len(laws)].copy()

    monkeypatch.setattr(proof_cache, "provable_implications", prove)
    monkeypatch.setattr(proof_cache, "_CACHE_FROM", 2)
    return calls


def test_the_second_call_reads_the_stored_result(runs: list[int], tmp_path: Path):
    first, second = load_or_prove(LAWS, tmp_path), load_or_prove(LAWS, tmp_path)
    assert runs == [3]
    assert second.dtype == bool
    assert (first == PROVEN).all() and (second == PROVEN).all()


def test_other_laws_are_not_mixed_up(runs: list[int], tmp_path: Path):
    load_or_prove(LAWS, tmp_path)
    assert load_or_prove(LAWS[:2], tmp_path).shape == (2, 2)
    load_or_prove(LAWS[::-1], tmp_path)
    assert runs == [3, 2, 3]


def test_a_changed_prover_starts_over(
    runs: list[int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    source = tmp_path / "prover.py"
    monkeypatch.setattr(proof_cache, "_SOURCES", (source,))
    source.write_text("version 1", encoding="utf-8")
    load_or_prove(LAWS, tmp_path / "cache")
    source.write_text("version 2", encoding="utf-8")
    load_or_prove(LAWS, tmp_path / "cache")
    assert runs == [3, 3]


@pytest.mark.parametrize("damage", ["flipped", "truncated", "empty", "renamed"])
def test_a_damaged_file_is_replaced(
    runs: list[int], tmp_path: Path, damage: str, caplog: pytest.LogCaptureFixture
):
    load_or_prove(LAWS, tmp_path)
    (stored,) = tmp_path.iterdir()
    data = stored.read_bytes()
    if damage == "renamed":
        load_or_prove(LAWS[::-1], tmp_path)
        (other,) = set(tmp_path.iterdir()) - {stored}
        data = other.read_bytes()
        runs.pop()
    elif damage == "flipped":
        data = data[:-1] + bytes([data[-1] ^ 1])
    else:
        data = data[:40] if damage == "truncated" else b""
    stored.write_bytes(data)

    with caplog.at_level(logging.WARNING):
        assert (load_or_prove(LAWS, tmp_path) == PROVEN).all()
    assert "damaged" in caplog.text
    load_or_prove(LAWS, tmp_path)
    assert runs == [3, 3]


def test_an_unusable_directory_only_costs_time(
    runs: list[int], tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    blocked = tmp_path / "file"
    blocked.write_text("not a directory", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert (load_or_prove(LAWS, blocked) == PROVEN).all()
    assert str(blocked) in caplog.text


def test_short_lists_are_not_stored(
    runs: list[int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(proof_cache, "_CACHE_FROM", 4)
    load_or_prove(LAWS, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_the_default_directory_follows_xdg(
    runs: list[int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    load_or_prove(LAWS)
    assert len(list((tmp_path / "math-cheatsheet").iterdir())) == 1


def test_a_list_of_the_minimum_length_is_stored(runs: list[int], tmp_path: Path):
    """Given exactly as many laws as the limit, When proven twice, Then it runs once."""
    for _ in range(2):
        load_or_prove(LAWS[:2], tmp_path)
    assert runs == [2]


def test_missing_parent_directories_are_created(runs: list[int], tmp_path: Path):
    """Given a new user without ~/.cache, When laws are proven, Then the result is kept."""
    for _ in range(2):
        load_or_prove(LAWS, tmp_path / "home" / ".cache")
    assert runs == [3]
