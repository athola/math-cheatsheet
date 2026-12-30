# EquationalTheories

Lean 4 definitions of magmas, terms and equational laws, with the proofs that
back this repository's machine-checked claims. The toolchain and mathlib are
both pinned to 4.37.1 (`lean-toolchain`, `lakefile.toml`).

## Modules

| File | Contents |
|------|----------|
| `EquationalTheories/Basic.lean` | `Magma` and the structures built on it (semigroup, commutative magma, monoid, group) |
| `EquationalTheories/Core.lean` | `Term`, `Equation`, `MagmaSatisfies`, the standard laws in `StdEqn`, and `implies` |
| `EquationalTheories/Implication.lean` | Pattern checks and lists of known implications. The lists are plain data and prove nothing |
| `EquationalTheories/Invariants.lean` | Theorems about terms and implication, and the proof that idempotence does not imply commutativity |

`implies` quantifies over `Type` only. That is enough to refute an implication
with one finite magma. Generalize it to `Type*` before proving a positive
implication.

## Check the proofs

Run these from the repository root:

```bash
cd lean && lake exe cache get && cd ..  # once: download prebuilt mathlib
make lean-check                         # build every module
make lean-coverage                      # list declarations that use sorry, admit or axiom
```

`make lean-coverage` measures unfinished declarations. It says nothing about how
many of the 4,694 laws have a proof here.

To turn a finite counterexample into a Lean theorem, use
`counterexample_to_lean_theorem` in `src/lean_bridge.py`.
