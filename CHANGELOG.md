# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

## [0.3.0] - 2026-12-30

Version 0.2.2 was never released, and its changes are included here.

**Before you upgrade from 0.2.1:**

- Replace `lean_bridge.counterexample_to_lean` with
  `counterexample_to_lean_theorem`
- Remove `--cheatsheet` from calls to `competition_sim.py`
- Add `--backend api` to keep `llm_evaluator` on `ANTHROPIC_API_KEY`
- Use `make harness` in place of `make validate-cheatsheet` and
  `make validate-v2`. `make generate-data` and `make parse-data` are gone
- Install `pandas`, `networkx`, `openai` or Jupyter yourself if your own
  scripts relied on this project to bring them in
- Change code that uses anything listed under Removed below

### Added
- SHA-256 checksum verification test coverage for ImplicationOracle:
  matching/uppercase digest, mismatched-with-remediation, sidecar
  auto-detection, kwarg-overrides-sidecar, and no-digest paths (#48)
- Magma validation error-path tests: zero/negative size, wrong row count,
  short/long row, negative/out-of-range cells, non-contiguous carrier,
  missing operation entries (#49)
- caplog-backed assertions for debug logging in `DecisionProcedure.predict`
  and warning emission for `EvalCache` version-mismatch, corrupt-file,
  and missing-entries paths (#50)
- `competition_sim.main()` integration test verifying JSON schema and
  seeded reproducibility, plus `check_accuracy_gate.run_harness`
  subprocess and `SystemExit`-on-nonzero coverage (#51)
- `lean_bridge.counterexample_to_lean_theorem`: emits real Lean 4
  theorems `¬ (H_prop → T_prop) := by decide` over the synthesised
  `op_<name>` on `Fin n`. The negation-of-implication form makes the
  proposition decidable on the finite carrier; ten sample counter-
  examples are checked against `lean` by the `cross_language` tests,
  and the CI job fails if `lean` is missing (#64)
- Phase 6 rewrite observability: each rewrite reports whether it ended
  in a normal form, a cycle or an exhausted budget. Budget exhaustion is
  logged at DEBUG so practitioners can identify implications
  discoverable by raising the step limit (#60)
- Pattern matching restores its bindings on failure, so a partial match
  cannot leak into sibling sub-matches (#60)
- `src/completion.py`: a prover based on equational completion, used as
  phase `P5d-completion`. Without any labels from the matrix, agreement
  rises from about 81.0% to 99.98% of all pairs, with no false TRUE (#79)
- MIT license. The bundled equation list keeps its Apache-2.0 license
- `make` targets for commands that had none: `evaluate-matrix`,
  `evaluate-problems`, `evaluate-llm`, `analyze-errors`,
  `find-counterexamples` and `lean-coverage`. A test keeps the Makefile, its
  help and the docs in step
- `src/proof_cache.py`: the prover's result is stored in the user's cache
  directory, so only the first run waits for it. The file is replaced
  when it is damaged or when the laws or the prover change
- `src/cayley.py`: one validator for Cayley tables, shared by
  `CounterexampleMagma`, `Magma` and the Lean bridge. Ragged, empty,
  out-of-range and non-integer tables are rejected everywhere
- Soundness tests in the default suite: for a set of laws that
  reaches every phase, each TRUE is checked against all size-2 magmas
  and each FALSE witness is evaluated
- ETPEquations loader aggregates every parse failure into a single
  `ExceptionGroup` instead of aborting on the first error; users with
  five typos see five errors in one shot rather than re-running five
  times (#61)
- `lean_coverage.scan_lean_declarations` log+skips on
  `UnicodeDecodeError`/`PermissionError`/`OSError` so a single bad
  file no longer crashes the whole dashboard (#61)
- Hypothesis soundness test over generated equations: every TRUE
  verdict from `analyze_implication` is checked in all size-2 magmas
  and a generated size-3 magma, every FALSE verdict must carry a
  witness that satisfies H and refutes T, and generated substitution
  instances of H must come out TRUE (#59)
- Term parser-error coverage: unbalanced parens, bare leading
  operator, trailing operator, and manual-construction OP/VAR
  invariant violations (#59)
- Mock-patched `Equation.holds_in` call counter, so evaluating an
  equation twice in the same magma fails an assertion rather than just
  slowing the corpus (#59)

### Changed
- `llm_evaluator` uses Claude Opus 5.6 by default, because the old default
  model was retired. It runs on the Claude account that Claude Code is signed
  in to, so no API key is needed. **To keep using `ANTHROPIC_API_KEY`, add
  `--backend api`** (`backend="api"` in Python). Cached answers from before
  are not reused
- Replies that are cut off or refused no longer count as answers, and the
  reply limit rose from 1,024 to 16,000 tokens to leave room for thinking
- All dependencies updated. Minimum versions now match what is tested,
  because `pip` ignores `uv.lock`. New majors: `anthropic` 2, `mypy` 2, PyO3 0.30, Lean and mathlib 4.37.1, and v7 of the checkout and
  setup-python actions. Rust 1.88 or newer is needed to run the Rust tests
- CI installs the `llm` extra for the Python tests, so the error handling
  of `llm_evaluator` is checked against the real SDK
- `evaluate_with_llm` raises `OSError` instead of calling `sys.exit`
  when the SDK or `ANTHROPIC_API_KEY` is missing;
  the CLI `main()` translates the exception to a process exit so
  the script behaviour is unchanged (#51)
- `parse_verdict` emits `logger.warning` when a `VERDICT:` line is
  present but unparseable, distinguishing LLM-compliance failures from
  the legitimate "no verdict line at all" case (#52)
- `Magma`, `AnalysisResult`, and `CounterexampleMagma` are now
  `frozen=True`; Cayley tables and properties are stored as nested
  tuples. `m.operation[0][0] = 99` (the silent-corruption case) raises
  `TypeError` instead of producing an invalid magma. `__post_init__`
  accepts list-of-list inputs for back-compat (#55, #58)
- `Term.__post_init__` validates the OP/VAR invariant at construction.
  An OP node without both children or with a name, a VAR node without a
  name or with children, and an unknown node type now raise
  `ValueError` immediately (#58)
- `Equation` remembers the small magmas it holds in, instead of an
  unbounded `functools.cache` keyed by the equation. The memory is
  released with the equation, and lookups no longer hash its terms (#58)
- CI runs the same `make` targets as a local checkout, tests `make setup`
  and all pre-commit hooks, and checks the Lean proofs and TLA+
  specification when they change. Jobs have a time limit and read-only access
- Changing `rust/Cargo.toml` runs the Rust tests in the pre-commit hook
- `make` targets no longer overwrite committed files: `competition-sim`
  and `evaluate-llm` write to `build/`. `install-rust` works
  without an activated virtual environment, `test-quick` leaves out the slow
  tests, `demo-cheatsheet` runs the real compliance check. `evaluate-baseline` is gone, because the script it ran
  was deleted earlier
- `competition_evaluator` scores the full matrix on all cores, in about two
  minutes on 16 cores. It skips a problem file that holds something else, such
  as a saved login error, and says so
- The `slow` accuracy tests check the scorer behind `make evaluate-matrix`,
  and take minutes instead of hours
- `PredictionResult.phase` is validated against the known phases in
  `__post_init__`. A typo like
  `"P6-defualt"` fails fast at construction time rather than slipping
  through string-literal comparisons (#53)
- `ImplicationOracle._VALID_VALUES` annotated `Final` and derived from
  a single `_ENCODING` source-of-truth shared with `decode_truth` (#53)
- `Magma.from_dict_operation` accepts `carrier=None` and infers size
  from the dict keys; the parameter was previously redundant because
  `range(size)` was the only legal value (#55)
- The analyzer returns TRUE only with a proof and FALSE only with a
  witness magma (or, for `x = x`, the free magma). Everything else is
  UNKNOWN. `DecisionProcedure` still defaults UNKNOWN to FALSE
- `Equation` is frozen, and `DecisionProcedure.collapse_ids` is a
  `frozenset`
- `DecisionProcedure.predict` raises `KeyError` for an unknown equation
  id
- `ImplicationOracle` groups equations by the truth of their
  implications, not by whether each entry is proven or conjectured,
  which gives 1,415 classes. Malformed matrix files are rejected with
  the row and column of the bad value
- Wrong rules in `cheatsheet/final.txt` and `competition-v1.txt` are
  corrected against the full matrix. LLM scores measured on earlier
  text have not been re-measured

- `Magma.to_tla` (Python and Rust) emits a TLA+ function that TLC can
  read; a module that embeds it must `EXTENDS TLC`
- `formal_validation.py` counts a claim as verified only when a named
  theorem or a TLC check backs it: 1 of 6 for Lean and 2 of 6 for TLA+.
  It used to report 7 and 4 of 13, and gave the rest a made-up confidence

- `check_accuracy_gate.py` also scores a seeded sample of the matrix,
  without giving the procedure any labels from the matrix, and
  both numbers must reach the threshold. New options `--sample`,
  `--seed`, `--equations` and `--matrix`; it exits 1 below the threshold
  and 2 when something cannot be measured
- The LLM evaluator's cache key includes the model and the prompt, so
  caches written by earlier versions are ignored. Results report
  `api_errors`, `unparseable` and `attempted`, and a run that scores
  nothing exits 1
- `parse_verdict` accepts markdown around the keyword, uses the last
  `VERDICT:` line, and rejects values such as `NOT TRUE`
- `generate_lean_proofs.py` writes complete proofs to
  `Counterexamples.lean` for false implications with a finite witness, and
  counts the pairs it cannot prove. It no longer writes `sorry` stubs, which
  Lean could not compile, and `--sample` is not cut to 2,450 pairs
- `cheatsheet_harness` and `llm_evaluator` share one prompt
- `counterexample_db` calls an implication with a counterexample `refuted`. It
  used to say `sometimes_false`, `likely_false` or `very_likely_false`,
  depending on how many it had, but one is a disproof
- `download_etp_data.py` validates files before moving them into place,
  writes the `.sha256` sidecar and accepts `--force`
- `make tla-check` runs `Size2Check`, the only module TLC can execute

### Removed
- Analyzer Phases 1d, 2 and 7. Each could return a verdict without a
  proof or a witness, and some of those verdicts were wrong. Phase 3 now
  covers the sound part of Phase 7, the side swap
- `lean_bridge.counterexample_to_lean`; use
  `counterexample_to_lean_theorem`
- `data/equations.txt`, a copy of `research/data/etp/equations.txt`
- The `--cheatsheet` option of `competition_sim.py`, which had no effect.
  The new `--no-oracle-labels` measures accuracy without the answer key
- The unused `compute_accuracy_metrics` and `find_property_correlations`
- The unused `timeout_seconds` and `progress_callback` parameters of the
  counterexample generator
- The synthetic data that stood in for the competition's before the real laws
  were available: `research/data/original/`, `src/parsers.py`,
  `generate_synthetic_data.py`, and `Property`, `Equation`, `Problem` and
  `AlgebraicEquation` in `data_models`
- `validate_cheatsheet.py` and `validate_v2.py`, which checked an older
  cheatsheet; `make harness` checks the current one
- `--mode compare` of `competition_evaluator`, `compare_versions`,
  `ComparisonReport`, `evaluate_full_matrix` and `evaluate_by_category`. The
  decision procedure does not read the cheatsheet, so every version scored
  the same
- The training-set options of `cheatsheet_harness`
- `get_counterexample` in `tla_bridge` and its fixed table of examples
- Code that only the tests used. The magma searches, `explore_magmas.py` and
  `search_counterexample` in `tla_bridge`, are now part of
  `tests/test_magma_generation.py`. These are gone:
  - `DecisionProcedure.evaluate` and `ImplicationOracle.accuracy_of`; use
    `make evaluate-matrix`, or
    `CompetitionEvaluator.evaluate_matrix_with_categories` in Python. Running
    `src/decision_procedure.py` directly no longer prints a score
  - `implies`, `classify`, `get_equation` and `equation_info` of `ETPDataset`;
    use its `oracle` and `equations`
  - `query_raw`, `stats`, `col_true_count` and `equivalence_classes` of
    `ImplicationOracle`
  - `parse_term`, `Term.size`, `total_ops` of both `Equation` classes,
    `max_depth` and `substitute` of the one in `equation_analyzer`, and
    `Magma.to_dict_operation`
  - `evaluate_equation` and `to_python_magma` in `tla_bridge`
- The `max_problems` parameter of `evaluate_with_llm`, which repeated the
  number of problems already chosen. `cache` moves up one place, so pass it by
  name
- TLA+ modules that TLC could not check, and the Lean file `Implication.lean`,
  which held no proofs
- The dependencies `pandas`, `networkx` and `openai`, the `notebook` extra and
  `.env.example`: no code used them

### Fixed
- `analyze_implication` and `ETPEquations` use the same rule for laws that force
  a single element. The second one found only 2 of the 816 laws this rule
  covers. No verdict changes
- `lean_coverage` skips `.lake` by its place inside the project, so a checkout
  below a folder of that name is no longer reported as empty
- `tokenize_equation` raises `ValueError` with the position of an
  unrecognised character, and reads `x1` as one variable. Previously
  both `"x * y"` and `"x1 * y"` produced `["x","*","y"]` (#54)
- `wilson_ci` validates `0 <= successes <= total` and rejects `total=0`
  with non-zero successes; previously clamp-masked into a meaningless
  interval, hiding caller bugs like accuracy passed as a float instead
  of a count (#54)
- Phase 6 `_phase6_rewrite` continues past unsound orientations (RHS
  introduces fresh variables) — the existing `_rule_is_sound` guard is
  now exercised by an integration test that constructs `H = x*x = x*y`
  where one orientation is unsound (#60)
- Phase 8 reason changed from `"Inconclusive - default FALSE"` (which
  contradicted the `UNKNOWN` verdict) to `"Inconclusive — no rule
  fired"`. The default-FALSE policy belongs to `DecisionProcedure`,
  not the analyzer (#62)
- Phase 6 looks for any term common to both rewrite trails instead of
  comparing end points, so rules that cycle can still prove an
  implication
- `src/__init__.py` reported version 0.1.0
- The pre-commit test hooks could never fail, because `tail` replaced
  the exit status of the tests. The AI-attribution hook is now installed
  as a `commit-msg` hook and reads the message being written; run
  `make pre-commit-install` again to get it
- An LLM evaluation run survives server errors and keeps the replies it
  already paid for
- Problem files with a missing id or a non-boolean answer are rejected;
  the string `"FALSE"` used to count as true
- `setup_tla_tools.sh` installs to the right directory and exits 1 when
  the jar does not verify
- `lean_coverage` ignores commented-out theorems and counts an `axiom` as
  unfinished
- The Rust term parser returns an error for deeply nested terms or too
  many variables instead of aborting the process
- `counterexample_db` raises on an unreadable record and saves
  atomically. Before, it dropped the rest of the file and reported those
  implications as always true
- `check_property` in `tla_bridge` raises when it cannot reach a verdict
  instead of returning one
- `generate_lean_proofs` proves that `x = x` does not imply a law, where it
  wrote a `sorry` stub. `analyze_implication` now returns the counterexample
  for these pairs
- `counterexample_db` exits 2 on a wrong command line; it printed a message
  and exited 0. Red flags are listed in alphabetical order, so two reports
  can be compared
- `run_tla_checks` reports a missing config file as an error instead of
  checking the module without its properties, and exits 1 when no module
  passed
- `cheatsheet_harness --json` works without naming a cheatsheet; `--json` was
  read as its path and the check failed. A misspelt angle or option exits 2
- `formal_validation` no longer divides by zero when it finds no claims

### Refactored
- Each Rust property check exists once; the `Magma` methods repeated the loops
- `_detect_determined_operation` collapses four absorption branches via
  a canonical `(var_side, op_side)` ordering, which drops ~30 lines of
  duplicated AST-shape checks down to one shared shape match.
  `is_collapse_structural` uses the same canonicalisation for its two
  var-vs-op mirror branches (#63)
- `_rewrite_once` uses `term._lr()` for OP-children access instead of
  manual `term.left`/`term.right` + `is not None` guards; consistent
  with the rest of the module (#63)
- `compute_coverage` uses `collections.Counter` directly for the kind
  tally; `lean_bridge` joins arms via a generator expression instead
  of building a temporary list (#63)

### Test
- Tightened phase assertions in `test_decision_procedure.py`: three
  tests using OR-over-multiple-phase patterns (e.g. `"P5c" in
  result.phase or "P6" in result.phase`) replaced with exact phase
  string assertions. A revert of the P5bc-structural dispatch would
  have silently passed under the previous loose form (#56)
- Coverage of `src/` is 95%, and 96% of lines and 93% of branches with the
  scripts included. Tests now run the command lines of `demo`,
  `analyze_errors`, `generate_lean_proofs`, `counterexample_generator`,
  `counterexample_db`, `run_tla_checks` and both validation experiments
- Lean checks a generated proof file in CI. That test was marked `slow`, and
  CI leaves slow tests out

### Documentation
- The Lean and TLA+ docs describe what is really checked: one TLA+
  specification, and the theorems in `lean/`. They quoted code that did
  not exist, coverage figures and red-flag percentages with no source
- `lean/README.md` explains the modules and how to check the proofs
- The README is an introduction and an index. The details moved to
  `docs/decision-procedure.md` and `docs/development.md`
- The planning documents from March 2026 are marked as historical and moved
  to `docs/archive/`, and their wrong file names and matrix statistics are
  corrected. Git ignores new files in that folder
- The Claude commands measure accuracy instead of quoting old figures, and
  get the implication matrix with `make download-etp`
- The `match_pattern` docstring names non-linearity in the pattern as
  the property that enables `x*x → x` rules (#62)
- `test_phase6_rewrite` docstring is now unambiguous about which
  orientation closes the proof (RHS→LHS yields `x*x → x`) (#62)
- `_size_2_satisfactions` docstring notes the cache is per-process
  only. Cold-start runs pay the full per-equation cost (#62)

## [0.2.1] - 2026-04-23

### Added
- Phase 6 rewrite analysis: orient H as a rewrite rule and reduce T (#28)
- Phase 7 structural heuristics: side-swap identity, depth divergence,
  operator-count bounds (#35)
- Python → Lean 4 counterexample bridge: emit `example` blocks witnessing
  FALSE implications via finite magmas (`src/lean_bridge.py`, #32)
- Lean 4 proof coverage dashboard: scan `.lean` declarations and report
  `sorry`/`admit` placeholder rate (`src/lean_coverage.py`, #25)
- Canonical `Term` AST in `src/term.py` — single source of truth for the
  parser that previously lived in `equation_analyzer.py` and
  `etp_equations.py` (#27)
- Phase-ordering invariant tests and coverage-fill tests for `term.py`

### Changed
- `equation_analyzer.py` and `etp_equations.py` now re-export
  `Term`/`NodeType`/`var`/`op` from `src/term.py` rather than defining
  their own (#27)

### Performance
- Phase 4b caches size-2 satisfaction per equation (#34), avoiding
  repeated enumeration of the same magma set across equation pairs

## [0.2.0] - 2026-04-21

### Added
- Phase 5 TLA+ bridge tests and expanded equation_analyzer coverage (580+ tests, 100% coverage)
- Feature-review backlog items (#22, #23, #24, #30, #31, #33): structural classification improvements
- Cheatsheet size increased to 10,230 / 10,240 bytes

### Changed
- Tier-3 code refinement across 6 quality dimensions (15 findings resolved)
- Tier-3 codebase cleanup: dead code removal, archive pruning, lazy-refactor fixes
- Refactored decision procedure based on PR #42 and #36 review findings

### Fixed
- Post-merge bugs from decision procedure PR (#44, #45, #46)
- CI: download implications.csv from ETP graph.json
- `Literal` type for `classify_structural` return annotation

## [0.1.1] - 2026-04-01

### Added
- Decision procedure implementation: 9 phases (P0–P6 + structural), 98.01% accuracy
- Issues #11–#21: decision procedure features and fixes
- LLM evaluator and Claude Code commands

### Changed
- README updated with accuracy metrics and competition context
- Rust extension (magma_core) built via maturin for CI compatibility

## [0.1.0] - 2026-03-01

### Added
- Initial MVP: equational theories cheatsheet with formal verification
- Python test suite, evaluation harness, competition cheatsheet
- Lean 4 proofs, TLA+ specs, Rust PyO3 extension (magma_core)
