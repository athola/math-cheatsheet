"""Tests for scripts/download_etp_data.py. Nothing here uses the network."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import download_etp_data as dl  # noqa: E402

from implication_oracle import ImplicationOracle  # noqa: E402

EQUATIONS = "x = x\nx = y\n"
MATRIX = "3,-3\n3,3\n"
# Value 7 is TRUE and 6 is FALSE in graph.json's own numbering.
GRAPH = json.dumps({"rle_encoded_array": [7, 1, 6, 1, 7, 2]}).encode()


@pytest.fixture(autouse=True)
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Two equations, a temporary data directory, and no way out to the network."""

    def no_network(*_a, **_kw):
        raise AssertionError("test tried to use the network")

    monkeypatch.setattr(dl.urllib.request, "urlopen", no_network)
    monkeypatch.setattr(dl.urllib.request, "urlretrieve", no_network)
    monkeypatch.setattr(dl, "_MATRIX_DIM", 2)
    monkeypatch.setattr(dl, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(dl, "ETP_DIR", tmp_path / "etp")
    dl.ETP_DIR.mkdir()


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Serve bodies (or raise exceptions) by URL, and record what was fetched."""
    state: dict = {
        "bodies": {dl.EQUATIONS_URL: EQUATIONS.encode(), dl.GRAPH_JSON_URL: GRAPH},
        "fetched": [],
    }

    class Response:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return None

        def read(self) -> bytes:
            if isinstance(self.body, Exception):
                raise self.body
            return self.body

    def urlopen(url, **_kw):
        state["fetched"].append(url)
        return Response(state["bodies"][url])

    monkeypatch.setattr(dl.urllib.request, "urlopen", urlopen)
    return state


def matrix_path() -> Path:
    return dl.ETP_DIR / "implications.csv"


def sidecar_path() -> Path:
    return dl.ETP_DIR / "implications.csv.sha256"


def write_existing(matrix: str = MATRIX, equations: str = EQUATIONS) -> None:
    (dl.ETP_DIR / "equations.txt").write_text(equations, encoding="utf-8")
    matrix_path().write_text(matrix, encoding="utf-8")


@pytest.mark.unit
def test_fresh_download_can_be_loaded_by_the_oracle(server: dict):
    assert dl.main([]) == 0
    assert matrix_path().read_text() == MATRIX
    digest = hashlib.sha256(MATRIX.encode()).hexdigest()
    assert sidecar_path().read_text().split() == [digest, "implications.csv"]
    assert ImplicationOracle(matrix_path()).query(1, 2) is False
    assert (dl.ETP_DIR / "equations.txt").read_text() == EQUATIONS
    assert not (dl.DATA_DIR / "equations.txt").exists(), "nothing reads a second copy"
    summary = (dl.DATA_DIR / "equations_summary.json").read_text()
    assert json.loads(summary)["total_equations"] == 2
    assert summary.endswith("}\n"), "a pre-commit hook rejects a file without a final newline"


@pytest.mark.unit
def test_complete_files_are_not_fetched_again(server: dict):
    write_existing()
    assert dl.main([]) == 0
    assert server["fetched"] == []
    assert sidecar_path().exists(), "a verified matrix gets its missing digest"
    assert dl.main([]) == 0
    assert server["fetched"] == []


@pytest.mark.unit
@pytest.mark.parametrize("partial", ["", "3,-3\n", "3,-3\n3", "3,-3\n3,3", "3,-3\n3,\n4"])
def test_partial_matrix_is_fetched_again(server: dict, partial: str):
    write_existing(matrix=partial)
    assert dl.main([]) == 0
    assert matrix_path().read_text() == MATRIX


@pytest.mark.unit
def test_partial_equations_are_fetched_again(server: dict):
    write_existing(equations="x = x\n")
    assert dl.main([]) == 0
    assert (dl.ETP_DIR / "equations.txt").read_text() == EQUATIONS


@pytest.mark.unit
@pytest.mark.parametrize("sidecar", ["", "  \n", "0" * 64])
def test_blank_or_wrong_sidecar_is_not_trusted(server: dict, sidecar: str):
    write_existing(matrix="3,3\n3,3\n")
    sidecar_path().write_text(sidecar)
    assert dl.main([]) == 0
    assert matrix_path().read_text() == MATRIX
    assert sidecar_path().read_text().split()[0] == hashlib.sha256(MATRIX.encode()).hexdigest()


@pytest.mark.unit
def test_force_fetches_complete_files_again(server: dict):
    write_existing(matrix="3,3\n3,3\n")
    assert dl.main(["--force"]) == 0
    assert server["fetched"] == [dl.EQUATIONS_URL, dl.GRAPH_JSON_URL]
    assert matrix_path().read_text() == MATRIX


@pytest.mark.unit
@pytest.mark.parametrize(
    "body",
    [
        http.client.IncompleteRead(b"{"),
        OSError("connection reset"),
        GRAPH[:-5],
        json.dumps({"rle_encoded_array": [7, 1]}).encode(),
        json.dumps({"rle_encoded_array": [7, 3, 7]}).encode(),
        json.dumps({"rle_encoded_array": [-1, 4]}).encode(),
        b"{}",
    ],
)
def test_failed_download_keeps_the_previous_file(server: dict, body):
    write_existing()
    server["bodies"][dl.GRAPH_JSON_URL] = body
    assert dl.main(["--force"]) == 1
    assert matrix_path().read_text() == MATRIX


@pytest.mark.unit
def test_interrupted_write_leaves_no_partial_file(server: dict, monkeypatch: pytest.MonkeyPatch):
    def interrupted(*_a):
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", interrupted)
    with pytest.raises(KeyboardInterrupt):
        dl.ensure_matrix(matrix_path(), force=False)
    assert list(dl.ETP_DIR.iterdir()) == []
