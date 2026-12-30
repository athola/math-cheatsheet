# Counterexample Database

`counterexample_db.py` stores finite magmas that refute an implication between
two laws, and summarizes the properties they share ("red flags"). It starts
empty, and records are added from Python.

## Directory Structure

```
Counterexamples/
├── CounterexampleExplorer.tla  # Sketch of the search in TLA+ (does not parse)
├── counterexample_db.py        # Database and command line
└── README.md                   # This file
```

`CounterexampleExplorer.tla` is a sketch, and its header lists the defects. The
specification that TLC checks is `../MagmaSpecifications/Size2Check.tla`. To
search for counterexamples, use `make find-counterexamples`.

## Python Module: counterexample_db.py

### Key Classes

- `Magma`: Finite magma with size and operation table (from `data_models`)
- `Counterexample`: Counterexample to an implication (from `data_models`)
- `CounterexampleDatabase`: Store and query counterexamples

### Usage

```python
# With PYTHONPATH=src:tla/Counterexamples, from the repository root
from counterexample_db import CounterexampleDatabase

# Uses counterexamples.json next to the script; pass a Path to use another file
db = CounterexampleDatabase()

# Add counterexample
from counterexample_db import Counterexample, Magma

magma = Magma(size=2, operation=[[1, 1], [1, 0]])

# Ids are equation numbers in equations.txt: 43 is x*y = y*x, 4512 is associativity
counterexample = Counterexample(
    premise_id=43,
    conclusion_id=4512,
    magma=magma,
    red_flags={"non_associative"}
)

db.add(counterexample)
db.save()

# Query counterexamples
examples = db.get_counterexamples(43, 4512)
status = db.get_implication_status(43, 4512)
entry = db.generate_cheatsheet_entry(43, 4512)
```

### CLI Commands

Run these in `tla/Counterexamples/`, with this project installed:

```bash
# Show database statistics
python counterexample_db.py stats

# Search for counterexamples
python counterexample_db.py search 43 4512

# Generate cheatsheet entry
python counterexample_db.py report 43 4512
```

## Red Flags

A red flag is a property of the counterexample magma. These are the usual ones,
with the share of all magmas of each size that have the property:

| Red flag | Meaning | Size 2 | Size 3 |
|----------|---------|--------|--------|
| `non_associative` | Operation is not associative | 50% | 99.4% |
| `non_commutative` | Operation is not commutative | 50% | 96.3% |
| `no_identity` | No two-sided identity element | 75% | 98.8% |
| `idempotent_fails` | x·x ≠ x for some x | 75% | 96.3% |

Most size-3 magmas have all four, so a red flag alone says little about an
implication.

## Common Non-Implications

| Implication | Counterexample |
|-------------|----------------|
| Associative ⇒ commutative | `x*y = x` on {0,1} |
| Commutative ⇒ associative | `[[1,1],[1,0]]` |
| Idempotent ⇒ commutative | `x*y = x` on {0,1} |
| Medial ⇒ associative | `x*y = 1-y` on {0,1} |
| Left absorption ⇒ idempotent | `x*y = 0` on {0,1} |

## Cheatsheet Integration

### Entry Format

```json
{
  "implication": "E1 => E2",
  "status": "very_likely_false | likely_false | sometimes_false | no_counterexample_recorded",
  "counterexample_count": 42,
  "red_flags": ["non_associative", "no_identity"],
  "recommendation": "Very unlikely to be true. Red flags: non_associative, no_identity"
}
```

### Status Meanings

One valid counterexample refutes an implication. The status only reflects how
many are stored:

| Status | Stored counterexamples |
|--------|------------------------|
| `no_counterexample_recorded` | None. This is not evidence that the implication holds |
| `sometimes_false` | 1 to 10 |
| `likely_false` | 11 to 100 |
| `very_likely_false` | More than 100 |

The database does not check that a stored magma satisfies the premise and fails
the conclusion.

## Next Steps

- [ ] Fill the database from the Python search
- [ ] Check each magma against both laws when it is added
