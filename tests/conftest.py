"""Fixtures shared by several test modules."""

from __future__ import annotations

from pathlib import Path

import pytest

from etp_equations import ETPDataset

DATA_DIR = Path(__file__).parent.parent / "research" / "data" / "etp"


@pytest.fixture
def equations_file(tmp_path: Path) -> Path:
    """Five equations, numbered by line.

    1: x = x         (tautology)
    2: x = y         (collapse: forces |M|=1)
    3: x ◇ y = y ◇ x (commutativity)
    4: x ◇ y = x     (left projection)
    5: x ◇ y = z     (collapse, with a third variable)
    """
    path = tmp_path / "equations.txt"
    path.write_text("x = x\nx = y\nx ◇ y = y ◇ x\nx ◇ y = x\nx ◇ y = z\n", encoding="utf-8")
    return path


@pytest.fixture
def oracle_csv(tmp_path: Path) -> Path:
    """An implication matrix for ``equations_file``.

    Row 5 is deliberately not the true row (E5 implies everything), so that
    only E2 counts as a collapse equation.
    """
    path = tmp_path / "implications.csv"
    path.write_text(
        "3,-3,-3,-3,-3\n"  # tautology: implies only itself
        "3,3,3,3,3\n"  # collapse: implies everything
        "3,-3,3,-3,-3\n"
        "3,-3,-3,3,-3\n"
        "3,3,-3,-3,3\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture(scope="session")
def etp_dataset() -> ETPDataset:
    """The real 4694-equation dataset. Parsing the matrix is slow, so load it once."""
    implications = DATA_DIR / "implications.csv"
    if not implications.exists():
        pytest.skip("implications.csv not available")
    return ETPDataset(DATA_DIR / "equations.txt", implications)
