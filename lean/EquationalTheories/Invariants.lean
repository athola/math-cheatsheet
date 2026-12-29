import EquationalTheories.Basic
import EquationalTheories.Core

/-!
# Property-Based Invariant Tests for Equational Theories

This module verifies full-scope algebraic invariants using Lean's type system
as a property-based testing framework. Each theorem is a universally quantified
statement that Lean's kernel verifies for ALL possible inputs.

## BDD Scenarios
- Feature: Implication reflexivity and transitivity
- Feature: Term evaluation determinism
- Feature: Equation satisfaction well-definedness
- Feature: Property independence witnesses
-/

namespace EquationalTheories.Invariants

open EquationalTheories

/-! ## Feature: Implication is a preorder (reflexive + transitive) -/

/-- Given: ANY equation e
    Then: e implies itself (reflexivity). -/
theorem implication_reflexivity (e : Equation) : implies e e := by
  intro α m h
  exact h

/-- Given: ANY three equations e₁, e₂, e₃
    Then: (e₁ ⇒ e₂) ∧ (e₂ ⇒ e₃) → (e₁ ⇒ e₃) (transitivity). -/
theorem implication_transitivity {e₁ e₂ e₃ : Equation}
    (h₁₂ : implies e₁ e₂) (h₂₃ : implies e₂ e₃) : implies e₁ e₃ := by
  intro α m h₁
  exact h₂₃ m (h₁₂ m h₁)

/-- Equivalence is reflexive. -/
theorem equivalence_reflexivity (e : Equation) : equivalent e e :=
  ⟨implication_reflexivity e, implication_reflexivity e⟩

/-- Equivalence is symmetric. -/
theorem equivalence_symmetry {e₁ e₂ : Equation}
    (h : equivalent e₁ e₂) : equivalent e₂ e₁ :=
  ⟨h.2, h.1⟩

/-- Equivalence is transitive. -/
theorem equivalence_transitivity {e₁ e₂ e₃ : Equation}
    (h₁₂ : equivalent e₁ e₂) (h₂₃ : equivalent e₂ e₃) : equivalent e₁ e₃ :=
  ⟨implication_transitivity h₁₂.1 h₂₃.1, implication_transitivity h₂₃.2 h₁₂.2⟩

/-! ## Feature: Term evaluation consistency -/

/-- Given: ANY term t, operation op, and assignment σ
    Then: satisfies(op, σ, var n) = σ(n). -/
theorem satisfies_var {α : Type} (op : α → α → α) (σ : Nat → α) (n : Nat) :
    satisfies op σ (Term.var n) = σ n := by
  rfl

/-- Given: ANY terms l, r, operation op, and assignment σ
    Then: satisfies(op, σ, l * r) = op(satisfies(op, σ, l), satisfies(op, σ, r)). -/
theorem satisfies_app {α : Type} (op : α → α → α) (σ : Nat → α) (l r : Term) :
    satisfies op σ (Term.app l r) = op (satisfies op σ l) (satisfies op σ r) := by
  rfl

/-! ## Feature: Equation structural invariants -/

/-- Term size is non-negative (trivially true by Nat). -/
theorem term_size_nonneg (t : Term) : t.size ≥ 0 := Nat.zero_le _

/-- Variables of a variable term is exactly {n}. -/
theorem vars_of_var (n : Nat) : (Term.var n).vars = {n} := by rfl

/-- Variables of an application is the union of sub-term variables. -/
theorem vars_of_app (l r : Term) :
    (Term.app l r).vars = l.vars ∪ r.vars := by rfl

/-! ## Feature: Standard equation well-formedness -/

/-- Associativity equation uses exactly variables {0, 1, 2}. -/
theorem assoc_vars : StdEqn.associativity.lhs.vars ∪ StdEqn.associativity.rhs.vars = {0, 1, 2} := by
  decide

/-- Commutativity equation uses exactly variables {0, 1}. -/
theorem comm_vars : StdEqn.commutativity.lhs.vars ∪ StdEqn.commutativity.rhs.vars = {0, 1} := by
  decide

/-- Idempotence equation uses exactly variable {0}. -/
theorem idemp_vars : StdEqn.idempotence.lhs.vars ∪ StdEqn.idempotence.rhs.vars = {0} := by
  decide

/-! ## Feature: Concrete magma property verification

Verify properties on concrete finite magmas (Bool as carrier).
These serve as compile-time witnesses that our definitions are correct.

NOTE: the magmas are stated inline (not via `let m := …`). With a
`let`-headed goal, `intro σ` binds the let variable (the Magma) rather than
the assignment, which left the goal unprovable; writing `MagmaSatisfies`
directly makes `intro σ` bind the assignment as intended. -/

/-- XOR on Bool is commutative. -/
theorem bool_xor_commutative :
    MagmaSatisfies (⟨xor⟩ : Magma Bool) StdEqn.commutativity := by
  intro σ
  simp only [satisfies, StdEqn.commutativity]
  cases σ 0 <;> cases σ 1 <;> rfl

/-- XOR on Bool is associative. -/
theorem bool_xor_associative :
    MagmaSatisfies (⟨xor⟩ : Magma Bool) StdEqn.associativity := by
  intro σ
  simp only [satisfies, StdEqn.associativity]
  cases σ 0 <;> cases σ 1 <;> cases σ 2 <;> rfl

/-- AND on Bool is commutative. -/
theorem bool_and_commutative :
    MagmaSatisfies (⟨(· && ·)⟩ : Magma Bool) StdEqn.commutativity := by
  intro σ
  simp only [satisfies, StdEqn.commutativity]
  cases σ 0 <;> cases σ 1 <;> rfl

/-- AND on Bool is idempotent. -/
theorem bool_and_idempotent :
    MagmaSatisfies (⟨(· && ·)⟩ : Magma Bool) StdEqn.idempotence := by
  intro σ
  simp only [satisfies, StdEqn.idempotence]
  cases σ 0 <;> rfl

/-! ## Feature: Non-implication witnesses

To prove that one law does NOT imply another, we construct a concrete magma
where the premise law holds but the conclusion law fails. The theorem below
is a fully-proven representative: `idempotence ⇏ commutativity`, witnessed by
the left-projection magma on `Fin 2` (`a * b = a`). This establishes the
pattern; the data records in `Implication.lean`
(`knownFalse/TrueImplications`) are NOT proofs — they are catalog entries.

Backlog (not yet proven as Lean theorems): the remaining catalog entries,
e.g. `associativity ⇏ commutativity`, `commutativity ⇏ associativity`,
`medial ⇏ associativity`, `left_absorption ⇏ idempotence`. Each needs its own
finite countermodel following the pattern below. All four have one of size 2:
left projection for the first, and the tables [[1,1],[1,0]], [[1,0],[1,0]] and
[[0,0],[0,0]] for the others. -/

/-- The left-projection magma on `Fin 2`: `a * b = a`. -/
def leftProj2 : Magma (Fin 2) := ⟨fun a _ => a⟩

/-- Left projection is idempotent: `x * x = x`. -/
theorem leftProj2_idempotent : MagmaSatisfies leftProj2 StdEqn.idempotence := by
  intro σ
  rfl

/-- Left projection is NOT commutative: `0 * 1 = 0 ≠ 1 = 1 * 0`. -/
theorem leftProj2_not_commutative :
    ¬ MagmaSatisfies leftProj2 StdEqn.commutativity := by
  intro h
  -- Instantiating the (vacuous-looking) ∀-assignment at σ 0 = 0, σ 1 = 1
  -- forces `0 = 1` in `Fin 2`, which is false.
  have key : (0 : Fin 2) = 1 := h (fun n => if n = 0 then (0 : Fin 2) else 1)
  exact absurd key (by decide)

/-- Representative proven non-implication: idempotence does NOT imply
    commutativity. The left-projection magma satisfies idempotence but not
    commutativity, so no implication can hold. -/
theorem idemp_not_implies_comm :
    ¬ implies StdEqn.idempotence StdEqn.commutativity := by
  intro h
  exact leftProj2_not_commutative (h leftProj2 leftProj2_idempotent)

/-- Self-implication: Commutativity implies commutativity (reflexivity). -/
theorem comm_implies_comm : implies StdEqn.commutativity StdEqn.commutativity :=
  implication_reflexivity _

/-- Self-implication: Associativity implies associativity (reflexivity). -/
theorem assoc_implies_assoc : implies StdEqn.associativity StdEqn.associativity :=
  implication_reflexivity _

/-! ## Feature: Term size invariants -/

/-- Size of a variable is 0. -/
theorem var_size_zero (n : Nat) : (Term.var n).size = 0 := rfl

/-- Size of an application is 1 + sum of subtree sizes. -/
theorem app_size (l r : Term) :
    (Term.app l r).size = 1 + l.size + r.size := rfl

/-- Associativity equation has size 2 on each side. -/
theorem assoc_lhs_size : StdEqn.associativity.lhs.size = 2 := rfl
theorem assoc_rhs_size : StdEqn.associativity.rhs.size = 2 := rfl

/-- Commutativity equation has size 1 on each side. -/
theorem comm_lhs_size : StdEqn.commutativity.lhs.size = 1 := rfl
theorem comm_rhs_size : StdEqn.commutativity.rhs.size = 1 := rfl

end EquationalTheories.Invariants
