# TLA+ Specifications for Magmas

TLC checks one specification here, `Size2Check.tla`, which covers all 16 magmas
of size 2. `Magma.tla` holds the shared definitions.

## Directory Structure

```
tla/
├── MagmaSpecifications/
│   ├── Size2Check.tla / .cfg        # Checked by TLC: all 16 size-2 magmas
│   └── Magma.tla                    # Basic definitions and properties
├── Counterexamples/                 # Counterexample database (Python)
└── python/                          # Magma search and TLC wrapper
```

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

- [ ] Generate counterexamples into the database automatically
