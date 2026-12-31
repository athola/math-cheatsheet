"""Shared metric utilities for confusion-matrix tracking."""

from __future__ import annotations


def update_confusion(counts: dict[str, int], predicted: bool, actual: bool) -> None:
    """Increment the correct tp/fp/tn/fn cell in *counts*.

    All evaluation code shares this function so classification logic stays
    consistent if the cell names or branching ever change.
    """
    if predicted and actual:
        counts["tp"] += 1
    elif predicted and not actual:
        counts["fp"] += 1
    elif not predicted and actual:
        counts["fn"] += 1
    else:
        counts["tn"] += 1
