# TLA+ Magma Specifications

Run `make tla-check` from the repository root to check `Size2Check.tla`. See
[`../README.md`](../README.md) for setup and for running TLC directly.

## Files

| File | Status | Contents |
|------|--------|----------|
| `Size2Check.tla` | Checked by TLC | Enumerates all 16 size-2 operations. Asserts how many are associative, commutative and idempotent, and that neither associativity nor idempotence implies commutativity |
| `Magma.tla` | Parses | Magma structure, algebraic properties, Cayley table |
| `Invariants.tla` | Parses | Invariants written as operators. Nothing checks them |
| `EquationChecking.tla` | Sketch | Term evaluation, equation satisfaction, common laws |
| `MagmaModel.tla` | Sketch | Example magmas of size 1 to 4 |
| `InvariantCheck.tla` | Sketch | Size-2 enumeration written as theorems |
| `TEST_MODEL.tla` | Sketch | Test cases written as theorems |
| `MagmaProperties.cfg` | Sketch | Not a valid TLC configuration |

SANY rejects the `.tla` sketches. Do not cite them as evidence that a result was
model-checked.

## Use the TLA+ Toolbox

1. Install the [TLA+ Toolbox](https://lamport.azurewebsites.net/tla/toolbox.html).
2. Open `Size2Check.tla` as a new specification.
3. Create a model with behaviour spec `Spec` and invariant `TypeOK`.
4. Run TLC. A false fact stops the run with an assumption error.

## Find a Counterexample

To refute E1 ⇒ E2, find a magma where E1 holds and E2 fails. The search over
magmas of size 2 and 3 is in Python, in `src/counterexample_generator.py`:

```bash
make find-counterexamples SIZE=3
```

## References

- TLA+ specification language: https://lamport.azurewebsites.net/tla/tla.html
- Universal algebra: Burris and Sankappanavar, *A Course in Universal Algebra*
