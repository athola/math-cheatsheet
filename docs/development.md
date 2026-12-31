# Development

Commands, layout and CI for contributors. Run `make setup` first, as in the
[README](../README.md#quick-start). `make help` lists every target.

Python is enough for `make test`. Rust 1.88 or newer, Lean (installed with
`elan`) and Java 17 or newer are needed only for their own checks. To build the
Rust extension into `venv/`, run `make install-rust`.

## Project Structure

```
math-cheatsheet/
├── src/                  # Python core
│   ├── decision_procedure.py  # Multi-phase implication predictor
│   ├── term.py                # Canonical Term AST + parser
│   ├── cayley.py              # Shared Cayley table validation
│   ├── completion.py          # Completion prover, chains laws into proofs
│   ├── proof_cache.py         # Stores the prover's result between runs
│   ├── equation_analyzer.py   # Structural analysis + counterexamples
│   ├── etp_equations.py       # ETP dataset catalog (4,694 equations)
│   ├── implication_oracle.py  # 22M ground-truth matrix
│   ├── competition_evaluator.py # Batch scoring + category breakdown
│   ├── counterexample_generator.py # Exhaustive magma search
│   ├── lean_bridge.py         # Python → Lean 4 counterexample emitter
│   ├── lean_coverage.py       # Lean proof coverage dashboard
│   ├── llm_evaluator.py       # Claude reads the cheatsheet (with caching)
│   ├── claude_account.py      # Runs it on the signed-in Claude account
│   └── cheatsheet_harness.py  # 5-angle validation
├── rust/                 # Rust PyO3 extension (magma_core)
├── lean/                 # Lean 4 formal proofs
├── tla/                  # TLA+ specs and Python bridge
├── tests/                # pytest suite
├── cheatsheet/           # Cheatsheet versions (v1 → final, competition)
├── scripts/              # CLI utilities, TLA+ automation, Lean theorem generator
├── docs/                 # Reference pages; archive/ holds planning records
├── experiments/          # Formal coverage of the first cheatsheet, old results
├── research/             # Domain research notes + ETP dataset
└── Makefile              # Build, test, and validate targets
```

## Testing

```bash
make test                 # full Python suite, including the slow tests
make test-quick           # fast tests only, stops at the first failure
make test-property        # property-based tests (Hypothesis)
make test-cross-language  # Python, Rust and Lean agree
make test-rust            # Rust proptest invariants
make test-invariants      # all invariant tests combined
```

## Quality Gates

```bash
make lint                 # ruff linting
make typecheck            # mypy type checking
make format               # auto-format with ruff
make check                # lint + typecheck + test + rust
```

## Analysis Tools

```bash
make evaluate-matrix       # score all 22M pairs by phase and category
make evaluate-problems     # score the competition problem files
make evaluate-llm          # ask Claude 10 questions, on your Claude plan
make analyze-errors        # group errors by pattern on 5,000 pairs
make competition-sim       # score 50 random pairs
make accuracy-gate         # fail if accuracy is below 98%
make find-counterexamples  # exhaustive magma counterexample search
make lean-coverage         # Lean declarations with unfinished proofs
make tla-check             # run TLC on the size-2 magma specification
make etp-status            # show ETP dataset summary
```

Settings go after the target: `make analyze-errors SAMPLE=20000`,
`make competition-sim N=500 SEED=1`, `make find-counterexamples SIZE=3`.
Result files are written to `build/`, which git ignores.

## Demos

```bash
make demo                 # run all demos
make demo-magmas          # generate and inspect size-2 magmas
make demo-properties      # magma property census (size 2-3)
make demo-counterexamples # find counterexamples to non-implications
make demo-cheatsheet      # check every cheatsheet version against the rules
```

## Cheatsheet Harness

`make harness` checks the cheatsheet from five angles. Each has its own target:

| Angle          | Target                  | What it checks                          |
|----------------|-------------------------|-----------------------------------------|
| Compliance     | `make harness-compliance`  | Size (<=10,240 B), encoding, format  |
| Structure      | `make harness-structure`   | Content sections and decision procedure |
| Accuracy       | `make harness-accuracy`    | Decision procedure vs. known problems   |
| Regression     | `make harness-regression`  | Cross-version quality comparison        |
| Competition    | `make harness-competition` | Simulated evaluation format             |

Current cheatsheet: `cheatsheet/final.txt` (10,229 bytes of 10,240 limit).
Competition submission: `cheatsheet/competition.txt` → `competition-v1.txt` (9,933 bytes).

## Continuous Integration

GitHub Actions runs these jobs on push and pull request to `master`
([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)):

- lint (ruff) and type-checking (mypy)
- `make setup` and every pre-commit hook, on a fresh checkout
- the Python suite, except tests marked `slow` or `cross_language`
- the Rust tests
- the cross-language tests, with the Rust extension and Lean installed
- the accuracy gate, on a seeded sample of the implication matrix

A second workflow ([`formal.yml`](../.github/workflows/formal.yml)) runs
`make lean-check` and `make tla-check` when the proofs or specifications
change. The `slow` full-matrix tests run locally only.
