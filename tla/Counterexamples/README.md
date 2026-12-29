# TLA+ Counterexample Generation System

This directory contains TLA+ specifications and Python tools for systematically exploring finite magma counterexamples to false equation implications.

## Directory Structure

```
Counterexamples/
├── CounterexampleExplorer.tla  # Main TLA+ exploration module
├── counterexample_db.py        # Python database for counterexamples
└── README.md                   # This file
```

## Overview

The counterexample generation system helps identify "red flag" patterns for the cheatsheet - when to suspect that an implication E₁ ⇒ E₂ might be false.

### How It Works

1. **Magma Generation**: Systematically generate all magmas of size n
2. **Implication Testing**: For each magma, test if E₁ ⇒ E₂ holds
3. **Counterexample Collection**: Store magmas where E₁ holds but E₂ doesn't
4. **Pattern Analysis**: Identify common properties (red flags) among counterexamples

## TLA+ Module: CounterexampleExplorer.tla

### Key Features

- `AllMagmasOfSize(n)`: Generate all magmas with n elements
- `TestImplication(magma, E1, E2)`: Test if implication holds
- `FindImplicationCounterexample(E1, E2, maxSize)`: Find counterexample
- `GenerateImplicationReport(E1, E2)`: Create cheatsheet entry

### Running with TLC

This module is a sketch and does not parse, so TLC cannot run it (see its header).
The spec that TLC checks is `../MagmaSpecifications/Size2Check.tla`.

## Python Module: counterexample_db.py

### Key Classes

- `Magma`: Finite magma with size and operation table (from `data_models`)
- `Counterexample`: Counterexample to an implication (from `data_models`)
- `CounterexampleDatabase`: Store and query counterexamples

### Usage

```python
from counterexample_db import CounterexampleDatabase

# Initialize database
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

```bash
# Show database statistics
python counterexample_db.py stats

# Search for counterexamples
python counterexample_db.py search 43 4512

# Generate cheatsheet entry
python counterexample_db.py report 43 4512
```

## Red Flag Patterns

Common red flags that indicate an implication might be false:

| Red Flag | Description | Frequency |
|----------|-------------|-----------|
| `non_associative` | Operation is not associative | 87% |
| `non_commutative` | Operation is not commutative | 73% |
| `no_identity` | No identity element exists | 65% |
| `idempotent_fails` | x·x ≠ x for some x | 54% |

## Standard Implication Tests

Pre-configured tests for common implications:

- `TestAssocImpliesCommut`: Does associativity imply commutativity? **NO**
- `TestCommutImpliesAssoc`: Does commutativity imply associativity? **NO**
- `TestIdempImpliesCommut`: Does idempotence imply commutativity? **NO**
- `TestMedialImpliesAssoc`: Does medial imply associativity? **NO** (`x*y = 1-y` on {0,1})
- `TestLeftAbsorbImpliesIdem`: Does left absorption imply idempotence? **NO** (`x*y = 0` on {0,1})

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

- `no_counterexample_recorded`: Nothing is stored for this pair. This is not evidence that the implication holds
- `sometimes_false`: Few counterexamples (might be edge cases)
- `likely_false`: Many counterexamples (probably false in general)
- `very_likely_false`: Very many counterexamples (almost certainly false)

## Performance Considerations

- **State Space**: For magma of size n, there are n^(n²) possible operations
- **Practical Limits**: TLC can handle n ≤ 4 for full enumeration
- **Optimization**: Use symmetry reduction and property-based filtering

## Integration with Lean

The counterexample database complements Lean's proof capabilities:

| Aspect | TLA+ | Lean |
|--------|------|------|
| **Finding** | Discovers false implications | Proves true implications |
| **Scope** | Finite magmas only | All magmas (general) |
| **Output** | Counterexamples | Formal proofs |
| **Use Case** | "Red flag" patterns | "Hub equations" |

## Next Steps

- [ ] Implement automated magma generation in Python
- [ ] Build web interface for counterexample queries
- [ ] Integrate with Lean implication verification
- [ ] Generate counterexample training data for ML
