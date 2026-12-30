"""Evaluate the cheatsheet with a real LLM (Claude).

Sends the competition prompt template with the cheatsheet and equation pairs,
then parses the LLM's VERDICT response to measure real-world accuracy.

Usage:
    python src/llm_evaluator.py [--sample N] [--model MODEL] [--backend account|api]

By default the questions run on the Claude account that Claude Code is signed
in to (``claude auth login``) and count against its plan. ``--backend api``
uses the Anthropic API instead; it needs ``pip install anthropic`` and
``ANTHROPIC_API_KEY``, and is billed to that key.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import random
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from claude_account import ClaudeAccountClient, ClaudeAccountError
from config import (
    EVAL_CACHE_VERSION as CACHE_VERSION,
)
from config import (
    PRICE_INPUT_PER_TOKEN,
    PRICE_OUTPUT_PER_TOKEN,
)
from etp_equations import ETPEquations
from implication_oracle import ImplicationOracle
from metrics_utils import update_confusion

try:
    import anthropic
except ImportError:
    anthropic = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-6"
BACKENDS = ("account", "api")
DEFAULT_BACKEND = "account"

# Set on every request, because Claude Code and the API can differ in defaults.
EFFORT = "medium"
# Thinking counts towards this limit, so it is far above the length of an answer.
MAX_TOKENS = 16_000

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


def compute_cache_key(
    cheatsheet: str,
    equation_1: str,
    equation_2: str,
    *,
    model: str,
    backend: str = DEFAULT_BACKEND,
) -> str:
    """Compute a deterministic cache key for one question put to one model.

    The model, effort, backend and prompt template are part of the key because
    an answer from another model, or to another prompt, is not an answer to
    this one. The backend counts because Claude Code adds a note to the prompt.
    """
    template_hash = hashlib.sha256(EVAL_PROMPT.encode("utf-8")).hexdigest()
    blob = "\x00".join((model, EFFORT, backend, template_hash, cheatsheet, equation_1, equation_2))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class EvalCache:
    """Persistent cache for LLM evaluation results.

    Stores results under :func:`compute_cache_key` so that repeated
    evaluations of the same model with the same cheatsheet skip API calls.
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._entries: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        """Load existing cache from disk, or start fresh.

        Emits a warning via ``logging`` when a file is present but unreadable
        (corrupt JSON) or version-mismatched. Silently discarding the cache
        was a debugging foot-gun (regression #43).
        """
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise TypeError(f"Expected a JSON object, got {type(data).__name__}")
            if data.get("version") != CACHE_VERSION:
                logger.warning(
                    "Eval cache at %s has version %r, expected %r; discarding.",
                    self._path,
                    data.get("version"),
                    CACHE_VERSION,
                )
                return
            entries = data.get("entries")
            if entries is None:
                logger.warning("Eval cache at %s has no 'entries' key; starting fresh.", self._path)
                return
            self._entries = entries
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning(
                "Eval cache at %s is corrupt (%s); starting fresh.",
                self._path,
                exc.__class__.__name__,
            )
            return

    def get(self, key: str) -> dict | None:
        """Retrieve a copy of a cached entry, or None on miss."""
        entry = self._entries.get(key)
        return dict(entry) if entry is not None else None

    def put(self, key: str, entry: dict) -> None:
        """Store an entry in the cache (in memory)."""
        self._entries[key] = entry

    def get_stats(self) -> dict:
        """Compute aggregate token usage stats."""
        total_in = sum(e.get("input_tokens", 0) for e in self._entries.values())
        total_out = sum(e.get("output_tokens", 0) for e in self._entries.values())
        cost = total_in * PRICE_INPUT_PER_TOKEN + total_out * PRICE_OUTPUT_PER_TOKEN
        return {
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
            "total_cost_estimate_usd": round(cost, 6),
        }

    def save(self) -> None:
        """Persist cache to disk atomically.

        Writes to a sibling ``.tmp`` file first and then ``os.replace``s it
        into place. That way a crash mid-write leaves the previous good cache
        intact instead of truncating it (regression #43).

        An empty cache is not written: it holds nothing worth keeping and
        would overwrite a file that ``_load`` discarded.
        """
        if not self._entries:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "version": CACHE_VERSION,
            "entries": self._entries,
            "stats": self.get_stats(),
        }
        tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp_path, self._path)


def load_cheatsheet(path: str = "cheatsheet/competition-v1.txt") -> str:
    return Path(path).read_text(encoding="utf-8")


# Models often wrap the keyword in markdown, e.g. ``**VERDICT:** TRUE``.
_VERDICT_LINE_RE = re.compile(r"^[\s>#*_`-]*VERDICT[\s*_`]*:(.*)$", re.IGNORECASE | re.MULTILINE)

# The value must start with the whole word, so "NOT TRUE" and "UNTRUE" do not
# count. The last lookahead rejects an echo of the instructions ("TRUE or FALSE").
_VERDICT_VALUE_RE = re.compile(
    r"[\s*_`]*(TRUE|FALSE)(?![A-Z0-9])(?![\s*_`]*(?:/|\||or\b))", re.IGNORECASE
)


def parse_verdict(response: str) -> bool | None:
    """Extract TRUE/FALSE verdict from LLM response.

    When there are several VERDICT lines the last one counts, because a model
    that quotes the format or changes its mind states its answer last.

    Returns ``None`` in two distinct failure modes (regression #52):

    * **No VERDICT line at all** — the LLM omitted the format. Silent: this
      can occur when the function is called on the wrong section of a
      response (e.g. cheatsheet body), so warning would be noisy.
    * **VERDICT line present, value unparseable** — the LLM produced a
      malformed verdict (e.g. "VERDICT: MAYBE" or "VERDICT:"). This is an
      LLM compliance failure that should be visible in logs; emits a
      ``logging.WARNING`` so debugging is possible without rerunning.
    """
    values = _VERDICT_LINE_RE.findall(response)
    if not values:
        return None
    match = _VERDICT_VALUE_RE.match(values[-1])
    if match is None:
        logger.warning(
            "parse_verdict: VERDICT line present but unparseable;"
            " expected TRUE or FALSE in the value."
        )
        return None
    return match.group(1).upper() == "TRUE"


def _is_transient_api_error(exc: Exception) -> bool:
    """Whether the run can skip this problem and carry on with the next one.

    Uses ``isinstance`` because the SDK raises subclasses such as
    ``InternalServerError`` and ``OverloadedError``. A rejected key, request
    or model name would fail for every problem, so those end the run.
    """
    if isinstance(exc, ClaudeAccountError):
        return exc.transient
    if anthropic is None or not isinstance(exc, anthropic.APIError):
        return False
    return not isinstance(
        exc,
        (
            anthropic.AuthenticationError,
            anthropic.BadRequestError,
            anthropic.NotFoundError,
            anthropic.PermissionDeniedError,
        ),
    )


def _llm_call(
    client: Any,
    model: str,
    prob: dict,
    cheatsheet: str,
    cache: EvalCache | None,
    cache_key: str,
) -> tuple[bool | None, str, int, int]:
    """Ask the model, store in cache, rate-limit. Returns (predicted, text, in_tok, out_tok)."""
    prompt = EVAL_PROMPT.format(
        equation1=prob["equation_1"],
        equation2=prob["equation_2"],
        cheatsheet=cheatsheet,
    )
    response = client.messages.create(
        model=model,
        max_tokens=MAX_TOKENS,
        output_config={"effort": EFFORT},
        messages=[{"role": "user", "content": prompt}],
    )
    # Thinking comes back as blocks of its own, before the text.
    text = "".join(block.text for block in response.content if block.type == "text")
    predicted = None
    if response.stop_reason != "end_turn":
        logger.warning("Reply to problem %s ended early: %s", prob["id"], response.stop_reason)
    elif (predicted := parse_verdict(text)) is None:
        # parse_verdict stays silent when there is no VERDICT line, but here
        # the text is always a full reply, so that is a compliance failure.
        logger.warning("No usable verdict in the reply to problem %s", prob["id"])
    in_tok = response.usage.input_tokens
    out_tok = response.usage.output_tokens
    if cache is not None and predicted is not None:
        cache.put(
            cache_key,
            {
                "predicted": predicted,
                "response_text": text,
                "model": model,
                "timestamp": datetime.now(UTC).isoformat(),
                "input_tokens": in_tok,
                "output_tokens": out_tok,
            },
        )
    time.sleep(0.5)
    return predicted, text, in_tok, out_tok


def _resolve_from_cache(cache: EvalCache | None, cache_key: str) -> tuple[bool | None, str] | None:
    """Return (predicted, text) from cache, or None on miss."""
    if cache is None:
        return None
    entry = cache.get(cache_key)
    if entry is None:
        return None
    return entry["predicted"], entry["response_text"]


def _make_client(backend: str) -> Any:
    """Return a client for *backend*, or raise ``OSError`` if it is not set up."""
    if backend == "account":
        return ClaudeAccountClient()
    if anthropic is None:
        raise OSError(
            "anthropic SDK not installed. Run `pip install anthropic`"
            " or pass a pre-configured client to evaluate_with_llm."
        )
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key or api_key.startswith("your_"):
        raise OSError(
            "ANTHROPIC_API_KEY environment variable is not set."
            " Run `export ANTHROPIC_API_KEY=sk-ant-...` before invoking,"
            " or pass a pre-configured client to evaluate_with_llm."
        )
    return anthropic.Anthropic(api_key=api_key)


def evaluate_with_llm(
    problems: list[dict],
    cheatsheet: str,
    model: str = DEFAULT_MODEL,
    max_problems: int | None = None,
    cache: EvalCache | None = None,
    client: Any | None = None,
    backend: str = DEFAULT_BACKEND,
) -> dict:
    """Evaluate problems by asking a Claude model.

    Args:
        problems: List of problem dicts with equation_1, equation_2, answer.
        cheatsheet: The cheatsheet text to include in prompts.
        model: Anthropic model identifier.
        max_problems: Limit number of problems evaluated.
        cache: Optional EvalCache instance. Pass None to skip caching.
        client: Optional pre-configured Anthropic client (for testing).
        backend: "account" for the signed-in Claude account, "api" for the
            Anthropic API. With *client*, it only labels the results.
    """
    if backend not in BACKENDS:
        raise ValueError(f"backend must be one of {BACKENDS}, got {backend!r}")
    if client is None:
        client = _make_client(backend)

    if max_problems:
        problems = problems[:max_problems]

    counts: dict[str, int] = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    api_errors = 0
    unparseable = 0
    cache_hits = 0
    cache_misses = 0
    run_input_tokens = 0
    run_output_tokens = 0
    results_log: list[dict] = []

    for i, prob in enumerate(problems):
        cache_key = compute_cache_key(
            cheatsheet, prob["equation_1"], prob["equation_2"], model=model, backend=backend
        )

        cached = _resolve_from_cache(cache, cache_key)
        if cached is not None:
            cache_hits += 1
            predicted, text = cached
            source = "CACHE"
            in_tok = out_tok = 0
        else:
            cache_misses += 1
            try:
                predicted, text, in_tok, out_tok = _llm_call(
                    client, model, prob, cheatsheet, cache, cache_key
                )
            except Exception as exc:
                if _is_transient_api_error(exc):
                    logger.error("LLM API error on problem %s: %s", prob["id"], exc)
                    api_errors += 1
                    continue
                logger.exception("Cannot continue after problem %s", prob["id"])
                raise
            source = backend.upper()
            run_input_tokens += in_tok
            run_output_tokens += out_tok

        actual = prob["answer"]
        results_log.append(
            {
                "id": prob["id"],
                "equation_1": prob["equation_1"],
                "equation_2": prob["equation_2"],
                "actual": actual,
                "predicted": predicted,
                "correct": predicted == actual,
                "difficulty": prob.get("difficulty", "unknown"),
            }
        )

        if predicted is None:
            unparseable += 1
        else:
            update_confusion(counts, predicted, actual)

        status = "OK" if predicted == actual else "WRONG" if predicted is not None else "ERR"
        print(
            f"  [{i + 1}/{len(problems)}] {status} "
            f"E{prob.get('equation_1_id', '?')} => E{prob.get('equation_2_id', '?')} "
            f"actual={actual} pred={predicted} ({source})"
        )

    tp, fp, tn, fn = counts["tp"], counts["fp"], counts["tn"], counts["fn"]
    total = tp + fp + tn + fn
    accuracy = (tp + tn) / total if total > 0 else 0.0

    return {
        "accuracy": accuracy,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "errors": api_errors + unparseable,
        "api_errors": api_errors,
        "unparseable": unparseable,
        "attempted": len(problems),
        "total": total,
        "model": model,
        "backend": backend,
        "results": results_log,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "token_usage": {
            "input_tokens": run_input_tokens,
            "output_tokens": run_output_tokens,
        },
    }


def generate_problems(n_normal: int = 50, n_hard: int = 10) -> list[dict]:
    """Generate problems from the implication matrix."""
    eqs = ETPEquations("research/data/etp/equations.txt")
    oracle = ImplicationOracle("research/data/etp/implications.csv")
    n_eq = oracle.num_equations
    collapse_ids = set(i for i in range(1, n_eq + 1) if oracle.is_collapse(i))

    problems: list[dict] = []
    random.seed(2026)

    # Normal problems
    while len(problems) < n_normal:
        h = random.randint(1, n_eq)
        t = random.randint(1, n_eq)
        if h == t:
            continue
        actual = oracle.query(h, t)
        if actual is None:
            continue
        problems.append(
            {
                "id": len(problems) + 1,
                "equation_1": eqs[h].text,
                "equation_2": eqs[t].text,
                "equation_1_id": h,
                "equation_2_id": t,
                "answer": actual,
                "difficulty": "normal",
            }
        )

    # Hard problems (non-collapse, similar structure)
    while len(problems) < n_normal + n_hard:
        h = random.randint(1, n_eq)
        t = random.randint(1, n_eq)
        if h == t or h in collapse_ids or h == 1:
            continue
        actual = oracle.query(h, t)
        if actual is None:
            continue
        if eqs[h].var_count == eqs[t].var_count:
            problems.append(
                {
                    "id": len(problems) + 1,
                    "equation_1": eqs[h].text,
                    "equation_2": eqs[t].text,
                    "equation_1_id": h,
                    "equation_2_id": t,
                    "answer": actual,
                    "difficulty": "hard",
                }
            )

    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate cheatsheet with LLM")
    parser.add_argument("--sample", type=int, default=60, help="Number of problems")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Full model name")
    parser.add_argument(
        "--backend",
        choices=BACKENDS,
        default=DEFAULT_BACKEND,
        help="Signed-in Claude account, or the API with ANTHROPIC_API_KEY (default: account)",
    )
    parser.add_argument("--cheatsheet", default="cheatsheet/competition-v1.txt")
    parser.add_argument("--output", default="research/data/etp/llm_eval_results.json")
    parser.add_argument("--no-cache", action="store_true", help="Bypass cache, force all API calls")
    parser.add_argument(
        "--cache-file",
        default="experiments/eval_cache.json",
        help="Path to cache file (default: experiments/eval_cache.json)",
    )
    args = parser.parse_args()

    print(f"Loading cheatsheet: {args.cheatsheet}")
    cheatsheet = load_cheatsheet(args.cheatsheet)
    print(f"Cheatsheet size: {len(cheatsheet)} bytes")

    # Set up cache
    cache: EvalCache | None = None
    if not args.no_cache:
        cache = EvalCache(args.cache_file)
        print(f"Cache: {args.cache_file}")
    else:
        print("Cache: disabled (--no-cache)")

    print(f"\nGenerating {args.sample} problems...")
    n_hard = max(1, args.sample // 6)
    n_normal = args.sample - n_hard
    problems = generate_problems(n_normal, n_hard)
    print(f"Generated {len(problems)} problems")

    print(f"\nEvaluating with {args.model} (backend: {args.backend})...")
    try:
        result = evaluate_with_llm(
            problems, cheatsheet, args.model, args.sample, cache=cache, backend=args.backend
        )
    except OSError as exc:
        # Library raises; CLI translates to a process exit (#51).
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        # Every cached reply was paid for, so keep them even if the run aborts.
        if cache is not None:
            cache.save()

    print(f"\n{'=' * 50}")
    print(f"RESULTS ({args.model})")
    print(f"{'=' * 50}")
    if result["total"] > 0:
        correct = result["tp"] + result["tn"]
        print(f"Accuracy: {result['accuracy']:.2%} ({correct}/{result['total']})")
    print(f"  TP={result['tp']} FP={result['fp']} TN={result['tn']} FN={result['fn']}")
    print(f"  Coverage: {result['total']}/{result['attempted']} problems scored")
    print(f"  API errors: {result['api_errors']}, unparseable replies: {result['unparseable']}")

    # Cache hit reporting
    print(f"  Cache: {result['cache_hits']} hits, {result['cache_misses']} misses")

    # Token usage summary
    tok = result["token_usage"]
    if tok["input_tokens"] > 0 or tok["output_tokens"] > 0:
        cost = (
            tok["input_tokens"] * PRICE_INPUT_PER_TOKEN
            + tok["output_tokens"] * PRICE_OUTPUT_PER_TOKEN
        )
        print(
            f"  Tokens (this run): {tok['input_tokens']} in + {tok['output_tokens']} out "
            f"(~${cost:.4f} at API prices)"
        )

    if cache is not None:
        stats = cache.get_stats()
        print(
            f"  Tokens (all time): {stats['total_input_tokens']} in + "
            f"{stats['total_output_tokens']} out "
            f"(~${stats['total_cost_estimate_usd']:.4f} at API prices)"
        )

    if result["total"] == 0:
        print("ERROR: no problem was scored; accuracy is undefined.", file=sys.stderr)
        sys.exit(1)

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(f"\nResults saved to {args.output}")


if __name__ == "__main__":
    main()
