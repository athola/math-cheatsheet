---
description: Download ETP equations and competition data files
---

# Download Competition Data

Download the required data files for the SAIR Math Distillation Challenge.

## Instructions

### 1. Equations and implication matrix
Both come from the Equational Theories Project. The matrix is about 58MB and is
needed for evaluation. Files that are already complete are kept.
```bash
make download-etp
make etp-status
```

### 2. Competition Problems (gated, requires HuggingFace auth)
The official normal.jsonl and hard.jsonl require HuggingFace authentication:
```bash
# If you have huggingface-cli with auth:
# huggingface-cli download SAIR-Foundation/STEP normal.jsonl hard.jsonl --local-dir research/data/etp/competition/

# Otherwise, generate synthetic problems from the implication matrix:
mkdir -p research/data/etp/competition
PYTHONPATH=src venv/bin/python -c "
from llm_evaluator import generate_problems
import json
problems = generate_problems(1000, 200)
with open('research/data/etp/competition/synthetic_problems.json', 'w') as f:
    json.dump(problems, f, indent=2)
print(f'Generated {len(problems)} problems')
"
```

Verify all files exist and report status. A download without authentication can save
an error message as the file, and `make evaluate-problems` reports that.
