"""Tests for tla/Counterexamples/counterexample_db.py."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from data_models import Counterexample, Magma

_SCRIPT = Path(__file__).resolve().parents[2] / "tla" / "Counterexamples" / "counterexample_db.py"


@pytest.fixture(scope="module")
def cdb():
    spec = importlib.util.spec_from_file_location("counterexample_db", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _counterexample(premise_id: int) -> Counterexample:
    return Counterexample(
        premise_id=premise_id,
        conclusion_id=4512,
        magma=Magma(size=2, operation=[[1, 1], [1, 0]]),
        red_flags={"non_associative"},
        assignment={"x": 0},
    )


@pytest.fixture
def db_file(tmp_path, cdb):
    """A saved database holding records for premises 43, 44, 45 and 46."""
    path = tmp_path / "db.json"
    db = cdb.CounterexampleDatabase(path)
    for premise_id in range(43, 47):
        db.add(_counterexample(premise_id))
    db.save()
    return path


def test_round_trip_keeps_every_field(cdb, db_file):
    db = cdb.CounterexampleDatabase(db_file)
    assert db.counterexamples == [_counterexample(i) for i in range(43, 47)]
    assert len(db.get_counterexamples(45, 4512)) == 1


def test_loading_twice_does_not_duplicate_records(cdb, db_file):
    db = cdb.CounterexampleDatabase(db_file)
    db.load()
    assert len(db.counterexamples) == 4


@pytest.mark.parametrize(
    "breakage",
    [
        lambda record: record.pop("magma"),
        lambda record: record["magma"]["operation"].pop(),
        lambda record: record.update(magma=None),
    ],
    ids=["missing-key", "incomplete-table", "wrong-type"],
)
def test_malformed_record_raises_and_leaves_file_alone(cdb, db_file, breakage):
    data = json.loads(db_file.read_text())
    breakage(data[1])
    db_file.write_text(json.dumps(data))
    before = db_file.read_text()

    with pytest.raises(ValueError, match="record 1"):
        cdb.CounterexampleDatabase(db_file)
    assert db_file.read_text() == before


def test_invalid_json_raises(cdb, tmp_path):
    path = tmp_path / "db.json"
    path.write_text("[{")
    with pytest.raises(ValueError, match="Could not load"):
        cdb.CounterexampleDatabase(path)


def test_failed_save_keeps_the_old_file(cdb, db_file, monkeypatch):
    db = cdb.CounterexampleDatabase(db_file)
    before = db_file.read_text()

    def interrupted(data, handle, **kwargs):
        handle.write("[")
        raise OSError("disk full")

    monkeypatch.setattr(cdb.json, "dump", interrupted)
    with pytest.raises(OSError, match="disk full"):
        db.save()
    assert db_file.read_text() == before
    assert list(db_file.parent.iterdir()) == [db_file]


def test_absence_of_a_record_is_not_reported_as_truth(cdb, tmp_path):
    entry = cdb.CounterexampleDatabase(tmp_path / "none.json").generate_cheatsheet_entry(43, 4512)
    assert entry["status"] == "no_counterexample_recorded"
    assert "not evidence" in entry["recommendation"]
