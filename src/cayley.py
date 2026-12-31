"""Validation shared by every type that stores a Cayley table."""

from __future__ import annotations

from collections.abc import Sequence


def freeze_table(size: int, table: Sequence[Sequence[int]]) -> tuple[tuple[int, ...], ...]:
    """Return ``table`` as nested tuples, or raise ``ValueError`` if it is not a magma.

    A table with the wrong shape or an entry outside ``range(size)`` can appear
    to satisfy or refute laws it says nothing about: a negative entry, for
    example, silently indexes from the end of a row.
    """
    if size < 1:
        raise ValueError(f"Magma size must be at least 1, got {size}")
    if len(table) != size:
        raise ValueError(f"Operation table must have {size} rows, got {len(table)}")
    for i, row in enumerate(table):
        if len(row) != size:
            raise ValueError(f"Row {i} must have {size} columns, got {len(row)}")
        for j, cell in enumerate(row):
            if type(cell) is not int:
                raise ValueError(f"Entry [{i}][{j}]={cell!r} must be an int")
            if not 0 <= cell < size:
                raise ValueError(f"Entry [{i}][{j}]={cell} out of range [0, {size})")
    return tuple(tuple(row) for row in table)
