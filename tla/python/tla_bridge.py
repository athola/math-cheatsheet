#!/usr/bin/env python3
"""
TLA+ Bridge for Automated Counterexample Generation

This module provides Python integration with TLA+ model checker
for automated counterexample finding in finite magmas.

When the compiled Rust extension `magma_core` is available, generation
and property checks run 20-60x faster. Falls back to pure Python otherwise.
"""

from __future__ import annotations

import functools
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

# Requires PYTHONPATH=src:tla/python (set by Makefile)
from data_models import Counterexample, Magma
from equation_analyzer import parse_equation

_logger = logging.getLogger(__name__)

try:
    from magma_core import generate_all_magmas as _rust_generate  # type: ignore[import-not-found]
except ImportError:
    _rust_generate = None
    _logger.warning(
        "magma_core Rust extension not available; falling back to pure Python "
        "(20-60x slower). Build with: cd rust && maturin develop --release"
    )

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_ETP_EQUATIONS_PATH = _PROJECT_ROOT / "research" / "data" / "etp" / "equations.txt"

# Largest carrier generate_all_magmas can enumerate: size 4 has 4^16 (about 4.3
# billion) operations, too many to hold as objects in either backend.
MAX_EXHAUSTIVE_SIZE = 3

# TLC exit codes (tlc2.output.EC.ExitStatus) for a completed check and for the
# violation of a checked state invariant. Every other code means that TLC did
# not reach a verdict: 10 false ASSUME, 75 evaluation error, 150 parse error,
# 151 bad configuration, 255 unexpected exception.
_TLC_SUCCESS = 0
_TLC_INVARIANT_VIOLATED = 12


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


def to_python_magma(magma) -> Magma:
    """Convert a Rust Magma to a data_models.Magma (for serialization methods)."""
    if isinstance(magma, Magma):
        return magma
    return Magma(
        size=magma.size,
        operation=[list(row) for row in magma.operation],
    )


def evaluate_equation(magma: Magma, equation: str, assignment: dict[str, int]) -> bool:
    """Evaluate an equation in a magma given a specific variable assignment.

    Args:
        magma: The finite magma to evaluate in.
        equation: Equation string in the form "LHS = RHS", e.g. "x ◇ y = y ◇ x".
                  Accepts both ◇ and * as the binary operation symbol.
        assignment: Map from variable names to carrier elements, e.g. {"x": 0, "y": 1}.

    Returns:
        True if LHS and RHS evaluate to the same element under the assignment.
    """
    eq = parse_equation(equation)
    required = eq.lhs.variables() | eq.rhs.variables()
    missing = required - set(assignment)
    if missing:
        raise ValueError(
            f"Assignment missing variable(s) {sorted(missing)}; required: {sorted(required)}"
        )
    lhs_val = eq.lhs.evaluate(magma.operation, assignment)
    rhs_val = eq.rhs.evaluate(magma.operation, assignment)
    return lhs_val == rhs_val


def search_counterexample(
    equations_holding: list[int], equation_to_test: int, max_size: int = MAX_EXHAUSTIVE_SIZE
) -> Counterexample | None:
    """Search for a magma where all ``equations_holding`` hold but ``equation_to_test`` does not.

    Equations are identified by their 1-based line number in the ETP equations.txt file.
    Searches exhaustively over magmas of size 2 up to ``max_size``. Size 1 is skipped
    because every equation holds there.

    Args:
        equations_holding: List of ETP equation IDs that must hold in the witness magma.
        equation_to_test: ETP equation ID that must *not* hold in the witness magma.
        max_size: Maximum magma carrier size to search, at most ``MAX_EXHAUSTIVE_SIZE``.

    Returns:
        A Counterexample if a witness is found, or None if none exists up to max_size.

    Raises:
        ValueError: If any equation ID is out of range for equations.txt, or
            ``max_size`` is too large to search exhaustively.
        FileNotFoundError: If equations.txt is missing.
    """
    # None means "searched and found nothing", so refuse a size that would
    # not be searched instead of quietly stopping earlier.
    if max_size > MAX_EXHAUSTIVE_SIZE:
        raise ValueError(
            f"max_size={max_size} too large for exhaustive search (max {MAX_EXHAUSTIVE_SIZE})"
        )

    lines = _ETP_EQUATIONS_PATH.read_text(encoding="utf-8").splitlines()
    total_equations = len(lines)

    def _load(eq_id: int):
        if eq_id < 1 or eq_id > total_equations:
            raise ValueError(f"Equation ID {eq_id} out of range 1-{total_equations}")
        return parse_equation(lines[eq_id - 1].strip())

    premises = [_load(eid) for eid in equations_holding]
    target = _load(equation_to_test)

    for size in range(2, max_size + 1):
        for magma_obj in generate_all_magmas(size):
            m = to_python_magma(magma_obj)
            table = m.operation
            if all(p.holds_in(table, size) for p in premises) and not target.holds_in(table, size):
                premise_id = equations_holding[0] if len(equations_holding) == 1 else -1
                return Counterexample(
                    premise_id=premise_id,
                    conclusion_id=equation_to_test,
                    magma=m,
                )

    return None


class TLAModelChecker:
    """Interface to TLA+ model checker."""

    def __init__(self, tla_dir: str):
        self.tla_dir = tla_dir
        self.tla_modules = ["Magma", "EquationChecking", "MagmaModel"]

    def _find_tla_tools(self) -> Path | None:
        """Locate tla2tools.jar in standard locations."""
        candidates = [
            Path(self.tla_dir).parent / "tools" / "tla2tools.jar",
            Path("/usr/share/tla/tla2tools.jar"),
            Path.home() / "tla" / "tools" / "tla2tools.jar",
        ]
        return next((p for p in candidates if p.exists()), None)

    def check_property(
        self, module: str, property_name: str, constants: dict[str, Any]
    ) -> tuple[bool, str | None]:
        """Run TLC to check that a state invariant holds in every reachable state.

        Args:
            module: TLA+ module name (without .tla extension). The module must
                define its behaviour as ``Spec``, as Size2Check.tla does.
            property_name: Operator in ``module`` to check as an INVARIANT.
            constants: Values for the module's CONSTANTS: ints, strings, bools
                or sets of these. TLC config files cannot hold tuples.

        Returns:
            (True, None) if the invariant holds; (False, trace) if TLC found a
            state that violates it, where trace is TLC's error output.

        Raises:
            RuntimeError: If tla2tools.jar is not found, TLC times out (>120 s),
                or TLC stops without a verdict (parse error, unknown property,
                missing constant, false ASSUME, evaluation error).
            FileNotFoundError: If the .tla module file does not exist.
            TypeError: If a constant cannot be written in a TLC config file.
        """
        jar = self._find_tla_tools()
        if jar is None:
            raise RuntimeError("tla2tools.jar not found. Run: bash scripts/setup_tla_tools.sh")

        tla_file = Path(self.tla_dir) / f"{module}.tla"
        if not tla_file.exists():
            raise FileNotFoundError(f"TLA+ module not found: {tla_file}")

        config = self._generate_config(property_name, constants)

        # -metadir keeps TLC's state files out of the source tree.
        with tempfile.TemporaryDirectory() as workdir:
            config_path = Path(workdir) / f"{module}.cfg"
            config_path.write_text(config, encoding="utf-8")
            cmd = [
                "java",
                "-XX:+UseParallelGC",
                "-cp",
                str(jar.resolve()),
                "tlc2.TLC",
                "-deadlock",
                "-noGenerateSpecTE",
                "-metadir",
                workdir,
                "-config",
                str(config_path),
                str(tla_file.resolve()),
            ]
            _logger.debug("Running TLC: %s", " ".join(cmd))
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=120,
                    cwd=self.tla_dir,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"TLC timed out after 120s for module {module}") from exc

        if proc.returncode == _TLC_SUCCESS:
            return True, None

        output = proc.stdout + proc.stderr
        if proc.returncode != _TLC_INVARIANT_VIOLATED:
            raise RuntimeError(
                f"TLC could not check {property_name} in {module} "
                f"(exit code {proc.returncode}):\n{output}"
            )
        error_at = output.find("Error:")
        return False, output[max(error_at, 0) :]

    def _generate_config(self, property_name: str, constants: dict[str, Any]) -> str:
        lines = ["SPECIFICATION Spec", f"INVARIANT {property_name}"]
        if constants:
            lines.append("CONSTANTS")
            lines.extend(
                f"    {name} = {self._format_tla_value(value)}" for name, value in constants.items()
            )
        return "\n".join(lines) + "\n"

    def _format_tla_value(self, value: Any) -> str:
        if isinstance(value, set):
            return "{" + ", ".join(self._format_tla_value(v) for v in value) + "}"
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        if isinstance(value, str):
            return f'"{value}"'
        if isinstance(value, int):
            return str(value)
        raise TypeError(f"TLC config files cannot express {value!r}")


# Predefined counterexamples for common non-implications
COUNTEREXAMPLES: dict[tuple[int, int], Magma] = {}


def get_counterexample(premise_id: int, conclusion_id: int) -> Magma | None:
    """Get known counterexample for implication premise_id => conclusion_id."""
    return COUNTEREXAMPLES.get((premise_id, conclusion_id))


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
