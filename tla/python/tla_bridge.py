#!/usr/bin/env python3
"""
Enumerate every small magma from Python.

When the compiled Rust extension `magma_core` is available, generation
and property checks run 20-60x faster. Falls back to pure Python otherwise.
"""

from __future__ import annotations

import functools
import logging

# Requires PYTHONPATH=src:tla/python (set by Makefile)
from data_models import Magma

_logger = logging.getLogger(__name__)

try:
    from magma_core import generate_all_magmas as _rust_generate  # type: ignore[import-not-found]
except ImportError:
    _rust_generate = None
    _logger.warning(
        "magma_core Rust extension not available; falling back to pure Python "
        "(20-60x slower). Build with: cd rust && maturin develop --release"
    )

# Largest carrier generate_all_magmas can enumerate: size 4 has 4^16 (about 4.3
# billion) operations, too many to hold as objects in either backend.
MAX_EXHAUSTIVE_SIZE = 3


@functools.lru_cache(maxsize=8)
def generate_all_magmas(size: int) -> tuple:
    """
    Generate all magmas of a given size.

    Warning: This grows as n^(n^2), so sizes above ``MAX_EXHAUSTIVE_SIZE``
    raise ValueError, with or without the Rust extension.
    Returns a tuple (hashable for caching).

    When the Rust extension is available, returns ``magma_core.Magma``
    objects (~20x faster generation, ~20x faster property checks).
    Falls back to ``data_models.Magma`` otherwise.
    Both expose the same API: op(), is_associative(), is_commutative(),
    has_identity(), is_idempotent(), cayley_table_str(), to_tla().
    """
    if size > MAX_EXHAUSTIVE_SIZE:
        raise ValueError(
            f"Size {size} too large for exhaustive generation (max {MAX_EXHAUSTIVE_SIZE})"
        )

    if _rust_generate is not None:
        return tuple(_rust_generate(size))

    magmas = []
    n = size
    total = n ** (n * n)

    for i in range(total):
        table = [[0] * n for _ in range(n)]
        temp = i
        for row in range(n):
            for col in range(n):
                table[row][col] = temp % n
                temp //= n

        magmas.append(Magma(size=size, operation=table))

    return tuple(magmas)


if __name__ == "__main__":
    print("Generating magmas of size 2...")
    magmas = generate_all_magmas(2)
    print(f"Found {len(magmas)} magmas")

    associative_count = sum(1 for m in magmas if m.is_associative())
    commutative_count = sum(1 for m in magmas if m.is_commutative())

    print(f"Associative: {associative_count}/{len(magmas)}")
    print(f"Commutative: {commutative_count}/{len(magmas)}")

    m = magmas[0]
    print("\nExample magma:")
    print(m.cayley_table_str())
