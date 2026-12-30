# TLA+ Specifications for Magmas

TLC checks one specification here, `Size2Check.tla`, which covers all 16 magmas
of size 2. The other modules are operator libraries or sketches.

## Directory Structure

```
tla/
├── MagmaSpecifications/
│   ├── Size2Check.tla / .cfg        # Checked by TLC: all 16 size-2 magmas
│   ├── Magma.tla                    # Parses: basic definitions and properties
│   ├── Invariants.tla               # Parses: invariants as operators
│   ├── EquationChecking.tla / .cfg  # Sketch: term evaluation
│   ├── MagmaModel.tla / .cfg        # Sketch: example magmas
│   ├── InvariantCheck.tla           # Sketch: size-2 enumeration
│   ├── TEST_MODEL.tla               # Sketch: test theorems
│   └── MagmaProperties.cfg          # Sketch: not a valid TLC configuration
├── Counterexamples/                 # Counterexample database (Python) and a sketch
└── python/                          # Magma search and TLC wrapper
```

SANY rejects the modules marked as sketches. The header of each one says why.

## Prerequisites

- Java 17 or newer
- Python 3.12 or newer, for the wrapper scripts
- `tla2tools.jar`, which `make tla-setup` downloads to `tla/tools/`

## Run the Model Checker

From the repository root:

```bash
make tla-setup          # once
make tla-check
make tla-check-verbose  # with TLC's output
```

To run TLC directly:

```bash
cd tla/MagmaSpecifications
java -cp ../tools/tla2tools.jar tlc2.TLC -config Size2Check.cfg Size2Check.tla
```

`Size2Check.tla` states its facts in an `ASSUME`, which TLC evaluates before it
explores any state. A false fact stops the run with an error. The invariant
`TypeOK` is trivial and only gives TLC a behaviour to run.

### From Python

```python
# With PYTHONPATH=src:tla/python, from the repository root
from tla_bridge import TLAModelChecker

checker = TLAModelChecker("tla/MagmaSpecifications")
holds, trace = checker.check_property("Size2Check", "Size2Facts", {})
```

## Modules

### Magma.tla

Operators for a carrier `S` and an operation `op`:

- `Associative`, `Commutative` and `HasIdentity`
- `LeftIdentity(e)` and `RightIdentity(e)`
- `CayleyTable`: the operation table

### EquationChecking.tla (sketch)

Shows how terms could be evaluated in TLA+:

- `Eval`: value of a term under an assignment
- `EquationSatisfied(eqn)`: whether an equation holds for all assignments
- `FindCounterexample(eqn)`: an assignment where the equation fails
- `ImplicationHolds(E1, E2)`: whether E1 ⇒ E2 in the current magma

Terms are nested sequences. `["x"]` is a variable and `["*", t1, t2]` is a
product, so commutativity is written:

```tla
[["*", ["x"], ["y"]],
 ["*", ["y"], ["x"]]]
```

### MagmaModel.tla (sketch)

Example magmas: `M2_XOR`, `M2_AND`, `M2_OR`, `M3_Z3`, `M4_Klein`,
`NonAssociativeMagma` and `NonCommutativeMagma`.

## How Large a Magma Can Be Searched

A carrier of size n has n^(n²) operations:

| Size | Operations | Searched exhaustively by |
|------|-----------|--------------------------|
| 2 | 16 | TLC (`make tla-check`) and Python |
| 3 | 19,683 | Python (`make find-counterexamples SIZE=3`) |
| 4 | about 4.3 billion | nothing here |

## TLA+ and Lean

| Aspect | TLA+ | Lean 4 |
|--------|------|--------|
| Method | Enumerates finite magmas | Checks proofs |
| Can show | An implication is false | An implication is true or false |
| Scope | Size 2 in this repository | Any magma |

## References

- Lamport, L. (2002). *Specifying Systems: The TLA+ Language and Tools for
  Hardware and Software Engineers*
- [Equational Theories Project](https://github.com/teorth/equational_theories):
  the 4,694 laws and their implications, formalized in Lean 4

## Next Steps

- [ ] Make the sketches parse, or remove them
- [ ] Generate counterexamples into the database automatically
