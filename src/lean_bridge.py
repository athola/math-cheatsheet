"""Python → Lean 4 bridge for formal verification (issues #32, #64).

:func:`counterexample_to_lean_theorem` turns a finite counterexample into a
self-contained Lean 4 theorem, ``¬ (H → T)`` over ``Fin n``, proved by
``decide``. The output needs no imports.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from cayley import freeze_table
from term import Term, parse_equation_terms, var

_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_INVALID_IDENTIFIER_CHARS_RE = re.compile(r"[^A-Za-z0-9_]+")


def _operation_name(magma_name: str) -> str:
    """Turn a magma label such as ``"Z3 (Z/3Z addition)"`` into ``op_Z3_Z_3Z_addition``."""
    if not magma_name.isprintable():
        # A line break could end the header comment and start Lean code.
        raise ValueError(f"magma_name {magma_name!r} contains unprintable characters")
    body = _INVALID_IDENTIFIER_CHARS_RE.sub("_", magma_name).strip("_")
    if not body:
        raise ValueError(f"magma_name {magma_name!r} reduces to an empty Lean identifier")
    return f"op_{body}"


def counterexample_to_lean_theorem(
    *,
    h_text: str,
    t_text: str,
    magma_name: str,
    magma_size: int,
    magma_table: Sequence[Sequence[int]],
    theorem_name: str = "h_not_implies_t",
) -> str:
    """Emit a Lean 4 theorem proving that H does not imply T (#64).

    ``decide`` can evaluate the statement because every quantifier ranges over
    ``Fin magma_size``. Lean rejects the theorem if the magma is not actually a
    counterexample; this function does not check that itself.

    Variables are renamed ``v0, v1, ...`` in alphabetical order, separately in
    each equation, so a name that is a Lean keyword is harmless. The header is
    built from the parsed equations and so always describes the theorem.

    Args:
        h_text: Hypothesis equation, e.g. ``"x * y = y * x"``.
        t_text: Target equation, same syntax.
        magma_name: Short label (e.g. ``"N1"``) used to name the operation.
        magma_size: Number of elements in the carrier.
        magma_table: ``magma_table[i][j]`` is ``i * j``.
        theorem_name: Lean identifier. Use distinct names when putting several
            theorems in one file.

    Raises:
        ValueError: if an equation cannot be parsed, the table is not a magma
            of ``magma_size`` elements, ``magma_name`` has no usable
            characters or contains a line break, or ``theorem_name`` is not a
            plain identifier.
    """
    if not _IDENTIFIER_RE.fullmatch(theorem_name):
        raise ValueError(f"theorem_name {theorem_name!r} is not a plain Lean identifier")
    op_name = _operation_name(magma_name)
    table = freeze_table(magma_size, magma_table)
    h_lhs, h_rhs, h_vars = _parse_renamed(h_text)
    t_lhs, t_rhs, t_vars = _parse_renamed(t_text)
    carrier = f"Fin {magma_size}"

    def prop(lhs: Term, rhs: Term, variables: list[str]) -> str:
        body = f"{_term_to_lean(lhs, op_name)} = {_term_to_lean(rhs, op_name)}"
        return f"∀ {' '.join(variables)} : {carrier}, {body}"

    arms = "\n".join(
        f"  | ⟨{i}, _⟩, ⟨{j}, _⟩ => ⟨{cell}, by decide⟩"
        for i, row in enumerate(table)
        for j, cell in enumerate(row)
    )
    return f"""\
-- Counterexample witnessing that H does not imply T.
--   H: {h_lhs} = {h_rhs}
--   T: {t_lhs} = {t_rhs}
--   Magma: {magma_name} (size {magma_size}), Cayley table = {[list(row) for row in table]}

def {op_name} : {carrier} → {carrier} → {carrier}
{arms}

theorem {theorem_name} :
    ¬ (({prop(h_lhs, h_rhs, h_vars)}) → ({prop(t_lhs, t_rhs, t_vars)})) := by decide
"""


def _parse_renamed(text: str) -> tuple[Term, Term, list[str]]:
    """Parse an equation and rename its variables to ``v0, v1, ...``."""
    lhs, rhs = parse_equation_terms(text)
    names = {name: var(f"v{i}") for i, name in enumerate(sorted(lhs.variables() | rhs.variables()))}
    return lhs.substitute(names), rhs.substitute(names), [v.name for v in names.values()]


def _term_to_lean(term: Term, op_name: str) -> str:
    """Render a term as nested applications of ``op_name``."""
    if term.is_var:
        return term.name
    left, right = term._lr()
    return f"{op_name} ({_term_to_lean(left, op_name)}) ({_term_to_lean(right, op_name)})"


__all__ = ["counterexample_to_lean_theorem"]
