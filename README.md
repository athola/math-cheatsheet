# Math Cheatsheet: Equational Theories

A 10KB cheatsheet that helps a language model decide whether one equational law
implies another. It comes with a decision procedure in Python that agrees with
99.98% of the 22 million known answers, and with counterexample searches and
proofs in Rust, Lean 4 and TLA+.

It was built for the
[SAIR Mathematics Distillation Challenge][sair-challenge], where contestants
write a cheatsheet of at most 10,240 bytes for a model that has no internet
access or calculator. Stage 1 closed on April 20, 2026. The laws and the known
answers come from the [Equational Theories Project][etp].

Current version: `0.3.0` ([changelog](CHANGELOG.md))

## Example

A *magma* is a set with one binary operation, and nothing else is assumed about
the operation. One law implies another if every magma that satisfies the first
also satisfies the second. A single magma can therefore refute an implication:

```text
$ make demo-counterexamples

Comm but not Assoc: 666 counterexamples
First counterexample Cayley table:
   0 1 2
  -------
0| 1 0 0
1| 0 0 0
2| 0 0 0
```

The table gives `row * column`. This operation is commutative, but
`(0*0)*1 = 0` and `0*(0*1) = 1`. So commutativity does not imply associativity.

## Quick Start

You need Git, Make and Python 3.12 or newer.

```bash
git clone https://github.com/athola/math-cheatsheet.git
cd math-cheatsheet
make setup                 # create venv/, install packages and the Git hooks
make demo-counterexamples  # run the example above
make test                  # run the Python tests
```

Commands that score against the known answers also need the implication matrix
(about 58MB), which `make download-etp` fetches.

## Status

| Metric | Value |
|--------|-------|
| Decision procedure, with oracle labels | 99.983% of 22,033,636 pairs |
| Decision procedure, without oracle labels | 99.982% of 22,033,636 pairs |
| Current cheatsheet, `cheatsheet/final.txt` | 10,229 of 10,240 bytes |
| Competition submission, `cheatsheet/competition.txt` | 9,933 bytes |
| Tests | about 1,200 with Rust and Lean installed, 95% coverage of `src/` |

These accuracy figures are for the decision procedure. They do not show how well
a language model does with the cheatsheet. Oracle labels are hints computed from
the known answers, so the second figure is the fairer one.
[Decision procedure](docs/decision-procedure.md) explains both.

## Commands

`make help` lists every command. These are the main ones:

| Command | What it does | Also needs |
|---------|--------------|------------|
| `make harness` | Checks the cheatsheet's size, structure and rules | |
| `make find-counterexamples SIZE=3` | Searches all magmas up to size 3 | |
| `make evaluate-matrix` | Scores the procedure on all 22 million pairs | matrix |
| `make evaluate-llm` | Asks Claude 10 questions, on your Claude plan | matrix, Claude Code |
| `make test-rust` | Tests the Rust search | Rust 1.88+ |
| `make lean-check` | Checks the Lean proofs | Lean, mathlib ([setup](lean/README.md#check-the-proofs)) |
| `make tla-check` | Model-checks all size-2 magmas | Java 17+, `make tla-setup` |
| `make check` | Runs lint, type checks, Python and Rust tests | Rust 1.88+ |

## What's Inside

| Folder | Contents |
|--------|----------|
| [`cheatsheet/`](cheatsheet/) | Every version of the cheatsheet |
| [`src/`](src/) | Python: decision procedure, provers, evaluation |
| [`rust/`](rust/) | Optional extension for faster magma search |
| [`lean/`](lean/README.md) | Lean 4 proofs |
| [`tla/`](tla/README.md) | TLA+ specification and counterexample database |
| [`tests/`](tests/) | Python tests, including Python, Rust and Lean agreement |

## Documentation

- [Decision procedure](docs/decision-procedure.md): the phases, and how accuracy
  is measured
- [Development](docs/development.md): project layout, all test and analysis
  commands, CI
- [Formal verification](docs/formal-verification-summary.md): what Lean and TLA+
  check, and what they do not
- [Lessons learned](docs/lessons-learned.md): what went wrong and what changed
- [Research notes](research/archive/INDEX.md): background and bibliography
- Planning records from March 2026: [brief](docs/archive/project-brief.md),
  [specification](docs/archive/specification.md),
  [rules analysis](docs/archive/competition-rules-analysis.md)

## Acknowledgments

The 4,694 laws and the implications between them are the work of the
[Equational Theories Project][etp] (Terence Tao and contributors), released
under Apache-2.0. The upstream proofs remain authoritative. For discussion, see
the [SAIR Foundation][sair] and its [Zulip community][zulip].

## License

[MIT](LICENSE). The equation list in `research/data/etp/` comes from the
Equational Theories Project and stays under
[Apache-2.0](research/data/etp/LICENSE), as does the summary of it in `data/`.

[sair]: https://sair.foundation/
[sair-challenge]: https://competition.sair.foundation/competitions/mathematics-distillation-challenge-equational-theories-stage1/overview
[etp]: https://github.com/teorth/equational_theories
[zulip]: https://zulip.sair.foundation/
