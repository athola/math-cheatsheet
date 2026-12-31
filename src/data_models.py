"""Finite magmas and the counterexamples built from them.

Used by the TLA+ bridge, the magma searches and the counterexample database.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from cayley import freeze_table


@dataclass(frozen=True)
class Magma:
    """A finite magma with carrier set and binary operation.

    Stores the Cayley table as nested tuples (``operation[i][j] = i * j``), so
    a constructed ``Magma`` is hashable and cannot be edited into an invalid
    one (#55). Lists are accepted and converted.

    The carrier set is always ``range(size)``, exposed via the computed
    ``elements`` property so it cannot drift from ``size`` (regression #39).
    """

    size: int
    operation: tuple[tuple[int, ...], ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "operation", freeze_table(self.size, self.operation))

    @property
    def elements(self) -> tuple[int, ...]:
        """Carrier set, always ``(0, 1, ..., size-1)``.

        Computed, so it cannot drift from ``size``.
        """
        return tuple(range(self.size))

    def op(self, a: int, b: int) -> int:
        return self.operation[a][b]

    def is_associative(self) -> bool:
        for a in range(self.size):
            for b in range(self.size):
                for c in range(self.size):
                    if self.op(self.op(a, b), c) != self.op(a, self.op(b, c)):
                        return False
        return True

    def is_commutative(self) -> bool:
        for a in range(self.size):
            for b in range(self.size):
                if self.op(a, b) != self.op(b, a):
                    return False
        return True

    def has_identity(self) -> int | None:
        for e in range(self.size):
            if all(self.op(e, a) == a and self.op(a, e) == a for a in range(self.size)):
                return e
        return None

    def is_idempotent(self) -> bool:
        return all(self.op(a, a) == a for a in range(self.size))

    def cayley_table_str(self) -> str:
        result = "   " + " ".join(f"{i}" for i in range(self.size)) + "\n"
        result += "  " + "-" * (2 * self.size + 1) + "\n"
        for i in range(self.size):
            result += f"{i}| " + " ".join(f"{self.op(i, j)}" for j in range(self.size)) + "\n"
        return result

    def to_dict_operation(self) -> dict[str, int]:
        """Convert Cayley table to dict representation for JSON serialization."""
        return {
            f"{a},{b}": self.operation[a][b] for a in range(self.size) for b in range(self.size)
        }

    @classmethod
    def from_dict_operation(
        cls,
        carrier: Sequence[int] | None,
        op_dict: dict[tuple[int, int], int],
    ) -> "Magma":
        """Create from dict-based operation (counterexample_db format).

        :class:`Magma` requires a 0-indexed contiguous carrier. When
        ``carrier`` is supplied, it must equal ``range(size)`` or
        ``ValueError`` is raised. ``carrier=None`` infers the size from
        ``op_dict``'s keys; new callers should prefer that form (#55).
        """
        if carrier is not None:
            size = len(carrier)
        else:
            # Infer size from the largest key. The keys must already form
            # a contiguous square for the validation below to succeed.
            keys = list(op_dict.keys())
            if not keys:
                raise ValueError("from_dict_operation: op_dict is empty")
            size = max(max(a, b) for a, b in keys) + 1
        expected_keys = {(a, b) for a in range(size) for b in range(size)}
        missing = expected_keys - set(op_dict.keys())
        if missing:
            raise ValueError(f"Missing operation entries for pairs: {sorted(missing)}")
        # Reject keys outside the inferred carrier square BEFORE the write
        # loop — otherwise table_rows[5][5] = ... raises IndexError, which
        # contradicts the documented ValueError-only contract.
        extra = set(op_dict.keys()) - expected_keys
        if extra:
            raise ValueError(f"Unexpected operation entries outside carrier range: {sorted(extra)}")
        table_rows = [[0] * size for _ in range(size)]
        for (a, b), result in op_dict.items():
            table_rows[a][b] = result
        if carrier is not None and list(carrier) != list(range(size)):
            raise ValueError(
                f"Magma carrier must be range(size); got {list(carrier)}."
                " Re-index your operation table so keys are 0..size-1, or"
                " pass carrier=None to infer size from op_dict."
            )
        return cls(size=size, operation=tuple(map(tuple, table_rows)))

    def to_tla(self) -> str:
        """Render the operation as a TLA+ function on pairs.

        Record syntax (``|->``) only takes field names, so each entry is a
        one-point function and ``@@`` merges them. Both operators come from
        the standard ``TLC`` module.
        """
        entries = " @@ ".join(
            f"<<{a}, {b}>> :> {self.operation[a][b]}" for a in self.elements for b in self.elements
        )
        return f"({entries})"


@dataclass
class Counterexample:
    """A counterexample to an implication E1 => E2."""

    premise_id: int
    conclusion_id: int
    magma: Magma
    red_flags: set[str] = field(default_factory=set)
    assignment: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "premise_id": self.premise_id,
            "conclusion_id": self.conclusion_id,
            "magma": {
                "carrier": self.magma.elements,
                "operation": [
                    {"a": a, "b": b, "result": self.magma.operation[a][b]}
                    for a in range(self.magma.size)
                    for b in range(self.magma.size)
                ],
            },
            "red_flags": list(self.red_flags),
            "assignment": self.assignment,
        }
