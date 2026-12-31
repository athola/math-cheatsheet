"""Implication oracle for the ETP dataset.

Loads the 4694-equation implication matrix and provides fast queries.

Expected CSV format
-------------------
- **Shape**: square N x N (N = 4694 for the full ETP dataset).
- **Dtype**: integer values in the set ``{-4, -3, 3, 4}``; no zeros, no other
  integers. Row ``i`` describes what equation ``i+1`` implies about the
  equations in each column.

Encoding
--------
    3  = proven TRUE (implication holds)
   -3  = proven FALSE (implication does not hold)
    4  = conjectured TRUE
   -4  = conjectured FALSE

Validation
----------
At construction time the oracle enforces these integrity checks and raises
``ValueError`` (or ``FileNotFoundError``) if any fail:

1. The file must exist (hint: ``make download-etp``) and must not be empty.
2. Every row must have the same number of columns (no ragged rows).
3. The matrix must be square.
4. All entries must be integers in the encoding set above.

Usage
-----
    oracle = ImplicationOracle("research/data/etp/implications.csv")
    result = oracle.query(43, 4512)  # Does eq 43 imply eq 4512?
    # Returns: True, False, or None (unknown)
"""

from __future__ import annotations

import csv
import functools
import hashlib
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Final

import numpy as np

_PROVEN_TRUE: Final = 3
_CONJECTURED_TRUE: Final = 4
_PROVEN_FALSE: Final = -3
_CONJECTURED_FALSE: Final = -4

# Single source of truth for what each matrix code means. The validator,
# decode_truth() and the TRUE counts all derive from it.
_ENCODING: Final[Mapping[int, bool]] = MappingProxyType(
    {
        _PROVEN_TRUE: True,
        _CONJECTURED_TRUE: True,
        _PROVEN_FALSE: False,
        _CONJECTURED_FALSE: False,
    }
)
_TRUE_CODES: Final = tuple(code for code, truth in _ENCODING.items() if truth)


class ImplicationOracle:
    """Fast lookup for the 22M implication matrix."""

    def __init__(self, csv_path: str | Path, *, expected_sha256: str | None = None):
        """Load and validate an ETP implication CSV.

        Parameters
        ----------
        csv_path:
            Path to the matrix CSV.
        expected_sha256:
            Optional SHA-256 hex digest. When provided, the file's digest
            must match or ``ValueError`` is raised. When
            ``csv_path.with_suffix(csv_path.suffix + ".sha256")`` exists,
            its contents are used as the expected digest automatically.
        """
        self.csv_path = Path(csv_path)
        self._matrix: np.ndarray = np.array([], dtype=np.int8)
        self._eq_ids: list[int] = []  # row index → equation ID
        self._eq_to_row: dict[int, int] = {}  # equation ID → row index
        self._col_eq_ids: list[int] = []  # column index → equation ID
        self._eq_to_col: dict[int, int] = {}
        self._expected_sha256 = expected_sha256 or self._load_sidecar_digest()
        self._load()

    def _load_sidecar_digest(self) -> str | None:
        """Return the digest from a sibling ``.sha256`` file, if present."""
        sidecar = self.csv_path.with_suffix(self.csv_path.suffix + ".sha256")
        if not sidecar.exists():
            return None
        raw = sidecar.read_text(encoding="utf-8").strip()
        if not raw:
            raise ValueError(
                f"Checksum file {sidecar} is empty. Delete it, or run"
                " `make download-etp` to write a new one."
            )
        # Common sha256sum format: "<hex>  <filename>". Take just the hex.
        return raw.split()[0]

    def _verify_digest(self) -> None:
        """Raise if a digest is expected and the file does not match it."""
        if self._expected_sha256 is None:
            return
        hasher = hashlib.sha256()
        with open(self.csv_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                hasher.update(chunk)
        actual = hasher.hexdigest()
        if actual.lower() != self._expected_sha256.lower():
            raise ValueError(
                f"Implication matrix checksum mismatch for {self.csv_path}:"
                f" expected {self._expected_sha256[:16]}..., got {actual[:16]}..."
                " Run `make download-etp` to refetch a clean copy."
            )

    _VALID_VALUES: Final[tuple[int, ...]] = tuple(sorted(_ENCODING))

    def _load(self):
        """Load the CSV into a numpy array for fast queries.

        Validates shape and encoding. See module docstring for the contract.
        """
        if not self.csv_path.exists():
            raise FileNotFoundError(
                f"Implication matrix CSV not found at {self.csv_path}."
                " Run `make download-etp` to fetch it from the ETP repository."
            )

        self._verify_digest()

        rows: list[list[int]] = []
        row_len: int | None = None
        with open(self.csv_path, encoding="utf-8") as f:
            reader = csv.reader(f)
            for line_no, row in enumerate(reader, start=1):
                try:
                    parsed = [int(x) for x in row]
                except ValueError as exc:
                    raise ValueError(
                        f"Non-integer entry in {self.csv_path}, row {line_no}: {exc}"
                    ) from exc
                if row_len is None:
                    row_len = len(parsed)
                elif len(parsed) != row_len:
                    raise ValueError(
                        f"Ragged matrix in {self.csv_path}: row {line_no} has"
                        f" {len(parsed)} columns, expected {row_len}."
                    )
                invalid = set(parsed) - _ENCODING.keys()
                if invalid:
                    col = next(i for i, value in enumerate(parsed) if value in invalid)
                    raise ValueError(
                        f"Implication matrix {self.csv_path} has an invalid encoding:"
                        f" value {parsed[col]} at row {line_no}, column {col + 1};"
                        f" expected one of {self._VALID_VALUES}."
                    )
                rows.append(parsed)

        if not rows:
            raise ValueError(
                f"Implication matrix {self.csv_path} is empty."
                " Run `make download-etp` to refetch it."
            )

        self._matrix = np.array(rows, dtype=np.int8)
        n_rows, n_cols = self._matrix.shape
        if n_rows != n_cols:
            raise ValueError(
                f"Implication matrix must be square; got shape {n_rows}x{n_cols}"
                f" from {self.csv_path}. A truncated or mismatched file is the"
                " most likely cause; try `make download-etp` to refetch."
            )
        # Matrix is 4694x4694. Row i = Col i = Equation (i+1).
        # Verified: diagonal is all TRUE (self-implication),
        # row 0 implies only 1 (tautology x=x), row 1 implies all (collapse x=y).
        self._eq_ids = list(range(1, n_rows + 1))
        self._col_eq_ids = list(range(1, n_cols + 1))
        self._eq_to_row = {eq_id: i for i, eq_id in enumerate(self._eq_ids)}
        self._eq_to_col = {eq_id: j for j, eq_id in enumerate(self._col_eq_ids)}

    @functools.cached_property
    def _eq_to_class(self) -> dict[int, int]:
        """Map each equation to its equivalence class, built on first use.

        Two equations are equivalent when their rows agree on what is TRUE.
        Whether an entry is proven or conjectured does not matter: comparing
        raw codes would split one class into several.
        """
        truth = np.isin(self._matrix, _TRUE_CODES)
        class_of_row: dict[bytes, int] = {}
        return {
            eq_id: class_of_row.setdefault(row.tobytes(), len(class_of_row))
            for eq_id, row in zip(self._eq_ids, truth)
        }

    def equivalence_class(self, eq_id: int) -> int | None:
        """Return the equivalence class ID for an equation, or None if out of range."""
        return self._eq_to_class.get(eq_id)

    @property
    def num_equations(self) -> int:
        return len(self._col_eq_ids)

    @property
    def shape(self) -> tuple[int, int]:
        return self._matrix.shape

    def query(self, hypothesis_id: int, target_id: int) -> bool | None:
        """Query whether hypothesis implies target.

        Returns True, False, or None (unknown/out of range).
        """
        if hypothesis_id not in self._eq_to_row:
            return None
        if target_id not in self._eq_to_col:
            return None

        row = self._eq_to_row[hypothesis_id]
        col = self._eq_to_col[target_id]
        return self.decode_truth(self._matrix[row, col])

    @staticmethod
    def decode_truth(val: int | np.integer) -> bool | None:
        """Decode a raw matrix value into a tri-state truth.

        Returns ``True`` for proven or conjectured TRUE (3, 4),
        ``False`` for proven or conjectured FALSE (-3, -4),
        and ``None`` for any other value.
        """
        return _ENCODING.get(val)  # type: ignore[arg-type]  # NumPy integers hash like ints

    def row_true_count(self, eq_id: int) -> int:
        """How many equations does eq_id imply?

        Raises ``KeyError`` when ``eq_id`` is not in the matrix.
        """
        row = self._eq_to_row.get(eq_id)
        if row is None:
            raise KeyError(
                f"row_true_count: equation {eq_id} not in range"
                f" [{min(self._eq_ids)}, {max(self._eq_ids)}]."
            )
        return int(np.isin(self._matrix[row], _TRUE_CODES).sum())

    def is_collapse(self, eq_id: int) -> bool:
        """Does this equation imply ALL others (force |M|=1)?"""
        return self.row_true_count(eq_id) == self.num_equations

    def classify(self, eq_id: int) -> str:
        """Classify equation by implication strength."""
        n = self.row_true_count(eq_id)
        total = self.num_equations
        if n == total:
            return "collapse"
        if n == 1:
            return "tautology"
        if n <= 5:
            return "weak"
        if n <= 1000:
            return "mid"
        return "strong"
