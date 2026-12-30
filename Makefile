# Math Cheatsheet - Equational Theories
# Formal verification grounded approach for STEP competition

SHELL := /bin/bash
.DEFAULT_GOAL := help

# CI has no venv and passes PYTHON=python.
PYTHON := venv/bin/python
PYTEST := $(PYTHON) -m pytest
RUFF := $(PYTHON) -m ruff
MYPY := $(PYTHON) -m mypy
PYTHONPATH := PYTHONPATH=src:tla/python

# Settings for single runs, for example: make competition-sim N=500 SEED=1
N ?= 50
SEED ?= 0
MIN_ACCURACY ?= 98.0
SAMPLE ?= 5000
SIZE ?= 2
LLM_SAMPLE ?= 10

# ── Core ────────────────────────────────────────────────────────

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-24s\033[0m %s\n", $$1, $$2}'

.PHONY: setup
setup: ## Set up venv and install dependencies
	python3 -m venv venv
	$(PYTHON) -m pip install --quiet -e ".[dev]"
	$(PYTHON) -m pip install --quiet pre-commit
	$(PYTHON) -m pre_commit install

.PHONY: build-rust
build-rust: ## Build Rust PyO3 extension (magma_core)
	cd rust && cargo build --release

.PHONY: install-rust
install-rust: ## Build and install Rust extension into venv
	@command -v cargo >/dev/null || { echo "error: cargo not found (install Rust toolchain)"; exit 1; }
	$(PYTHON) -m pip install --quiet maturin
	cd rust && VIRTUAL_ENV="$(CURDIR)/venv" "$(CURDIR)/$(PYTHON)" -m maturin develop --release

.PHONY: lean-check
lean-check: ## Check Lean 4 formal proofs
	@command -v lake >/dev/null || { echo "error: lake not found (install Lean with elan and put ~/.elan/bin on PATH)"; exit 1; }
	cd lean && lake build

.PHONY: lean-coverage
lean-coverage: ## Report which Lean declarations still have unfinished proofs (LIVE)
	$(PYTHONPATH) $(PYTHON) src/lean_coverage.py

# ── Quality ─────────────────────────────────────────────────────

.PHONY: test
test: ## Run all tests
	$(PYTHONPATH) $(PYTEST) -v

.PHONY: test-quick
test-quick: ## Run the fast tests and stop at the first failure
	$(PYTHONPATH) $(PYTEST) -x -q -m "not slow and not cross_language"

.PHONY: test-property
test-property: ## Run property-based invariant tests (Hypothesis)
	$(PYTHONPATH) $(PYTEST) -v -m property

.PHONY: test-cross-language
test-cross-language: ## Run cross-language consistency tests (Python, Rust and Lean)
	$(PYTHONPATH) $(PYTEST) -v -m cross_language

.PHONY: test-rust
test-rust: ## Run Rust proptest invariant tests
	cd rust && cargo test --release -- --nocapture

.PHONY: test-invariants
test-invariants: test-property test-cross-language test-rust ## Run all invariant tests

.PHONY: lint
lint: ## Lint Python source with ruff
	$(RUFF) check src/ tests/ scripts/ experiments/ tla/python/

.PHONY: format
format: ## Auto-format Python source with ruff
	$(RUFF) format src/ tests/ scripts/ experiments/ tla/python/
	$(RUFF) check --fix src/ tests/ scripts/ experiments/ tla/python/

.PHONY: typecheck
typecheck: ## Run mypy type checking
	$(PYTHONPATH) $(MYPY) src/ --ignore-missing-imports

.PHONY: check
check: lint typecheck test test-rust ## Run all quality gates (lint + typecheck + test + rust)

.PHONY: pre-commit
pre-commit: ## Run pre-commit hooks on all files
	$(PYTHON) -m pre_commit run --all-files

.PHONY: pre-commit-install
pre-commit-install: ## Install pre-commit git hooks
	$(PYTHON) -m pre_commit install

# ── Data ────────────────────────────────────────────────────────

.PHONY: generate-data
generate-data: ## Generate synthetic equations and problems in build/synthetic
	$(PYTHON) scripts/generate_synthetic_data.py --output-dir build/synthetic

.PHONY: parse-data
parse-data: ## Parse and validate equation/problem data (LIVE)
	$(PYTHONPATH) $(PYTHON) src/parsers.py

# ── Cheatsheet Test Harness ────────────────────────────────────
# Five validation angles, all dogfoodable independently.

HARNESS := $(PYTHONPATH) $(PYTHON) -m src.cheatsheet_harness
CHEATSHEET ?= cheatsheet/final.txt

.PHONY: harness
harness: ## Run full cheatsheet validation harness (all 5 angles)
	$(HARNESS) all $(CHEATSHEET)

.PHONY: harness-compliance
harness-compliance: ## Check cheatsheet size, encoding, format (LIVE)
	$(HARNESS) compliance $(CHEATSHEET)

.PHONY: harness-structure
harness-structure: ## Validate cheatsheet content structure (LIVE)
	$(HARNESS) structure $(CHEATSHEET)

.PHONY: harness-accuracy
harness-accuracy: ## Test decision procedure on known problems (LIVE)
	$(HARNESS) accuracy $(CHEATSHEET)

.PHONY: harness-regression
harness-regression: ## Cross-version quality comparison (LIVE)
	$(HARNESS) regression $(CHEATSHEET)

.PHONY: harness-competition
harness-competition: ## Simulate competition evaluation format (LIVE)
	$(HARNESS) competition $(CHEATSHEET)

.PHONY: competition-sim
competition-sim: ## Run end-to-end competition simulation (#24)
	$(PYTHONPATH) $(PYTHON) scripts/competition_sim.py --n $(N) --seed $(SEED) --out build/competition_sim.json

.PHONY: accuracy-gate
accuracy-gate: ## Enforce accuracy threshold (regression #23)
	$(PYTHONPATH) $(PYTHON) scripts/check_accuracy_gate.py --threshold $(MIN_ACCURACY)

.PHONY: test-harness
test-harness: ## Run harness pytest suite
	$(PYTHONPATH) $(PYTEST) tests/test_cheatsheet_harness.py -v

# ── Legacy Validation (LIVE) ──────────────────────────────────

.PHONY: validate-cheatsheet
validate-cheatsheet: ## Validate cheatsheet v1 against known implications (LIVE)
	$(PYTHONPATH) $(PYTHON) experiments/validation/validate_cheatsheet.py

.PHONY: validate-v2
validate-v2: ## Validate cheatsheet v2 rules (LIVE)
	$(PYTHONPATH) $(PYTHON) experiments/validation/validate_v2.py

.PHONY: validate-formal
validate-formal: ## Run formal verification checks (LIVE)
	$(PYTHONPATH) $(PYTHON) experiments/validation/formal_validation.py

.PHONY: validate-all
validate-all: harness validate-cheatsheet validate-v2 validate-formal ## Run all validation (harness + legacy)

# ── Evaluation (LIVE) ───────────────────────────────────────────

.PHONY: evaluate-matrix
evaluate-matrix: ## Score all 22 million pairs by phase and category; takes minutes (LIVE)
	$(PYTHONPATH) $(PYTHON) src/competition_evaluator.py

.PHONY: evaluate-problems
evaluate-problems: ## Score the competition problem files (LIVE)
	$(PYTHONPATH) $(PYTHON) src/competition_evaluator.py --mode competition

.PHONY: analyze-errors
analyze-errors: ## Group the procedure's errors by pattern on SAMPLE pairs (LIVE)
	$(PYTHONPATH) $(PYTHON) scripts/analyze_errors.py --sample $(SAMPLE)

.PHONY: find-counterexamples
find-counterexamples: ## Search all magmas up to SIZE for counterexamples (LIVE)
	$(PYTHONPATH) $(PYTHON) src/counterexample_generator.py --size $(SIZE)

.PHONY: evaluate-llm
evaluate-llm: ## Ask Claude LLM_SAMPLE questions; uses your Claude plan's quota (LIVE)
	$(PYTHONPATH) $(PYTHON) src/llm_evaluator.py --sample $(LLM_SAMPLE) --output build/llm_eval_results.json

.PHONY: download-etp
download-etp: ## Download ETP equation data from GitHub
	$(PYTHONPATH) $(PYTHON) scripts/download_etp_data.py

.PHONY: etp-status
etp-status: ## Print ETP dataset stats (equations, matrix, classifications)
	@$(PYTHONPATH) $(PYTHON) -c "\
	from etp_equations import ETPDataset; \
	ds = ETPDataset(); \
	s = ds.summary(); \
	print('=== ETP Dataset Status ==='); \
	print(f'Equations:  {s[\"total_equations\"]}'); \
	print(f'Matrix:     {s[\"matrix_shape\"][0]}x{s[\"matrix_shape\"][1]}'); \
	print(); \
	print('Oracle classification:'); \
	[print(f'  {k}: {v}') for k, v in sorted(s['classification_counts'].items())]; \
	print(); \
	print('Structural classification:'); \
	[print(f'  {k}: {v}') for k, v in sorted(s['structural_counts'].items())]; \
	"

# ── Demo (LIVE - dogfooding) ────────────────────────────────────

.PHONY: demo-magmas
demo-magmas: ## Generate and inspect all size-2 magmas (LIVE)
	@echo "=== Magma Generation Demo (LIVE) ==="
	$(PYTHONPATH) $(PYTHON) tla/python/tla_bridge.py

.PHONY: demo-properties
demo-properties: ## Count magma properties across size-2 and size-3 (LIVE)
	@echo "=== Magma Property Census (LIVE) ==="
	$(PYTHONPATH) $(PYTHON) scripts/demo.py --mode properties

.PHONY: demo-counterexamples
demo-counterexamples: ## Find counterexamples to classic non-implications (LIVE)
	@echo "=== Counterexample Search Demo (LIVE) ==="
	$(PYTHONPATH) $(PYTHON) scripts/demo.py --mode counterexamples

.PHONY: demo-cheatsheet
demo-cheatsheet: ## Check every cheatsheet version against the competition rules (LIVE)
	@echo "=== Cheatsheet Analysis (LIVE) ==="
	@set -e; for f in cheatsheet/*.txt; do \
		$(HARNESS) compliance "$$f"; \
	done

.PHONY: demo
demo: demo-magmas demo-properties demo-counterexamples demo-cheatsheet ## Run all demos (LIVE)

# ── TLA+ Model Checking ───────────────────────────────────────────

.PHONY: tla-setup
tla-setup: ## Download TLA+ tools (tla2tools.jar)
	bash scripts/setup_tla_tools.sh

.PHONY: tla-check
tla-check: ## Run TLC on the size-2 magma specification
	$(PYTHON) scripts/run_tla_checks.py

.PHONY: tla-check-verbose
tla-check-verbose: ## Run TLC with verbose output
	$(PYTHON) scripts/run_tla_checks.py --verbose

# ── Clean ───────────────────────────────────────────────────────

.PHONY: clean
clean: ## Remove build artifacts and caches
	find . -type d -name __pycache__ -not -path './venv/*' -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .hypothesis -exec rm -rf {} + 2>/dev/null || true
	rm -rf build/ dist/ *.egg-info/
