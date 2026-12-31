"""Shared Hypothesis strategies and fixtures for property-based testing.

Provides finite magmas whose tables are always closed.
"""

from hypothesis import strategies as st

from data_models import Magma

# ── Magma strategies ────────────────────────────────────────────


@st.composite
def magma_tables(draw, size: int = 2):
    """Generate a valid Cayley table for a magma of given size.

    Every entry is in [0, size), guaranteeing closure.
    """
    table = draw(
        st.lists(
            st.lists(
                st.integers(min_value=0, max_value=size - 1),
                min_size=size,
                max_size=size,
            ),
            min_size=size,
            max_size=size,
        )
    )
    return table


@st.composite
def magmas(draw, min_size: int = 1, max_size: int = 4):
    """Generate an arbitrary finite magma with size in [min_size, max_size]."""
    size = draw(st.integers(min_value=min_size, max_value=max_size))
    table = draw(magma_tables(size=size))
    return Magma(size=size, operation=table)


@st.composite
def small_magmas(draw):
    """Generate magmas of size 1-3 (fast for exhaustive property checks)."""
    return draw(magmas(min_size=1, max_size=3))


@st.composite
def size_two_magmas(draw):
    """Generate all possible size-2 magmas (16 total)."""
    return draw(magmas(min_size=2, max_size=2))
