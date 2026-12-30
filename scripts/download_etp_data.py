#!/usr/bin/env python3
"""Download ETP (Equational Theories Project) data for local analysis.

Downloads into research/data/etp/:
- equations.txt: The 4694 equational laws
- implications.csv: The 4694x4694 implication matrix (derived from graph.json)
- implications.csv.sha256: its digest, which ImplicationOracle checks on load

Files that are already present are checked, and fetched again if they are
incomplete. Each file is written under a temporary name and moved into place
only once it is valid, so an interrupted run never leaves a partial file.

Usage:
    python scripts/download_etp_data.py [--force]

Source: https://github.com/teorth/equational_theories
"""

import argparse
import hashlib
import http.client
import json
import os
import sys
import urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"
ETP_DIR = Path(__file__).parent.parent / "research" / "data" / "etp"

EQUATIONS_URL = (
    "https://raw.githubusercontent.com/teorth/equational_theories/main/data/equations.txt"
)
GRAPH_JSON_URL = "https://teorth.github.io/equational_theories/implications/graph.json"

# Maps the internal index values from graph.json to the CSV numeric format.
# This matches the text_to_number array in the ETP website's script.js.
_RLE_VALUE_TO_CSV = [-2, 2, -4, 4, -1, 1, -3, 3, 0]
_MATRIX_DIM = 4694
_TIMEOUT_SECONDS = 60


def fetch(url: str) -> bytes:
    """Return the whole body of ``url``; a truncated response raises."""
    print(f"Downloading {url}...")
    with urllib.request.urlopen(url, timeout=_TIMEOUT_SECONDS) as resp:
        body: bytes = resp.read()
    return body


def parse_equations_text(text: str) -> list[dict]:
    """Parse the ETP equations.txt format into structured data."""
    equations = []
    for i, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        equations.append({"id": i, "raw": line})
    return equations


def check_equations(text: str) -> None:
    """Raise ValueError unless ``text`` holds the complete list of equations."""
    equations = parse_equations_text(text)
    if len(equations) != _MATRIX_DIM or not all("=" in eq["raw"] for eq in equations):
        raise ValueError(f"expected {_MATRIX_DIM} equations, found {len(equations)} lines")


def check_matrix(path: Path) -> None:
    """Raise ValueError unless ``path`` holds a complete, square matrix."""
    n_rows = 0
    with open(path, encoding="utf-8") as f:
        for n_rows, line in enumerate(f, start=1):
            n_cols = line.count(",") + 1
            if n_cols != _MATRIX_DIM or not line.endswith("\n"):
                raise ValueError(f"row {n_rows} is incomplete: {n_cols} of {_MATRIX_DIM} columns")
    if n_rows != _MATRIX_DIM:
        raise ValueError(f"{n_rows} of {_MATRIX_DIM} rows")


def sha256_of(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sidecar_for(path: Path) -> Path:
    """The digest file that ImplicationOracle looks for next to the matrix."""
    return path.with_name(path.name + ".sha256")


def check_digest(path: Path) -> None:
    """Raise ValueError if the sidecar exists but is blank or does not match."""
    sidecar = sidecar_for(path)
    if not sidecar.exists():
        return
    recorded = sidecar.read_text(encoding="utf-8").split()
    if not recorded:
        raise ValueError(f"{sidecar.name} is blank")
    if recorded[0].lower() != sha256_of(path):
        raise ValueError(f"digest does not match {sidecar.name}")


def write_atomic(dest: Path, text: str) -> None:
    """Write ``dest`` in one step, leaving any previous version intact on failure."""
    tmp = dest.with_name(dest.name + ".part")
    try:
        tmp.write_text(text, encoding="utf-8", newline="")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"  -> {dest.stat().st_size:,} bytes saved to {dest}")


def decode_graph(body: bytes) -> str:
    """Expand graph.json into the text of implications.csv.

    The ETP site serves the 4694x4694 implication matrix as an RLE-compressed
    JSON blob (~9MB). The result is the same CSV that the website's "Download
    raw implications table" button produces (~56MB).
    """
    rle = json.loads(body).get("rle_encoded_array") or []
    if len(rle) % 2:
        raise ValueError("graph.json has an odd number of run-length entries")

    # Decode RLE: pairs of (value, count)
    decoded: list[str] = []
    for value, count in zip(rle[::2], rle[1::2], strict=True):
        if not 0 <= value < len(_RLE_VALUE_TO_CSV):
            raise ValueError(f"graph.json has an unknown value {value}")
        decoded.extend([str(_RLE_VALUE_TO_CSV[value])] * count)

    expected = _MATRIX_DIM * _MATRIX_DIM
    if len(decoded) != expected:
        raise ValueError(f"decoded {len(decoded)} values, expected {expected}")
    return "".join(
        ",".join(decoded[start : start + _MATRIX_DIM]) + "\n"
        for start in range(0, expected, _MATRIX_DIM)
    )


def ensure_equations(dest: Path, force: bool) -> None:
    """Make sure ``dest`` is a complete equations.txt."""
    if dest.exists() and not force:
        try:
            check_equations(dest.read_text(encoding="utf-8"))
            print(f"Skipping {dest.name} (already complete)")
            return
        except ValueError as exc:
            print(f"Existing {dest.name} is not usable ({exc}); fetching it again.")
    text = fetch(EQUATIONS_URL).decode("utf-8")
    check_equations(text)
    write_atomic(dest, text)


def ensure_matrix(dest: Path, force: bool) -> None:
    """Make sure ``dest`` is a complete implications.csv with a matching digest."""
    if dest.exists() and not force:
        try:
            check_digest(dest)
            check_matrix(dest)
            print(f"Skipping {dest.name} (already complete)")
            if not sidecar_for(dest).exists():
                write_atomic(sidecar_for(dest), f"{sha256_of(dest)}  {dest.name}\n")
            return
        except ValueError as exc:
            print(f"Existing {dest.name} is not usable ({exc}); fetching it again.")
    write_atomic(dest, decode_graph(fetch(GRAPH_JSON_URL)))
    write_atomic(sidecar_for(dest), f"{sha256_of(dest)}  {dest.name}\n")


def write_summary(equations_path: Path, dest: Path) -> None:
    equations = parse_equations_text(equations_path.read_text(encoding="utf-8"))
    summary = {
        "total_equations": len(equations),
        "first_5": equations[:5],
        "last_5": equations[-5:],
    }
    write_atomic(dest, json.dumps(summary, indent=2) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download the ETP equations and matrix.")
    parser.add_argument(
        "--force", action="store_true", help="Fetch the files again even if they look complete"
    )
    args = parser.parse_args(argv)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ETP_DIR.mkdir(parents=True, exist_ok=True)

    failed = False
    equations_path = ETP_DIR / "equations.txt"
    for name, ensure in (("equations.txt", ensure_equations), ("implications.csv", ensure_matrix)):
        try:
            ensure(ETP_DIR / name, args.force)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            print(f"FAILED to get {name}: {exc}", file=sys.stderr)
            failed = True

    if equations_path.exists():
        write_summary(equations_path, DATA_DIR / "equations_summary.json")

    if failed:
        print("\nSome downloads failed.", file=sys.stderr)
        return 1
    print("\nAll downloads complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
