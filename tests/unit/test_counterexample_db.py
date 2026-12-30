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


FLAGS = [f"flag_{letter}" for letter in "hgfedcba"]


@pytest.fixture
def run_main(cdb, db_file, monkeypatch, capsys):
    """Run the command line on ``db_file`` instead of the default database."""
    original = cdb.CounterexampleDatabase

    def run(*argv: str) -> tuple[int, str, str]:
        monkeypatch.setattr(cdb, "CounterexampleDatabase", lambda: original(db_file))
        monkeypatch.setattr("sys.argv", ["counterexample_db.py", *argv])
        try:
            cdb.main()
            code = 0
        except SystemExit as exc:
            code = exc.code
        out, err = capsys.readouterr()
        return code, out, err

    return run


@pytest.mark.parametrize(
    "argv",
    [(), ("explode",), ("search", "43"), ("report",), ("search", "43", "comm")],
    ids=["no-command", "unknown", "one-id", "no-ids", "not-a-number"],
)
def test_wrong_usage_exits_two(run_main, argv):
    """
    Scenario: A script calls the tool with a typo
    Given a command line that names no complete command
    When it runs
    Then it prints the usage to stderr and exits 2, not 0
    """
    code, out, err = run_main(*argv)
    assert code == 2
    assert "usage" in err.lower()
    assert out == ""


def test_search_reports_the_number_of_records(run_main):
    """Given one record for the pair, When searched, Then one is counted."""
    assert run_main("search", "43", "4512") == (
        0,
        "Found 1 counterexamples for E43 => E4512\n",
        "",
    )


def test_report_prints_the_cheatsheet_entry(run_main):
    """Given one record for the pair, When reported, Then the entry is valid JSON."""
    code, out, _ = run_main("report", "43", "4512")
    entry = json.loads(out)
    assert code == 0
    assert entry["implication"] == "E43 => E4512"
    assert entry["status"] == "sometimes_false"
    assert entry["counterexample_count"] == 1
    assert entry["red_flags"] == ["non_associative"]


def test_stats_counts_records_pairs_and_flags(run_main):
    """Given four records of four pairs, When stats run, Then each is counted."""
    code, out, _ = run_main("stats")
    assert code == 0
    assert json.loads(out) == {
        "total_counterexamples": 4,
        "unique_implications": 4,
        "red_flag_frequencies": {"non_associative": 4},
    }


@pytest.mark.parametrize(
    ("count", "status", "advice"),
    [
        (1, "sometimes_false", "Needs further verification"),
        (10, "sometimes_false", "Needs further verification"),
        (11, "likely_false", "Unlikely to be true"),
        (100, "likely_false", "Unlikely to be true"),
        (101, "very_likely_false", "Very unlikely to be true"),
    ],
)
def test_status_follows_the_number_of_records(cdb, tmp_path, count, status, advice):
    """Given n records of one pair, When reported, Then the status changes after 10 and 100."""
    db = cdb.CounterexampleDatabase(tmp_path / "none.json")
    for _ in range(count):
        db.add(_counterexample(43))
    entry = db.generate_cheatsheet_entry(43, 4512)
    assert entry["status"] == status
    assert entry["recommendation"].startswith(advice)


def test_red_flags_are_listed_in_a_fixed_order(cdb, tmp_path):
    """
    Scenario: The same report is generated twice
    Given records whose flags are stored in a set, whose order varies by run
    When an entry is generated
    Then the flags are sorted, so two reports can be compared
    """
    db = cdb.CounterexampleDatabase(tmp_path / "none.json")
    for _ in range(11):
        record = _counterexample(43)
        record.red_flags.clear()
        record.red_flags.update(FLAGS)
        db.add(record)
    entry = db.generate_cheatsheet_entry(43, 4512)
    assert entry["red_flags"] == sorted(FLAGS)
    assert entry["recommendation"].endswith(", ".join(sorted(FLAGS)))
    assert list(db.get_statistics()["red_flag_frequencies"]) == sorted(FLAGS)


def test_only_flags_of_most_records_are_reported(cdb, tmp_path):
    """Given a flag on exactly half of the records, When reported, Then it is left out."""
    db = cdb.CounterexampleDatabase(tmp_path / "none.json")
    for flags in ({"common", "rare"}, {"common"}):
        record = _counterexample(43)
        record.red_flags.clear()
        record.red_flags.update(flags)
        db.add(record)
    assert db.get_red_flags(43, 4512) == {"common"}
    assert db.get_red_flags(1, 2) == set()
