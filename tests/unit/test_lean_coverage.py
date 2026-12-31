"""Tests for the Lean proof coverage dashboard (issue #25).

Feature: Lean proof inventory scanner
    Walks the ``lean/`` tree, extracts ``theorem``/``def``/``example``
    declarations, and classifies each as a "proven implication" (tagged
    via a comment) versus scaffolding. Cross-referenced against the
    oracle's implication matrix to report coverage.

Acceptance criteria (from #25):
- Lean proof inventory generated.
- Coverage percentage reported.
- Gaps prioritized by competition relevance.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from lean_coverage import _format_report, compute_coverage, main, scan_lean_declarations


class TestLeanScanner:
    @pytest.mark.unit
    def test_scan_finds_theorems_in_lean_file(self, tmp_path: Path):
        lean_file = tmp_path / "Sample.lean"
        lean_file.write_text(
            "theorem implication_reflexivity (e : Equation) : implies e e := by\n"
            "  sorry\n"
            "def knownTrueImplications : List ImplicationEntry := []\n"
            "example : True := by trivial\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        kinds = sorted({d.kind for d in decls})
        assert "theorem" in kinds
        assert "def" in kinds
        assert "example" in kinds

    @pytest.mark.unit
    def test_scan_captures_name_for_named_declarations(self, tmp_path: Path):
        (tmp_path / "File.lean").write_text(
            "theorem my_thm : True := by trivial\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        names = [d.name for d in decls if d.kind == "theorem"]
        assert "my_thm" in names

    @pytest.mark.unit
    def test_flags_sorry_as_unfinished(self, tmp_path: Path):
        """Declarations containing ``sorry`` or ``admit`` count as unfinished."""
        (tmp_path / "Draft.lean").write_text(
            "theorem placeholder : True := by sorry\ntheorem finished : True := by trivial\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        by_name = {d.name: d for d in decls}
        assert by_name["placeholder"].unfinished is True
        assert by_name["finished"].unfinished is False

    @pytest.mark.unit
    def test_does_not_flag_sorry_in_line_comment(self, tmp_path: Path):
        """``-- sorry`` in a line comment must not mark a finished
        proof as unfinished. The previous regex matched the bare keyword
        anywhere in the declaration text, including inside comments."""
        (tmp_path / "Draft.lean").write_text(
            "theorem done : True := by trivial -- TODO: remove sorry\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        assert decls[0].name == "done"
        assert decls[0].unfinished is False

    @pytest.mark.unit
    def test_does_not_flag_admit_in_block_comment(self, tmp_path: Path):
        """``/- admit -/`` block comments must not trigger the
        unfinished flag. Lean block comments can nest, but for the dashboard
        a single-level strip is sufficient (matches conventional usage)."""
        (tmp_path / "Draft.lean").write_text(
            "theorem also_done : True := by trivial /- was admit; now proved -/\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        assert decls[0].name == "also_done"
        assert decls[0].unfinished is False

    @pytest.mark.unit
    def test_does_not_flag_sorry_in_string_literal(self, tmp_path: Path):
        """a string literal mentioning ``sorry`` must not count as
        a placeholder. Lean strings use double quotes; conservative strip
        before the placeholder scan."""
        (tmp_path / "Draft.lean").write_text(
            'theorem msg_done : True := by have _ := "say sorry"; trivial\n',
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        assert decls[0].name == "msg_done"
        assert decls[0].unfinished is False


class TestScannerCountsOnlyRealProofs:
    @pytest.mark.unit
    def test_commented_out_theorems_and_axioms_are_not_finished(self, tmp_path: Path):
        """One proof, two commented-out drafts and an axiom are 1 of 2, not 100%."""
        (tmp_path / "Mixed.lean").write_text(
            "theorem real : True := by trivial\n"
            "/-\ntheorem draft1 : False := by sorry\ntheorem draft2 : False := by sorry\n-/\n"
            "axiom cheat : False\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        assert [(d.name, d.unfinished) for d in decls] == [("real", False), ("cheat", True)]
        assert compute_coverage(decls).percentage == pytest.approx(50.0)

    @pytest.mark.unit
    def test_quote_character_does_not_hide_later_declarations(self, tmp_path: Path):
        (tmp_path / "Quote.lean").write_text(
            "def quote : Char := '\"'\ntheorem a : True := by trivial\ndef other : Char := '\"'\n",
            encoding="utf-8",
        )
        assert [d.name for d in scan_lean_declarations(tmp_path)] == ["quote", "a", "other"]


class TestExcludedFolders:
    @pytest.mark.unit
    def test_a_parent_folder_named_like_an_excluded_one_is_scanned(self, tmp_path: Path):
        """Only folders below the root count: a checkout may sit under ``build/``."""
        root = tmp_path / "build" / "proj"
        (root / ".lake").mkdir(parents=True)
        (root / "Mine.lean").write_text("theorem mine : True := trivial\n", encoding="utf-8")
        (root / ".lake" / "Dep.lean").write_text("theorem dep : True := trivial\n")
        assert [d.name for d in scan_lean_declarations(root)] == ["mine"]


class TestLeanScannerExtendedSyntax:
    """``_DECLARATION_RE`` previously required the keyword at line
    start, missing real-world Lean syntax: ``@[simp] theorem``, ``private``
    /``protected``/``noncomputable`` modifiers, ``instance``, ``structure``."""

    @pytest.mark.unit
    def test_finds_attribute_prefixed_theorem(self, tmp_path: Path):
        (tmp_path / "Attr.lean").write_text(
            "@[simp] theorem simp_lemma : True := by trivial\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        names = [d.name for d in decls]
        assert "simp_lemma" in names

    @pytest.mark.unit
    def test_finds_private_theorem(self, tmp_path: Path):
        (tmp_path / "Vis.lean").write_text(
            "private theorem hidden_thm : True := by trivial\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        names = [d.name for d in decls]
        assert "hidden_thm" in names

    @pytest.mark.unit
    def test_finds_noncomputable_def(self, tmp_path: Path):
        (tmp_path / "NC.lean").write_text(
            "noncomputable def some_def : Nat := 0\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        kinds = {(d.kind, d.name) for d in decls}
        assert ("def", "some_def") in kinds

    @pytest.mark.unit
    def test_finds_instance_declaration(self, tmp_path: Path):
        (tmp_path / "Inst.lean").write_text(
            "instance my_inst : Inhabited Nat := ⟨0⟩\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        kinds = {d.kind for d in decls}
        assert "instance" in kinds

    @pytest.mark.unit
    def test_finds_structure_declaration(self, tmp_path: Path):
        (tmp_path / "Struct.lean").write_text(
            "structure MyPair where\n  fst : Nat\n  snd : Nat\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        kinds = {d.kind for d in decls}
        assert "structure" in kinds


class TestCoverageReport:
    @pytest.mark.unit
    def test_coverage_percentage(self, tmp_path: Path):
        """With 3 finished theorems and 1 unfinished, coverage is 75%."""
        (tmp_path / "File.lean").write_text(
            "theorem a : True := by trivial\n"
            "theorem b : True := by trivial\n"
            "theorem c : True := by trivial\n"
            "theorem d : True := by sorry\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        coverage = compute_coverage(decls)
        assert coverage.total == 4
        assert coverage.finished == 3
        assert coverage.percentage == pytest.approx(75.0)

    @pytest.mark.unit
    def test_coverage_zero_theorems(self, tmp_path: Path):
        """No theorems → 0% (no division by zero)."""
        (tmp_path / "Empty.lean").write_text("-- just comments\n", encoding="utf-8")
        decls = scan_lean_declarations(tmp_path)
        coverage = compute_coverage(decls)
        assert coverage.total == 0
        assert coverage.percentage == 0.0


class TestScannerExcludesVendorDirs:
    """Files under an excluded directory are skipped.

    The default exclusion set contains ``.lake``, ``lake-packages`` and
    ``build``. A .lean file inside one of those dirs must be skipped so
    the dashboard reflects project-local proofs rather than Mathlib's
    100K theorems.
    """

    @pytest.mark.unit
    def test_files_inside_lake_dir_are_skipped(self, tmp_path: Path):
        # Project-local file: counted.
        (tmp_path / "Project.lean").write_text(
            "theorem project_thm : True := by trivial\n", encoding="utf-8"
        )
        # Vendored file inside .lake: skipped by default exclusion set.
        vendor = tmp_path / ".lake" / "packages" / "mathlib"
        vendor.mkdir(parents=True)
        (vendor / "Vendor.lean").write_text(
            "theorem vendor_thm : True := by trivial\n", encoding="utf-8"
        )
        decls = scan_lean_declarations(tmp_path)
        names = [d.name for d in decls]
        assert "project_thm" in names
        assert "vendor_thm" not in names

    @pytest.mark.unit
    def test_explicit_empty_exclusion_set_includes_vendored_files(self, tmp_path: Path):
        # Override default with empty set → everything counts.
        vendor = tmp_path / ".lake"
        vendor.mkdir()
        (vendor / "Vendor.lean").write_text(
            "theorem vendor_thm : True := by trivial\n", encoding="utf-8"
        )
        decls = scan_lean_declarations(tmp_path, exclude_dirs=frozenset())
        names = [d.name for d in decls]
        assert "vendor_thm" in names


class TestFormatReportAndMain:
    """Coverage: ``_format_report`` and the ``main`` CLI.

    The dashboard's human-readable output and argparse harness round
    out the module to ~95% coverage.
    """

    @pytest.mark.unit
    def test_format_report_includes_summary_and_unfinished_listing(self, tmp_path: Path, capsys):
        (tmp_path / "Mixed.lean").write_text(
            "theorem done : True := by trivial\n"
            "theorem todo : True := by sorry\n"
            "def helper : Nat := 0\n",
            encoding="utf-8",
        )
        decls = scan_lean_declarations(tmp_path)
        report = _format_report(compute_coverage(decls), decls)
        assert "Lean 4 Proof Coverage" in report
        assert "Total declarations: 3" in report
        # Unfinished listing only appears when at least one declaration
        # is unfinished.
        assert "Unfinished declarations" in report
        assert "todo" in report

    @pytest.mark.unit
    def test_format_report_omits_unfinished_section_when_all_done(self, tmp_path: Path):
        (tmp_path / "Done.lean").write_text("theorem done : True := by trivial\n", encoding="utf-8")
        decls = scan_lean_declarations(tmp_path)
        report = _format_report(compute_coverage(decls), decls)
        assert "Unfinished declarations" not in report

    @pytest.mark.unit
    def test_main_exits_2_when_path_missing(self, tmp_path: Path, capsys):
        missing = tmp_path / "no-such-dir"
        rc = main([str(missing)])
        assert rc == 2
        captured = capsys.readouterr()
        assert "No such directory" in captured.out

    @pytest.mark.unit
    def test_main_returns_zero_on_existing_path(self, tmp_path: Path, capsys):
        (tmp_path / "Sample.lean").write_text(
            "theorem sample : True := by trivial\n", encoding="utf-8"
        )
        rc = main([str(tmp_path)])
        assert rc == 0
        captured = capsys.readouterr()
        assert "Lean 4 Proof Coverage" in captured.out


class TestScannerSkipsUnreadableFiles:
    """Feature: log+skip on bad files instead of crashing (#61).

    A coverage *dashboard* should keep going when one file has a non-UTF-8
    byte or unreadable permissions; the previous behaviour aborted the
    entire scan and reported nothing.
    """

    @pytest.mark.unit
    def test_non_utf8_file_is_skipped_with_warning(self, tmp_path: Path, caplog):
        good = tmp_path / "Good.lean"
        good.write_text("theorem ok : True := by trivial\n", encoding="utf-8")
        bad = tmp_path / "Bad.lean"
        # Latin-1 byte 0xFF is invalid UTF-8 (continuation without start).
        bad.write_bytes(b"theorem broken : True := by trivial\n\xff\xfe garbage\n")
        with caplog.at_level("WARNING", logger="lean_coverage"):
            decls = scan_lean_declarations(tmp_path)
        names = [d.name for d in decls]
        assert "ok" in names
        assert "broken" not in names
        assert any("Bad.lean" in record.message for record in caplog.records)

    @pytest.mark.unit
    def test_unreadable_file_is_skipped_with_warning(self, tmp_path: Path, caplog):
        good = tmp_path / "Visible.lean"
        good.write_text("theorem visible : True := by trivial\n", encoding="utf-8")
        forbidden = tmp_path / "NoRead.lean"
        forbidden.write_text("theorem hidden : True := by trivial\n", encoding="utf-8")
        # Strip read permission. On filesystems where chmod is a no-op
        # (e.g. some Windows mounts) this assertion is meaningless, so we
        # bail to keep CI green there.
        forbidden.chmod(0o000)
        try:
            if os.access(forbidden, os.R_OK):
                pytest.skip("filesystem ignores chmod; cannot reproduce permission denial")
            with caplog.at_level("WARNING", logger="lean_coverage"):
                decls = scan_lean_declarations(tmp_path)
            names = [d.name for d in decls]
            assert "visible" in names
            assert "hidden" not in names
            assert any("NoRead.lean" in record.message for record in caplog.records)
        finally:
            forbidden.chmod(0o600)  # restore so tmp_path cleanup succeeds
