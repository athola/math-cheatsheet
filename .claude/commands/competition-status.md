---
description: Show competition cheatsheet status - size, accuracy, and readiness
---

# Competition Status

Report the current state of the SAIR Math Distillation Challenge submission.

## Check these items:

### 1. Cheatsheet size
```bash
size=$(wc -c < cheatsheet/competition-v1.txt)
echo "Cheatsheet: $size / 10240 bytes ($(echo "scale=1; $size * 100 / 10240" | bc)%)"
if [ "$size" -le 10240 ]; then echo "SIZE: PASS"; else echo "SIZE: FAIL"; fi
```

### 2. Data availability
```bash
echo "Equations: $(wc -l < research/data/etp/equations.txt) (need 4694)"
if [ -f research/data/etp/implications.csv ]; then
    echo "Implications matrix: present ($(du -h research/data/etp/implications.csv | cut -f1))"
else
    echo "Implications matrix: MISSING (run /download-competition-data)"
fi
```

### 3. Accuracy metrics
Measure these now, because figures copied into this file go out of date. Both
need the implication matrix.
```bash
make evaluate-problems   # competition problem files
make accuracy-gate       # random sample of the matrix, without oracle labels
```
The README's Status table has the figures for the full matrix. They score the
decision procedure. They do not measure an LLM reading the cheatsheet.

### 4. Key stats
- Collapse equations: 1496 / 4694 (31.9%)
- Decision procedure phases: listed in the README under "Decision Procedure"
- Stage 1 deadline: April 20, 2026

### 5. Remaining improvements
- LLM testing (needs a signed-in Claude account or ANTHROPIC_API_KEY)
- HuggingFace official problems (needs auth)

Report all of the above clearly.
