"""Tests for the Python → Lean 4 counterexample bridge (issues #32, #64)."""

from __future__ import annotations

import re
import shutil
import subprocess

import pytest

from equation_analyzer import CANONICAL_MAGMAS
from lean_bridge import counterexample_to_lean_theorem

LEFT_PROJECTION = [[0, 0], [1, 1]]


def emit(**overrides) -> str:
    args = {
        "h_text": "x * y = x",
        "t_text": "x * y = y * x",
        "magma_name": "LP",
        "magma_size": 2,
        "magma_table": LEFT_PROJECTION,
    }
    return counterexample_to_lean_theorem(**(args | overrides))


class TestEmittedTheorem:
    @pytest.mark.unit
    def test_exact_operation_and_statement(self):
        """The table is not symmetric and H and T differ in shape, so swapping
        operands, rows with columns, sides, or H with T changes the text."""
        lean = emit(
            h_text="x * y = x",
            t_text="(x * y) * z = x * (y * z)",
            magma_name="A",
            magma_table=[[0, 1], [0, 0]],
            theorem_name="a_thm",
        )
        definition, theorem = lean.split("\n\n", 1)[1].split("\n\n")
        assert definition == (
            "def op_A : Fin 2 → Fin 2 → Fin 2\n"
            "  | ⟨0, _⟩, ⟨0, _⟩ => ⟨0, by decide⟩\n"
            "  | ⟨0, _⟩, ⟨1, _⟩ => ⟨1, by decide⟩\n"
            "  | ⟨1, _⟩, ⟨0, _⟩ => ⟨0, by decide⟩\n"
            "  | ⟨1, _⟩, ⟨1, _⟩ => ⟨0, by decide⟩"
        )
        assert theorem == (
            "theorem a_thm :\n"
            "    ¬ ((∀ v0 v1 : Fin 2, op_A (v0) (v1) = v0) → "
            "(∀ v0 v1 v2 : Fin 2, op_A (op_A (v0) (v1)) (v2) = op_A (v0) (op_A (v1) (v2))))"
            " := by decide\n"
        )

    @pytest.mark.unit
    def test_header_describes_the_parsed_equations(self):
        lean = emit(h_text="x1 * x2 = x2 * x1", t_text="fun * y = fun")
        assert "--   H: (v0 * v1) = (v1 * v0)\n" in lean
        assert "--   T: (v0 * v1) = v0\n" in lean
        # Neither the digit-bearing names nor the Lean keyword is emitted.
        assert "x1" not in lean and "fun" not in lean

    @pytest.mark.unit
    def test_accepts_the_projects_own_magmas(self):
        for magma in CANONICAL_MAGMAS:
            lean = emit(magma_name=magma.name, magma_size=magma.size, magma_table=magma.table)
            assert re.search(r"^def op_[A-Za-z0-9_]+ : Fin", lean, re.MULTILINE), magma.name


class TestRejectedInput:
    @pytest.mark.unit
    @pytest.mark.parametrize("name", ["", "   ", "()", "A\n#exit", "A\r#exit", "A\u2028x"])
    def test_magma_name(self, name: str):
        with pytest.raises(ValueError, match="magma_name"):
            emit(magma_name=name)

    @pytest.mark.unit
    @pytest.mark.parametrize("name", ["", "a b", "1a", "t : True := trivial\n#exit", "a\n"])
    def test_theorem_name(self, name: str):
        with pytest.raises(ValueError, match="theorem_name"):
            emit(theorem_name=name)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("size", "table"),
        [
            (0, []),
            (-1, []),
            (3, [[0, 0], [1, 0]]),
            (2, [[0, 0], [1]]),
            (2, [[0, 2], [1, 0]]),
            (2, [[0, -1], [1, 0]]),
        ],
    )
    def test_table(self, size: int, table: list[list[int]]):
        with pytest.raises(ValueError, match="size|rows|columns|range"):
            emit(magma_size=size, magma_table=table)

    @pytest.mark.unit
    @pytest.mark.parametrize("text", ["not an equation", "x ⊕ y = x", "x * = y"])
    def test_equation(self, text: str):
        with pytest.raises(ValueError):
            emit(h_text=text)


# ---------------------------------------------------------------------------
# Cross-language e2e: opt-in test that runs lean on a sample of theorems.
# ---------------------------------------------------------------------------

# Sample counterexample bank: each entry is (H, T, magma_name, size, table).
# Each entry is a real (H ⇏ T) witnessed by the supplied magma. The list
# anchors the issue #64 acceptance criterion of ≥10 verified samples.
_LEAN_E2E_SAMPLES: list[tuple[str, str, str, int, list[list[int]]]] = [
    # Each entry must be a real counterexample: the magma satisfies H but
    # not T. Lean's `decide` will reject the snippet otherwise (verified
    # by the cross-language e2e test below — the constraint is enforced
    # by the theorem prover, not by hand).
    ("x * y = x", "x * y = y * x", "LP", 2, [[0, 0], [1, 1]]),
    ("x * y = y", "x * y = y * x", "RP", 2, [[0, 1], [0, 1]]),
    ("x * y = x", "x * y = y", "LP_vs_RP", 2, [[0, 0], [1, 1]]),
    ("x * y = y * x", "x * y = x", "C0", 2, [[0, 0], [0, 0]]),
    ("x * x = x", "x * y = x", "RP_idempotent_not_LP", 2, [[0, 1], [0, 1]]),
    ("x * x = x", "x * y = y", "LP_idempotent_not_RP", 2, [[0, 0], [1, 1]]),
    ("x * y = y * x", "x = x * x", "C0_comm_not_idempotent", 2, [[0, 0], [0, 0]]),
    ("x * x = x", "x * y = y * x", "LP_idempotent_not_comm", 2, [[0, 0], [1, 1]]),
    ("x * y = y * x", "(x * y) * z = x * (y * z)", "CM_comm_not_assoc", 2, [[1, 1], [1, 0]]),
    ("(x * y) * z = x * (y * z)", "x * y = y * x", "LP_assoc_not_comm", 2, [[0, 0], [1, 1]]),
]


class TestLeanE2EVerification:
    """Run ``lean`` on each emitted snippet (``pytest -m cross_language``)."""

    @pytest.mark.cross_language
    @pytest.mark.parametrize(
        ("h_text", "t_text", "magma_name", "size", "table"),
        _LEAN_E2E_SAMPLES,
        ids=[s[2] for s in _LEAN_E2E_SAMPLES],
    )
    def test_sample_theorem_compiles_under_lean(
        self,
        h_text: str,
        t_text: str,
        magma_name: str,
        size: int,
        table: list[list[int]],
        tmp_path,
    ):
        if shutil.which("lean") is None:
            pytest.skip("lean toolchain not installed; skipping cross-language e2e")

        lean_src = counterexample_to_lean_theorem(
            h_text=h_text,
            t_text=t_text,
            magma_name=magma_name,
            magma_size=size,
            magma_table=table,
        )
        lean_file = tmp_path / "Snippet.lean"
        lean_file.write_text(lean_src, encoding="utf-8")
        result = subprocess.run(
            ["lean", str(lean_file)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, (
            f"Lean rejected the emitted snippet for ({magma_name}):\n"
            f"--- source ---\n{lean_src}\n--- stdout ---\n{result.stdout}\n"
            f"--- stderr ---\n{result.stderr}"
        )


class TestLeanE2EBankSize:
    """The cross-language bank must contain at least 10 samples — issue #64
    acceptance criterion. Pinned as a regression sentinel so future trims
    surface as a failed test rather than silent removal.
    """

    @pytest.mark.unit
    def test_e2e_sample_bank_has_at_least_ten_entries(self):
        assert len(_LEAN_E2E_SAMPLES) >= 10, (
            f"Issue #64 requires ≥10 verified counterexamples; bank has {len(_LEAN_E2E_SAMPLES)}."
        )
