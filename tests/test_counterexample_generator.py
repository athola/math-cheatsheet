"""Tests for the exhaustive search for small counterexample magmas."""

import pytest

from src.counterexample_generator import (
    CounterexampleFinder,
    MagmaGenerator,
    main,
)
from src.equation_analyzer import parse_equation


class TestMagmaGenerator:
    """
    Feature: Generate all magma tables of a given size.

    As a counterexample searcher
    I want to enumerate all possible magma operations
    So that I can exhaustively search for counterexamples.
    """

    @pytest.mark.unit
    def test_size_1_generates_1_magma(self):
        """
        Scenario: Size 1 has exactly 1 magma
        Given size = 1
        When I generate all magmas
        Then I get exactly 1 table: [[0]]
        """
        tables = MagmaGenerator.generate_all(1)
        assert len(tables) == 1
        assert tables[0] == [[0]]

    @pytest.mark.unit
    def test_size_2_generates_16_magmas(self):
        """
        Scenario: Size 2 has exactly 16 magmas (2^4)
        Given size = 2
        When I generate all magmas
        Then I get exactly 16 distinct tables
        """
        tables = MagmaGenerator.generate_all(2)
        assert len(tables) == 16
        # All tables should be distinct
        table_tuples = [tuple(tuple(row) for row in t) for t in tables]
        assert len(set(table_tuples)) == 16

    @pytest.mark.unit
    def test_size_2_tables_are_valid(self):
        """
        Scenario: All size-2 tables contain only valid elements {0, 1}
        Given all size-2 magma tables
        When I check each entry
        Then every entry is in {0, 1}
        """
        tables = MagmaGenerator.generate_all(2)
        for table in tables:
            assert len(table) == 2
            for row in table:
                assert len(row) == 2
                for val in row:
                    assert val in {0, 1}

    @pytest.mark.unit
    def test_size_3_generates_19683_magmas(self):
        """
        Scenario: Size 3 has exactly 3^9 = 19683 magmas
        Given size = 3
        When I generate all magmas
        Then I get exactly 19683 tables
        """
        tables = MagmaGenerator.generate_all(3)
        assert len(tables) == 19683

    @pytest.mark.unit
    def test_size_2_includes_known_magmas(self):
        """
        Scenario: Generated size-2 tables include canonical magmas
        Given the left projection magma [[0,0],[1,1]]
        When I generate all size-2 magmas
        Then LP is among them
        """
        tables = MagmaGenerator.generate_all(2)
        lp = [[0, 0], [1, 1]]
        rp = [[0, 1], [0, 1]]
        c0 = [[0, 0], [0, 0]]
        xor = [[0, 1], [1, 0]]
        assert lp in tables
        assert rp in tables
        assert c0 in tables
        assert xor in tables

    @pytest.mark.unit
    def test_invalid_size_raises(self):
        """Size must be 1 to 3: size 4 has over four billion tables."""
        with pytest.raises(ValueError):
            MagmaGenerator.generate_all(0)
        with pytest.raises(ValueError):
            MagmaGenerator.generate_all(-1)
        with pytest.raises(ValueError, match="Max safe size is 3"):
            MagmaGenerator.generate_all(4)


class TestCounterexampleFinder:
    """
    Feature: Find counterexample magmas for FALSE implications.

    As a decision procedure
    I want to find magmas where H holds but T does not
    So that I can prove implications are FALSE.
    """

    @pytest.mark.unit
    def test_assoc_does_not_imply_comm(self):
        """
        Scenario: Associativity does NOT imply commutativity
        Given H = associativity, T = commutativity
        When I search for a counterexample up to size 2
        Then I find a magma where assoc holds but comm fails
        """
        h = parse_equation("x * (y * z) = (x * y) * z")
        t = parse_equation("x * y = y * x")
        finder = CounterexampleFinder()
        result = finder.find_counterexample(h, t, max_size=2)
        assert result is not None
        assert result.size == 2
        # Verify the counterexample is correct
        assert h.holds_in(result.table, result.size)
        assert not t.holds_in(result.table, result.size)

    @pytest.mark.unit
    def test_comm_does_not_imply_assoc(self):
        """
        Scenario: Commutativity does NOT imply associativity
        Given H = commutativity, T = associativity
        When I search for a counterexample up to size 2
        Then I find a counterexample
        """
        h = parse_equation("x * y = y * x")
        t = parse_equation("x * (y * z) = (x * y) * z")
        finder = CounterexampleFinder()
        result = finder.find_counterexample(h, t, max_size=2)
        assert result is not None
        assert h.holds_in(result.table, result.size)
        assert not t.holds_in(result.table, result.size)

    @pytest.mark.unit
    def test_assoc_does_not_imply_idempotent(self):
        """
        Scenario: Associativity does NOT imply idempotency
        Given H = associativity, T = x*x=x
        When I search for a counterexample
        Then I find one (e.g., constant-zero magma)
        """
        h = parse_equation("x * (y * z) = (x * y) * z")
        t = parse_equation("x * x = x")
        finder = CounterexampleFinder()
        result = finder.find_counterexample(h, t, max_size=2)
        assert result is not None
        assert h.holds_in(result.table, result.size)
        assert not t.holds_in(result.table, result.size)

    @pytest.mark.unit
    def test_identical_equations_no_counterexample(self):
        """
        Scenario: An equation implies itself (no counterexample)
        Given H = T = commutativity
        When I search for a counterexample
        Then None is returned
        """
        h = parse_equation("x * y = y * x")
        t = parse_equation("x * y = y * x")
        finder = CounterexampleFinder()
        result = finder.find_counterexample(h, t, max_size=2)
        assert result is None

    @pytest.mark.unit
    def test_collapse_implies_everything(self):
        """
        Scenario: Collapse law x=y implies any equation
        Given H = x=y (forces |M|=1)
        When searching for counterexample to H => T for any T
        Then None is returned (no counterexample exists at any size)
        """
        h = parse_equation("x = y")
        t = parse_equation("x * y = y * x")
        finder = CounterexampleFinder()
        result = finder.find_counterexample(h, t, max_size=2)
        assert result is None

    @pytest.mark.unit
    def test_counterexample_has_correct_name(self):
        """
        Scenario: Counterexample magma has a descriptive name
        Given a found counterexample
        Then it has a non-empty name with size info
        """
        h = parse_equation("x * (y * z) = (x * y) * z")
        t = parse_equation("x * y = y * x")
        finder = CounterexampleFinder()
        result = finder.find_counterexample(h, t, max_size=2)
        assert result is not None
        assert result.name.startswith("size-2 magma #")

    @pytest.mark.unit
    def test_finds_at_smallest_size(self):
        """
        Scenario: Finder returns counterexample from the smallest size
        Given a FALSE implication with size-2 counterexample
        When I search up to size 3
        Then the found counterexample is size 2 (earliest found)
        """
        h = parse_equation("x * (y * z) = (x * y) * z")
        t = parse_equation("x * y = y * x")
        finder = CounterexampleFinder()
        result = finder.find_counterexample(h, t, max_size=3)
        assert result is not None
        assert result.size == 2  # Found at smallest possible size


def test_every_size_up_to_the_maximum_is_searched(monkeypatch):
    """Given a true implication, When searched up to 3, Then sizes 2 and 3 are tried."""
    sizes = []

    def generate_all(size):
        sizes.append(size)
        return []

    monkeypatch.setattr(MagmaGenerator, "generate_all", staticmethod(generate_all))
    law = parse_equation("x * y = y * x")
    assert CounterexampleFinder().find_counterexample(law, law, max_size=3) is None
    assert sizes == [2, 3]


@pytest.mark.parametrize(("size", "found", "total"), [(1, 0, 1), (2, 4, 16)])
def test_command_line_reports_each_classic_pair(monkeypatch, capsys, size, found, total):
    """
    Scenario: Search for the four classic counterexamples
    Given a maximum size
    When the script runs
    Then size 1 finds none of them and size 2 finds all four
    """
    monkeypatch.setattr("sys.argv", ["counterexample_generator.py", "--size", str(size)])
    assert main() == 0
    out = capsys.readouterr().out
    assert out.count("FOUND size-2 magma") == found
    assert out.count("no counterexample found (up to size 1)") == 4 - found
    assert f"Total size-{size} magmas: {total}\n" in out
