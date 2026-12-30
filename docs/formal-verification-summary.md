# Formal Verification Approach Summary

**Project**: Math Cheatsheet - STEP Equational Theories Challenge
**Date**: March 17, 2026
**Last updated**: December 30, 2026

---

## Summary

Lean 4 checks proofs, and TLA+ enumerates small magmas to refute implications.
Both cover a few representative facts about common laws. The 99.98% agreement
in the [README](../README.md#status) comes from the Python decision procedure,
which is tested separately.

---

## Tools and Infrastructure

### Lean 4 (v4.37.1)

**Purpose**: Checking proofs about equations and implications

**Setup**:
```bash
# Install elan, which reads the version from lean/lean-toolchain
curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh

# Download prebuilt mathlib (configured in lean/lakefile.toml)
cd lean && lake exe cache get
```

**Project Structure**:
- `lean/EquationalTheories/Core.lean` - Core equational theory definitions
- `lean/EquationalTheories/Implication.lean` - Pattern checks and lists of known implications (data, no proofs)
- `lean/EquationalTheories/Basic.lean` - Basic magma structures
- `lean/EquationalTheories/Invariants.lean` - Theorems about terms and implications

**Key Definitions**:
```lean
structure Magma (Carrier : Type) where
  op : Carrier → Carrier → Carrier

structure Equation where
  lhs : Term
  rhs : Term

def MagmaSatisfies {α : Type} (m : Magma α) (e : Equation) : Prop :=
  ∀ assignment : Nat → α,
    satisfies m.op assignment e.lhs = satisfies m.op assignment e.rhs
```

### TLA+ (Model Checker)

**Purpose**: Counterexample discovery for false implications

**Setup**: install Java 17 or newer, then run `make tla-setup` to download
`tla2tools.jar`.

**Project Structure**:
- `tla/MagmaSpecifications/Size2Check.tla` - The only specification TLC checks
- `tla/MagmaSpecifications/Magma.tla`, `Invariants.tla` - Operator libraries that parse
- `tla/Counterexamples/counterexample_db.py` - Counterexample database (Python)

The remaining `.tla` files are sketches that do not parse. See
[`tla/README.md`](../tla/README.md) for the full list.

---

## Formal Verification Workflow

### Step 1: Encode Equations in Lean

The laws used in the proofs are defined by hand in `Core.lean`, with variables
as numbers:

```lean
def associativity : Equation :=
  ⟨Term.app (Term.app (Term.var 0) (Term.var 1)) (Term.var 2),
   Term.app (Term.var 0) (Term.app (Term.var 1) (Term.var 2))⟩
```

### Step 2: Prove Facts in Lean

To refute an implication, give a magma that satisfies the first law and not the
second. This proof is in `Invariants.lean`:

```lean
theorem idemp_not_implies_comm :
    ¬ implies StdEqn.idempotence StdEqn.commutativity := by
  intro h
  exact leftProj2_not_commutative (h leftProj2 leftProj2_idempotent)
```

### Step 3: Enumerate Small Magmas in TLA+

`Size2Check.tla` states that a counterexample exists among the 16 operations of
size 2, and TLC evaluates the statement:

```tla
AssocNotCommExists ==
    \E op \in AllOps : IsAssociative(op) /\ ~IsCommutative(op)
```

### Step 4: Extract Patterns

The first cheatsheets (`v1.txt`, `v2.txt`) list rules of these kinds:

**From Proofs**:
- Identity element rules
- Structural implication rules
- Reflexive equivalence

**From Counterexamples**:
- Red flag patterns (non-commutative, non-associative)
- Small magma search strategies
- Property independence results

---

## Verified Implications

Only the rows that name a theorem or a TLC check are machine-checked.
The others are standard facts argued on paper.

### True Implications

| Implication | Machine-checked by |
|-------------|--------------------|
| Reflexive (identical equations) | `implies_refl` in Core.lean |
| Transitivity (E₁ ⇒ E₂ and E₂ ⇒ E₃ give E₁ ⇒ E₃) | `implies_trans` in Core.lean |
| Two-sided identity ⇒ one-sided identity | not machine-checked |
| Left identity and commutative ⇒ two-sided identity | not machine-checked |

### False Implications

| Implication | Counterexample | Machine-checked by |
|-------------|----------------|--------------------|
| Idempotence ⇒ commutativity | Left projection, size 2 | `idemp_not_implies_comm` in Invariants.lean; TLC (Size2Check) |
| Associativity ⇒ commutativity | Left projection, size 2 | TLC (Size2Check); `cross_language` tests |
| Commutativity ⇒ associativity | `[[1,1],[1,0]]`, size 2 | `cross_language` tests |
| Left identity ⇒ right identity | Right projection, size 2 | not machine-checked |
| Left identity ⇒ two-sided identity | Right projection, size 2 | not machine-checked |

---

## Cheatsheet Integration

`v1.txt` and `v2.txt` attached a confidence to each rule, such as "Non-commutative
operation: commutativity likely FALSE, 95%". No measurement behind
those percentages is recorded.

A Lean proof settles an implication, and so does one valid counterexample. Only
manual arguments and patterns leave doubt. The Python decision procedure, whose
rules the current cheatsheet (`final.txt`) describes, is scored against the full
implication matrix.

---

## Validation Results

The scripts in `experiments/validation/` test the first two cheatsheets. Results
on December 30, 2026:

| Command | Checks | Result |
|---------|--------|--------|
| `make validate-cheatsheet` | 6 implications against the rules of `v1.txt` | 4 correct, 1 wrong, 1 skipped |
| `make validate-v2` | 7 cases added for `v2.txt` | 7 correct |
| `make validate-formal` | 13 lines read as claims from `v1.txt` | 1 backed by a Lean theorem, 2 by TLC |

`make validate-formal` also counts headings and flowchart lines as claims, so
its percentages understate coverage. For the current cheatsheet, run
`make harness`.

---

## File Artifacts

### Lean Proofs
- `lean/EquationalTheories/Core.lean`: `implies_refl`, `implies_trans`, `implies_iff`
- `lean/EquationalTheories/Invariants.lean`: the other theorems

### TLA+ Specifications
- `tla/MagmaSpecifications/Size2Check.tla`, configured by `Size2Check.cfg`

### Python ↔ Lean Tooling (v0.2.2)
- `src/lean_bridge.py`:
  - `counterexample_to_lean_theorem`: emit a theorem
    `¬ (H_prop → T_prop) := by decide` over the synthesised
    `op_<name>` on `Fin n`. The negation-of-implication form makes the
    proposition decidable on the finite carrier. Ten sample
    counterexamples are checked against `lean` by the `cross_language`
    tests (#32, #64)
- `src/lean_coverage.py`: list the declarations that still use `sorry`,
  `admit` or `axiom` (#25). It logs and skips unreadable files (#61)

### Cheatsheet Versions
- `cheatsheet/v1.txt` - Initial version
- `cheatsheet/v2.txt` - Improved version
- `cheatsheet/final.txt` - Current version
- `cheatsheet/competition.txt` - Competition submission (`competition-v1.txt` is the same text)

### Validation
- `experiments/validation/validate_cheatsheet.py` - Pattern validator
- `experiments/validation/formal_validation.py` - Formal coverage checker
- `experiments/validation/validate_v2.py` - V2 improvement validator
- `experiments/validation/formal_validation_report.json` - Last saved report

---

## Theoretical Foundation

### Magma Definition
A **magma** is a set M with a binary operation * : M × M → M.
No other axioms are assumed.

### Implication Definition
E₁ ⇒ E₂ iff every magma satisfying E₁ also satisfies E₂.
Formally: Mod(E₁) ⊆ Mod(E₂)

### Proof Techniques
1. **Direct Proof**: Assume E₁, derive E₂ algebraically
2. **Counterexample**: Find M ∈ Mod(E₁) \ Mod(E₂)
3. **Reflexivity**: E₁ ⇒ E₁ (trivially true)
4. **Symmetry**: For commutativity, x*y = y*x ⇔ y*x = x*y

---

## Reproducibility

### Running Lean Proofs
```bash
make lean-check
```

### Running TLA+ Model Checker
```bash
make tla-check
```

GitHub Actions runs both commands when the proofs or specifications change
(`.github/workflows/formal.yml`).

### Running Validation
```bash
make validate-cheatsheet
make validate-v2
make validate-formal
```

---

## Future Work

### Short Term
1. Prove the size-2 counterexamples listed as backlog in `Invariants.lean`
2. Make the TLA+ sketches parse, or remove them

### Long Term
1. Generate Lean proofs for true implications (counterexamples are generated already)
2. Search larger magmas with a SAT solver

---

## References

1. **Lean Documentation**: https://leanprover.github.io/
2. **TLA+ Specification Language**: https://lamport.azurewebsites.net/tla/tla.html
3. **Mathlib**: https://github.com/leanprover-community/mathlib4
4. **Competition rules**: [competition-rules-analysis.md](archive/competition-rules-analysis.md)
