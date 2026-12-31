"""Shared configuration constants for the math-cheatsheet project."""

from __future__ import annotations

# Competition constraint: cheatsheet byte limit
MAX_CHEATSHEET_BYTES = 10_240

# LLM evaluation cache versioning — bump when the schema or the key changes
EVAL_CACHE_VERSION = 3

# Approximate pricing for cost estimates (USD per token, Claude Opus 5.6 API pricing)
PRICE_INPUT_PER_TOKEN = 4.0 / 1_000_000  # $4 per 1M input tokens
PRICE_OUTPUT_PER_TOKEN = 20.0 / 1_000_000  # $20 per 1M output tokens

# The competition's prompt: the wording a model sees around the cheatsheet.
EVAL_PROMPT = """\
You are a mathematician specializing in equational theories of magmas.
Your task is to determine whether Equation 1 ({equation1}) implies \
Equation 2 ({equation2}) over all magmas.
{cheatsheet}
Output format (use exact headers without any additional text or formatting):
VERDICT: must be exactly TRUE or FALSE (in the same line).
REASONING: must be non-empty.
PROOF: required if VERDICT is TRUE, empty otherwise.
COUNTEREXAMPLE: required if VERDICT is FALSE, empty otherwise.
"""
