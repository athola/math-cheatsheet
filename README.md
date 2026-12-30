# Math Cheatsheet: Equational Theories

A 10KB reference for determining equational implication in magmas, with
a decision procedure scored on the full implication matrix. Built for the
[SAIR Mathematics Distillation Challenge][sair-challenge],
using Lean 4, TLA+, Rust, and Python.

The decision procedure has **99.98% agreement** with the full 22M
implication matrix (4,694 equations, 22,033,636 pairs), with or without
the precomputed labels ([details](#status)) | cheatsheet: 10,229 bytes
of 10,240 limit | current version: `0.2.2` ([CHANGELOG](CHANGELOG.md))

The dataset and canonical proofs are sourced from the upstream
[Equational Theories Project][etp] (Tao et al.); this repository
distills that corpus into a cheatsheet and multi-angle verification
harness.

## Contents

- [Competition Context](#competition-context)
- [Status](#status)
- [Example](#example)
- [Quick Start](#quick-start)
- [Architecture](#architecture)
- [Verification Pipeline](#verification-pipeline)
- [Decision Procedure](#decision-procedure)
- [Project Structure](#project-structure)
- [Development](#development)
- [Continuous Integration](#continuous-integration)
- [Documentation](#documentation)
- [Acknowledgments](#acknowledgments)
- [Links](#links)

## Competition Context

The [SAIR Foundation][sair] (Tao & Davis, 2026) asks: given two
equational laws over magmas, does Equation 1 imply Equation 2?
Contestants produce a compact cheatsheet that a weak LLM reads at
inference time, without internet access or a calculator. Top 1,000 entries
advance to Stage 2, which requires formal proofs or valid
counterexamples.

| Constraint       | Value                           |
|------------------|---------------------------------|
| Cheatsheet limit | 10,240 bytes                    |
| Training set     | 1,200 problems (1,000 + 200 hard) |
| Stage 1 deadline | April 20, 2026                  |
| Dataset origin   | [Equational Theories Project][etp] (22M+ implications) |

## Status

| Metric                  | Value         |
|-------------------------|---------------|
| Decision procedure, with oracle labels | 99.983% (all 22,033,636 pairs) |
| Decision procedure, without oracle labels | 99.982% (all 22,033,636 pairs) |
| Cheatsheet size         | 10,229 / 10,240 bytes |
| Competition submission  | 9,933 bytes (`competition-v1.txt`) |
| Equations covered       | 4,694         |
| Test suite              | about 1,200 tests with the Rust extension and Lean installed, 95% coverage of `src/` |
| Lean 4 bridge           | Python → Lean counterexample theorems with `decide` discharge (`src/lean_bridge.py`) |

The oracle labels are the collapse set and the equivalence classes, and
both are computed from the implication matrix itself. The first figure
therefore measures how well the procedure compresses a known answer key.
The second is the one to compare with a solver that has not seen the
answers. Neither figure measures an LLM reading the cheatsheet. To check
them on a random sample:

```bash
python scripts/competition_sim.py --n 50000 --out /tmp/sim.json
python scripts/competition_sim.py --n 50000 --out /tmp/sim.json --no-oracle-labels
```

The full runs gave no false TRUE. All errors (3,708 with labels,
3,984 without) are implications the procedure could not prove and
answered FALSE by default. The CI accuracy gate scores the procedure
without labels.

## Example

An implication fails when some magma satisfies the hypothesis but not
the target. An exhaustive search finds such witnesses for the classic
non-implications at size 3:

```text
$ make demo-counterexamples

=== Classic Non-Implication Witnesses (size 3) ===
Comm but not Assoc: 666 counterexamples
First counterexample Cayley table:
   0 1 2
  -------
0| 1 0 0
1| 0 0 0
2| 0 0 0

Assoc but not Comm: 50 counterexamples
First counterexample Cayley table:
   0 1 2
  -------
0| 0 0 0
1| 1 1 1
2| 0 0 0
```

Each table is a magma operation `op(row, col)`. The first witnesses
that commutativity does not imply associativity; the second witnesses
the converse. This search is separate from the rule-based procedure
evaluated in [Status](#status), which tries all size-2 magmas and a few
larger ones.

## Quick Start

### Prerequisites

| Tool      | Version        | Used by                         |
|-----------|----------------|---------------------------------|
| Python    | >=3.12         | core pipeline, cheatsheet harness |
| `uv`      | latest         | dependency management           |
| Rust      | stable (1.88+) | `magma_core` PyO3 extension     |
| Lean 4    | via `elan`, mathlib v4.37.1 | formal proofs (`make lean-check`) |
| TLA+ tools | `tla2tools.jar` (Java 17+) | model checking (`make tla-check`) |

Rust, Lean, and TLA+ are only required for the matching
verification targets. `make test` works with Python alone.

### Build

```bash
make setup            # create venv, install Python deps
make test             # run Python test suite
make test-rust        # run Rust proptest suite
make install-rust     # optional: build the Rust extension into the venv
make lean-check       # check Lean 4 proofs
make harness          # 5-angle cheatsheet validation
make tla-check        # run TLC on the size-2 magma specification
make check            # all quality gates (lint + typecheck + test + rust)
```

Run `make help` for the full target list.

## Architecture

Four languages cover complementary verification angles:

| Layer          | Language    | Role                                              |
|----------------|-------------|---------------------------------------------------|
| Core pipeline  | Python 3.12 | Equation parsing, analysis, evaluation, harness   |
| Fast search    | Rust (PyO3) | Exhaustive magma enumeration, counterexample search |
| Formal proofs  | Lean 4      | Machine-checked implication proofs via mathlib     |
| Model checking | TLA+        | State-space exploration of magma specifications    |

Sub-project READMEs:
[`lean/README.md`](lean/README.md) (modules and what they prove) and
[`tla/README.md`](tla/README.md) (TLA+ specifications and TLC
configurations).

## Verification Pipeline

The cheatsheet harness validates from five independent angles
(`make harness` or individual targets):

| Angle          | Target                  | What it checks                          |
|----------------|-------------------------|-----------------------------------------|
| Compliance     | `make harness-compliance`  | Size (<=10,240 B), encoding, format  |
| Structure      | `make harness-structure`   | Content sections and decision procedure |
| Accuracy       | `make harness-accuracy`    | Decision procedure vs. known problems   |
| Regression     | `make harness-regression`  | Cross-version quality comparison        |
| Competition    | `make harness-competition` | Simulated evaluation format             |

Current cheatsheet: `cheatsheet/final.txt` (10,229 bytes of 10,240 limit).
Competition submission: `cheatsheet/competition.txt` → `competition-v1.txt` (9,933 bytes).

## Decision Procedure

The predictor tries these phases in order and stops at the first that
decides:

| Phase | Name | Decision |
|-------|------|----------|
| P0 | Self-implication | H = T → TRUE |
| P1 | Tautology target | T is x=x → TRUE |
| P2 | Collapse hypothesis | H forces \|M\|=1 → TRUE |
| P3 | Tautology hypothesis | H is x=x, T is not → FALSE |
| P5a | Equivalence class | Same implication profile → TRUE |
| P5 | Substitution | T is an instance of H → TRUE |
| P5b/c | Structural analysis | Proof by rewriting → TRUE; witness magma → FALSE |
| P5d | Completion | Proof found by equational completion → TRUE |
| P4 | Variable analysis | New vars in T → FALSE |
| P6 | Default | → FALSE |

P2 and P5a use the oracle labels. P4 and P6 are guesses; every other
phase rests on a proof, a witness magma or the matrix.

P5d derives consequences of every law once, by overlapping the law with
itself, uses them to simplify both sides of each target, and chains the
results through the other laws. It uses nothing from the matrix. For the
full list this takes about four minutes of CPU time, or about 30 seconds
on 16 cores. The result is stored in `~/.cache/math-cheatsheet` (or under
`$XDG_CACHE_HOME`), so later runs load it in a fraction of a second. A
change to the laws or the prover starts over; the files are safe to
delete.

Score the full matrix, by phase and by category (about two minutes on 16
cores): `make evaluate-matrix`

Test Claude with the cheatsheet on 60 sampled pairs:
`make evaluate-llm LLM_SAMPLE=60`. This runs on the Claude account that
Claude Code is signed in to (`claude auth login`) and counts against its plan.
To use `ANTHROPIC_API_KEY` instead (needs the `llm` extra), run
`python src/llm_evaluator.py --backend api`.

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
├── scripts/              # CLI utilities, TLA+ automation, Lean scaffolding
├── docs/                 # Specification and analysis
├── experiments/          # Validation scripts for the first cheatsheets
├── research/             # Domain research notes + ETP dataset
└── Makefile              # Build, test, and validate targets
```

## Development

### Testing

```bash
make test                 # full Python suite, including the slow tests
make test-quick           # fast tests only, stops at the first failure
make test-property        # property-based tests (Hypothesis)
make test-cross-language  # Python, Rust and Lean agree
make test-rust            # Rust proptest invariants
make test-invariants      # all invariant tests combined
```

### Quality gates

```bash
make lint                 # ruff linting
make typecheck            # mypy type checking
make format               # auto-format with ruff
make check                # lint + typecheck + test + rust
```

### Analysis Tools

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

### Demos

```bash
make demo                 # run all demos
make demo-magmas          # generate and inspect size-2 magmas
make demo-properties      # magma property census (size 2-3)
make demo-counterexamples # find counterexamples to non-implications
make demo-cheatsheet      # check every cheatsheet version against the rules
```

## Continuous Integration

GitHub Actions runs these jobs on push and pull request to `master`
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)):

- lint (ruff) and type-checking (mypy)
- `make setup` and every pre-commit hook, on a fresh checkout
- the Python suite, except tests marked `slow` or `cross_language`
- the Rust tests
- the cross-language tests, with the Rust extension and Lean installed
- the accuracy gate, on a seeded sample of the implication matrix

A second workflow ([`formal.yml`](.github/workflows/formal.yml)) runs
`make lean-check` and `make tla-check` when the proofs or specifications
change. The `slow` full-matrix tests run locally only.

## Documentation

- [Specification](docs/archive/specification.md): cheatsheet requirements
  and acceptance criteria
- [Competition rules analysis](docs/archive/competition-rules-analysis.md):
  constraints and open questions at the start
- [Formal verification summary](docs/formal-verification-summary.md):
  what Lean 4 and TLA+ check here, and what they do not
- [Project brief](docs/archive/project-brief.md): origin, scope, and success
  criteria
- [Lessons learned](docs/lessons-learned.md): what went wrong and what
  changed as a result
- [Research index](research/archive/INDEX.md): domain research
  notes and bibliography
- [CHANGELOG](CHANGELOG.md): release history

## Acknowledgments

The 4,694-equation catalog and the canonical implication graph are
the work of the [Equational Theories Project][etp] (Tao, Davis, and
contributors), released under Apache-2.0. This repository reuses
that dataset and replicates a fraction of its results inside a
10,240-byte cheatsheet plus an independent multi-language
verification harness. The upstream proofs remain authoritative.

## Links

- [SAIR Foundation][sair]
- [SAIR Competition Portal][sair-challenge]
- [Equational Theories Project][etp]
  (Tao et al., the upstream Lean 4 dataset)
- [Zulip Community][zulip]

[sair]: https://sair.foundation/
[sair-challenge]: https://competition.sair.foundation/competitions/mathematics-distillation-challenge-equational-theories-stage1/overview
[etp]: https://github.com/teorth/equational_theories
[zulip]: https://zulip.sair.foundation/
