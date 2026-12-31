# Decision Procedure

How `src/decision_procedure.py` decides whether one law implies another, and
how its accuracy is measured. This page is for readers who want to change or
evaluate the procedure. For an introduction, start with the [README](../README.md).

## Phases

In the table, H is the hypothesis (the first law) and T is the target (the
second).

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

P2 and P5a use the oracle labels. P4 and P6 are guesses. Every other
phase uses a proof, a witness magma or the matrix.

P5d derives consequences of every law once, by overlapping the law with
itself, uses them to simplify both sides of each target, and chains the
results through the other laws. It uses nothing from the matrix. For the
full list this takes about four minutes of CPU time, or about 30 seconds
on 16 cores. The result is stored in `~/.cache/math-cheatsheet` (or under
`$XDG_CACHE_HOME`), so later runs load it in a fraction of a second. A
change to the laws or the prover starts over. The files are safe to
delete.

The structural analysis tries all size-2 magmas and a few larger ones. The
exhaustive search behind `make find-counterexamples` is separate.

## Accuracy

The [Status table](../README.md#status) gives two figures, with and
without oracle labels.

The oracle labels are the collapse set and the equivalence classes, and
both are computed from the implication matrix itself. The first figure
therefore measures how well the procedure compresses a known answer key.
The second is the one to compare with a solver that has not seen the
answers. Neither figure measures an LLM reading the cheatsheet. To check
them on a random sample (needs the matrix, `make download-etp`):

```bash
python scripts/competition_sim.py --n 50000 --out /tmp/sim.json
python scripts/competition_sim.py --n 50000 --out /tmp/sim.json --no-oracle-labels
```

The full runs gave no false TRUE. All errors (3,708 with labels,
3,984 without) are implications the procedure could not prove and
answered FALSE by default. The CI accuracy gate scores the procedure
without labels.

## Scoring Commands

Score the full matrix, by phase and by category (about two minutes on 16
cores): `make evaluate-matrix`

Test Claude with the cheatsheet on 60 sampled pairs:
`make evaluate-llm LLM_SAMPLE=60`. This runs on the Claude account that
Claude Code is signed in to (`claude auth login`) and counts against its plan.
To use `ANTHROPIC_API_KEY` instead (needs the `llm` extra), run
`python src/llm_evaluator.py --backend api`.
