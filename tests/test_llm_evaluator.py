"""Tests for llm_evaluator module.

Every reply comes from a fake client, so no test needs a key or the network.
"""

import json
import logging
import random
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import llm_evaluator
from claude_account import ClaudeAccountError
from config import EVAL_CACHE_VERSION
from implication_oracle import ImplicationOracle
from llm_evaluator import (
    DEFAULT_MODEL,
    EvalCache,
    compute_cache_key,
    load_cheatsheet,
    parse_verdict,
)


@pytest.fixture(autouse=True)
def no_real_account(monkeypatch):
    """Keep these tests off a developer's signed-in Claude account."""

    def refuse():
        raise AssertionError("a test tried to use the real Claude account")

    monkeypatch.setattr(llm_evaluator, "ClaudeAccountClient", refuse)


class TestParseVerdict:
    """Test verdict extraction from LLM response text."""

    def test_true_verdict(self):
        response = "VERDICT: TRUE\nREASONING: Self-implication."
        assert parse_verdict(response) is True

    def test_false_verdict(self):
        response = "VERDICT: FALSE\nREASONING: Counterexample exists."
        assert parse_verdict(response) is False

    def test_case_insensitive(self):
        assert parse_verdict("verdict: true\nreasoning: ...") is True
        assert parse_verdict("Verdict: False\nReasoning: ...") is False

    def test_verdict_with_extra_whitespace(self):
        assert parse_verdict("VERDICT:   TRUE  \nREASONING: ...") is True
        assert parse_verdict("VERDICT:  FALSE  \nREASONING: ...") is False

    def test_verdict_with_surrounding_text(self):
        response = (
            "Let me analyze this.\nVERDICT: TRUE\nREASONING: Tautology target.\nPROOF: Trivial.\n"
        )
        assert parse_verdict(response) is True

    @pytest.mark.parametrize(
        "response",
        ["No verdict here.", "", "VERDICT:\nREASONING: ...", "VERDICT: MAYBE\nREASONING: ..."],
        ids=["no-verdict", "empty", "no-value", "unexpected-value"],
    )
    def test_reply_without_a_verdict_is_not_an_answer(self, response):
        """Given a reply that names neither TRUE nor FALSE, When parsed, Then it gives None."""
        assert parse_verdict(response) is None

    def test_multiple_verdict_lines_returns_last(self):
        """A model that quotes the format first gives its answer last."""
        assert parse_verdict("VERDICT: TRUE\nVERDICT: FALSE\n") is False
        assert parse_verdict("VERDICT: TRUE or FALSE\nVERDICT: TRUE\n") is True

    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            ("VERDICT: NOT TRUE", None),
            ("VERDICT: UNTRUE", None),
            ("VERDICT: TRUE or FALSE", None),
            ("VERDICT: TRUE/FALSE", None),
            ("VERDICT: **TRUE** or **FALSE**", None),
            ("VERDICT: must be exactly TRUE or FALSE (in the same line).", None),
            ("VERDICT: FALSE (it is not TRUE that H implies T)", False),
            ("VERDICT: TRUE.", True),
        ],
    )
    def test_only_a_leading_whole_word_counts(self, line: str, expected: bool | None):
        assert parse_verdict(line) is expected

    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            ("**VERDICT:** TRUE", True),
            ("**VERDICT: FALSE**", False),
            ("**VERDICT**: **FALSE**", False),
            ("## VERDICT: TRUE", True),
            ("- `VERDICT: TRUE`", True),
            ("__VERDICT:__ _TRUE_", True),
        ],
    )
    def test_markdown_around_the_keyword_is_accepted(self, line: str, expected: bool):
        assert parse_verdict(line) is expected


class TestEvaluateWithLLMEnvironmentErrors:
    """Library-level errors must raise, not call sys.exit (#51).

    ``evaluate_with_llm`` lived in a library module but used ``sys.exit(1)``
    when the SDK was unavailable or the API key was missing. That makes
    the function unusable from a notebook or test that expects exceptions
    to surface; it should raise ``EnvironmentError`` and let the CLI
    layer translate to an exit code.
    """

    def _make_problems(self):
        return [
            {
                "id": 1,
                "equation_1": "x * y = y * x",
                "equation_2": "x * x = x",
                "equation_1_id": 10,
                "equation_2_id": 20,
                "answer": True,
                "difficulty": "normal",
            },
        ]

    def test_missing_api_key_raises_environment_error(self, monkeypatch):
        """Missing ANTHROPIC_API_KEY must raise EnvironmentError (not sys.exit)."""
        # The ``anthropic`` SDK is an optional extra (``[llm]``); CI installs
        # only ``[dev]``. Pin it to a truthy sentinel so the SDK-missing branch
        # is bypassed and the API-key branch is the one under test.
        monkeypatch.setattr(llm_evaluator, "anthropic", object())
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        with pytest.raises(EnvironmentError, match="ANTHROPIC_API_KEY"):
            llm_evaluator.evaluate_with_llm(self._make_problems(), "cheatsheet", backend="api")

    def test_placeholder_api_key_raises_environment_error(self, monkeypatch):
        """A literal-placeholder ``your_*`` key must be rejected too."""
        monkeypatch.setattr(llm_evaluator, "anthropic", object())
        monkeypatch.setenv("ANTHROPIC_API_KEY", "your_key_here")
        with pytest.raises(EnvironmentError, match="ANTHROPIC_API_KEY"):
            llm_evaluator.evaluate_with_llm(self._make_problems(), "cheatsheet", backend="api")

    def test_missing_anthropic_module_raises_environment_error(self, monkeypatch):
        """Without the anthropic SDK installed, library users get an exception."""
        # Set a valid-looking key so we get past the env-var check; then patch
        # the SDK to None so the import fallback fires.
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        monkeypatch.setattr(llm_evaluator, "anthropic", None)
        with pytest.raises(EnvironmentError, match="anthropic"):
            llm_evaluator.evaluate_with_llm(self._make_problems(), "cheatsheet", backend="api")


class TestParseVerdictWarnings:
    """Pin warning emission for the ambiguous-verdict failure mode (#52).

    ``parse_verdict`` returns ``None`` for two distinct cases:
    (a) the response has no VERDICT line at all (the LLM did not follow
        the format),
    (b) a VERDICT line is present but its value is neither TRUE nor FALSE
        (the LLM produced an unparseable verdict — an LLM compliance
        failure that should be visible in logs).
    Case (b) must emit ``logger.warning`` so silent compliance failures
    can be detected; case (a) must not (it is the non-VERDICT side of a
    response, e.g. cheatsheet text being parsed).
    """

    def test_no_verdict_line_does_not_warn(self, caplog):
        with caplog.at_level(logging.WARNING, logger="llm_evaluator"):
            assert parse_verdict("Some explanatory text without the keyword.") is None
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert warnings == []

    def test_unparseable_verdict_value_warns(self, caplog):
        with caplog.at_level(logging.WARNING, logger="llm_evaluator"):
            assert parse_verdict("VERDICT: MAYBE\nREASONING: ambiguous") is None
        assert any(
            record.levelno == logging.WARNING and "verdict" in record.message.lower()
            for record in caplog.records
        ), f"Expected WARNING about unparseable verdict; got: {caplog.text}"

    def test_empty_verdict_value_warns(self, caplog):
        with caplog.at_level(logging.WARNING, logger="llm_evaluator"):
            assert parse_verdict("VERDICT:\nREASONING: blank") is None
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) >= 1

    def test_valid_verdict_does_not_warn(self, caplog):
        with caplog.at_level(logging.WARNING, logger="llm_evaluator"):
            assert parse_verdict("VERDICT: TRUE\nREASONING: yes") is True
            assert parse_verdict("VERDICT: FALSE\nREASONING: no") is False
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert warnings == []


class TestLoadCheatsheet:
    def test_loads_file(self, tmp_path: Path):
        cheatsheet = tmp_path / "test.txt"
        cheatsheet.write_text("cheatsheet content", encoding="utf-8")
        result = load_cheatsheet(str(cheatsheet))
        assert result == "cheatsheet content"

    def test_file_not_found_raises(self):
        with pytest.raises(FileNotFoundError):
            load_cheatsheet("/nonexistent/path.txt")


class TestComputeCacheKey:
    """Test cache key generation from cheatsheet + equation pair."""

    def test_deterministic(self):
        """Same inputs always produce the same key."""
        key1 = compute_cache_key("cheatsheet", "eq1", "eq2", model="m")
        key2 = compute_cache_key("cheatsheet", "eq1", "eq2", model="m")
        assert key1 == key2

    def test_different_inputs_different_keys(self):
        """Different inputs produce different keys."""
        key1 = compute_cache_key("cheatsheet", "eq1", "eq2", model="m")
        key2 = compute_cache_key("cheatsheet", "eq1", "eq3", model="m")
        assert key1 != key2

    def test_key_is_hex_sha256(self):
        """Key should be a valid 64-char hex string (sha256)."""
        key = compute_cache_key("cs", "a", "b", model="m")
        assert len(key) == 64
        int(key, 16)  # should not raise

    def test_cheatsheet_change_changes_key(self):
        """Changing cheatsheet content changes the key."""
        key1 = compute_cache_key("v1", "eq1", "eq2", model="m")
        key2 = compute_cache_key("v2", "eq1", "eq2", model="m")
        assert key1 != key2

    def test_order_matters(self):
        """eq1/eq2 order matters (implication is directional)."""
        key1 = compute_cache_key("cs", "a", "b", model="m")
        key2 = compute_cache_key("cs", "b", "a", model="m")
        assert key1 != key2

    def test_model_changes_key(self):
        assert compute_cache_key("cs", "a", "b", model="m1") != compute_cache_key(
            "cs", "a", "b", model="m2"
        )

    def test_backend_changes_key(self):
        """Claude Code adds its own note to the prompt, the API does not."""
        keys = {
            compute_cache_key("cs", "eq1", "eq2", model="m", backend=backend)
            for backend in ("account", "api")
        }
        assert len(keys) == 2

    def test_effort_changes_key(self, monkeypatch):
        before = compute_cache_key("cs", "eq1", "eq2", model="m")
        monkeypatch.setattr(llm_evaluator, "EFFORT", "low")
        assert compute_cache_key("cs", "eq1", "eq2", model="m") != before

    def test_prompt_template_changes_key(self, monkeypatch):
        """Editing the prompt must not reuse answers to the old prompt."""
        before = compute_cache_key("cs", "a", "b", model="m")
        monkeypatch.setattr(llm_evaluator, "EVAL_PROMPT", "New prompt {equation1}")
        assert compute_cache_key("cs", "a", "b", model="m") != before


class TestEvalCache:
    """Test the evaluation cache for persistence and retrieval."""

    def test_empty_cache(self, tmp_path: Path):
        """New cache has no entries."""
        cache = EvalCache(tmp_path / "cache.json")
        assert cache.get("nonexistent") is None

    def test_put_and_get(self, tmp_path: Path):
        """Can store and retrieve an entry."""
        cache = EvalCache(tmp_path / "cache.json")
        entry = {
            "predicted": True,
            "response_text": "VERDICT: TRUE",
            "model": "test-model",
            "timestamp": "2026-04-09T00:00:00",
            "input_tokens": 100,
            "output_tokens": 50,
        }
        cache.put("abc123", entry)
        result = cache.get("abc123")
        assert result is not None
        assert result["predicted"] is True
        assert result["input_tokens"] == 100

    def test_persistence_across_instances(self, tmp_path: Path):
        """Cache survives being saved and reloaded."""
        cache_path = tmp_path / "cache.json"
        cache1 = EvalCache(cache_path)
        cache1.put(
            "key1",
            {
                "predicted": False,
                "response_text": "VERDICT: FALSE",
                "model": "m",
                "timestamp": "t",
                "input_tokens": 10,
                "output_tokens": 5,
            },
        )
        cache1.save()

        # Load a fresh instance
        cache2 = EvalCache(cache_path)
        result = cache2.get("key1")
        assert result is not None
        assert result["predicted"] is False

    def test_stats_tracking(self, tmp_path: Path):
        """Stats accumulate token counts."""
        cache = EvalCache(tmp_path / "cache.json")
        cache.put(
            "k1",
            {
                "predicted": True,
                "response_text": "r",
                "model": "m",
                "timestamp": "t",
                "input_tokens": 100,
                "output_tokens": 50,
            },
        )
        cache.put(
            "k2",
            {
                "predicted": False,
                "response_text": "r",
                "model": "m",
                "timestamp": "t",
                "input_tokens": 200,
                "output_tokens": 80,
            },
        )
        stats = cache.get_stats()
        assert stats["total_input_tokens"] == 300
        assert stats["total_output_tokens"] == 130

    def test_cost_estimate(self, tmp_path: Path):
        """Stats include a cost estimate."""
        cache = EvalCache(tmp_path / "cache.json")
        cache.put(
            "k1",
            {
                "predicted": True,
                "response_text": "r",
                "model": "m",
                "timestamp": "t",
                "input_tokens": 1000,
                "output_tokens": 500,
            },
        )
        stats = cache.get_stats()
        # 1000 tokens at $4 and 500 at $20 per million
        assert stats["total_cost_estimate_usd"] == pytest.approx(0.014)

    def test_save_creates_file(self, tmp_path: Path):
        """save() writes a valid JSON file."""
        cache_path = tmp_path / "subdir" / "cache.json"
        cache = EvalCache(cache_path)
        cache.put(
            "k",
            {
                "predicted": True,
                "response_text": "r",
                "model": "m",
                "timestamp": "t",
                "input_tokens": 1,
                "output_tokens": 1,
            },
        )
        cache.save()
        assert cache_path.exists()
        data = json.loads(cache_path.read_text())
        assert data["version"] == EVAL_CACHE_VERSION
        assert "k" in data["entries"]
        assert "stats" in data

    def test_cache_version_mismatch_resets(self, tmp_path: Path, caplog):
        """If cache file has wrong version, start fresh AND warn (regression #50).

        Pre-revision tests only checked ``cache.get("old") is None`` — that
        passes even if the ``logger.warning`` line is removed. caplog pins
        the warning emission so silent reset can no longer regress.
        """
        cache_path = tmp_path / "cache.json"
        cache_path.write_text(json.dumps({"version": 99, "entries": {"old": {}}}))
        with caplog.at_level(logging.WARNING, logger="llm_evaluator"):
            cache = EvalCache(cache_path)
        assert cache.get("old") is None
        # Warning must mention the version so users know why the cache was discarded.
        assert any(
            record.levelno == logging.WARNING and "version" in record.message.lower()
            for record in caplog.records
        ), f"Expected WARNING about version mismatch; got: {caplog.text}"

    def test_corrupt_file_handled(self, tmp_path: Path, caplog):
        """Corrupt JSON file doesn't crash, starts fresh AND warns (regression #50)."""
        cache_path = tmp_path / "cache.json"
        cache_path.write_text("not valid json{{{")
        with caplog.at_level(logging.WARNING, logger="llm_evaluator"):
            cache = EvalCache(cache_path)
        assert cache.get("any") is None
        # Warning must mention "corrupt" so root cause is visible in logs.
        assert any(
            record.levelno == logging.WARNING and "corrupt" in record.message.lower()
            for record in caplog.records
        ), f"Expected WARNING about corrupt cache; got: {caplog.text}"

    def test_missing_entries_key_handled(self, tmp_path: Path, caplog):
        """Cache file missing the 'entries' key warns and resets."""
        cache_path = tmp_path / "cache.json"
        cache_path.write_text(json.dumps({"version": EVAL_CACHE_VERSION}))  # no 'entries'
        with caplog.at_level(logging.WARNING, logger="llm_evaluator"):
            cache = EvalCache(cache_path)
        assert cache.get("any") is None
        assert any(
            record.levelno == logging.WARNING and "entries" in record.message.lower()
            for record in caplog.records
        ), f"Expected WARNING about missing entries; got: {caplog.text}"


def test_empty_cache_does_not_overwrite_a_discarded_file(tmp_path: Path):
    """An aborted run must not wipe the paid replies in an older cache file."""
    path = tmp_path / "cache.json"
    old = json.dumps({"version": 1, "entries": {"old": {"predicted": True}}})
    path.write_text(old)
    EvalCache(path).save()
    assert path.read_text() == old


class TestEvaluateWithLLMCaching:
    """Test that evaluate_with_llm integrates with cache."""

    def _make_mock_response(self, text: str, input_tokens: int = 100, output_tokens: int = 50):
        """Create a mock Anthropic API response."""
        mock_resp = MagicMock()
        mock_resp.content = [SimpleNamespace(type="text", text=text)]
        mock_resp.stop_reason = "end_turn"
        mock_resp.usage = MagicMock(input_tokens=input_tokens, output_tokens=output_tokens)
        return mock_resp

    def _make_problems(self):
        return [
            {
                "id": 1,
                "equation_1": "x * y = y * x",
                "equation_2": "x * x = x",
                "equation_1_id": 10,
                "equation_2_id": 20,
                "answer": True,
                "difficulty": "normal",
            },
            {
                "id": 2,
                "equation_1": "x * (y * z) = (x * y) * z",
                "equation_2": "x * y = x",
                "equation_1_id": 30,
                "equation_2_id": 40,
                "answer": False,
                "difficulty": "normal",
            },
        ]

    @patch("llm_evaluator.time.sleep")
    def test_cache_miss_calls_api(self, mock_sleep, tmp_path):
        """On cache miss, API is called and result is cached."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._make_mock_response(
            "VERDICT: TRUE\nREASONING: trivial"
        )

        cache = EvalCache(tmp_path / "cache.json")
        problems = self._make_problems()[:1]

        result = llm_evaluator.evaluate_with_llm(
            problems, "cheatsheet", cache=cache, client=mock_client
        )

        assert mock_client.messages.create.call_count == 1
        assert result["total"] == 1

    def test_cache_hit_skips_api(self, tmp_path):
        """On cache hit, API is NOT called."""
        problems = self._make_problems()[:1]
        cheatsheet = "cheatsheet"
        cache = EvalCache(tmp_path / "cache.json")

        # Pre-populate cache
        key = compute_cache_key(
            cheatsheet,
            problems[0]["equation_1"],
            problems[0]["equation_2"],
            model=DEFAULT_MODEL,
        )
        cache.put(
            key,
            {
                "predicted": True,
                "response_text": "VERDICT: TRUE\nREASONING: cached",
                "model": DEFAULT_MODEL,
                "timestamp": "2026-04-09T00:00:00",
                "input_tokens": 100,
                "output_tokens": 50,
            },
        )

        mock_client = MagicMock()
        result = llm_evaluator.evaluate_with_llm(
            problems, cheatsheet, cache=cache, client=mock_client
        )

        assert mock_client.messages.create.call_count == 0
        assert result["total"] == 1
        assert result["cache_hits"] == 1

    @patch("llm_evaluator.time.sleep")
    def test_cache_is_not_shared_between_models(self, mock_sleep, tmp_path):
        """A reply from one model must not be reported as another model's."""
        client = MagicMock()
        client.messages.create.side_effect = [
            self._make_mock_response("VERDICT: TRUE"),
            self._make_mock_response("VERDICT: FALSE"),
        ]
        cache = EvalCache(tmp_path / "cache.json")
        problems = self._make_problems()[:1]

        first = llm_evaluator.evaluate_with_llm(problems, "cs", "model-a", None, cache, client)
        second = llm_evaluator.evaluate_with_llm(problems, "cs", "model-b", None, cache, client)

        assert first["results"][0]["predicted"] is True
        assert second["cache_hits"] == 0
        assert second["results"][0]["predicted"] is False

    @patch("llm_evaluator.time.sleep")
    def test_reply_without_verdict_logs_the_problem_id(self, mock_sleep, caplog):
        client = MagicMock()
        client.messages.create.return_value = self._make_mock_response("I am not sure.")
        problems = [{**self._make_problems()[0], "id": "problem-77"}]
        with caplog.at_level(logging.WARNING, logger="llm_evaluator"):
            result = llm_evaluator.evaluate_with_llm(problems, "cs", client=client)
        assert "problem-77" in caplog.text
        assert result["unparseable"] == 1
        assert result["api_errors"] == 0

    @patch("llm_evaluator.time.sleep")
    def test_no_cache_flag_bypasses(self, mock_sleep):
        """When cache=None, every problem hits the API."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._make_mock_response(
            "VERDICT: FALSE\nREASONING: counter"
        )

        problems = self._make_problems()

        result = llm_evaluator.evaluate_with_llm(
            problems, "cheatsheet", cache=None, client=mock_client
        )

        assert mock_client.messages.create.call_count == 2
        assert result["cache_hits"] == 0

    @patch("llm_evaluator.time.sleep")
    def test_mixed_hits_and_misses(self, mock_sleep, tmp_path):
        """Some problems cached, others need API calls."""
        problems = self._make_problems()
        cheatsheet = "cheatsheet"
        cache = EvalCache(tmp_path / "cache.json")

        # Cache only the first problem
        key = compute_cache_key(
            cheatsheet,
            problems[0]["equation_1"],
            problems[0]["equation_2"],
            model=DEFAULT_MODEL,
        )
        cache.put(
            key,
            {
                "predicted": True,
                "response_text": "VERDICT: TRUE\nREASONING: cached",
                "model": DEFAULT_MODEL,
                "timestamp": "2026-04-09T00:00:00",
                "input_tokens": 100,
                "output_tokens": 50,
            },
        )

        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._make_mock_response(
            "VERDICT: FALSE\nREASONING: counter"
        )

        result = llm_evaluator.evaluate_with_llm(
            problems, cheatsheet, cache=cache, client=mock_client
        )

        # Only 1 API call (second problem)
        assert mock_client.messages.create.call_count == 1
        assert result["cache_hits"] == 1
        assert result["cache_misses"] == 1
        assert result["total"] == 2

    @patch("llm_evaluator.time.sleep")
    def test_token_usage_in_result(self, mock_sleep, tmp_path):
        """Result includes token usage summary."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._make_mock_response(
            "VERDICT: TRUE\nREASONING: ok", input_tokens=150, output_tokens=75
        )

        problems = self._make_problems()[:1]
        cache = EvalCache(tmp_path / "cache.json")

        result = llm_evaluator.evaluate_with_llm(
            problems, "cheatsheet", cache=cache, client=mock_client
        )

        assert result["token_usage"]["input_tokens"] == 150
        assert result["token_usage"]["output_tokens"] == 75


@pytest.fixture
def fake_sdk(monkeypatch):
    """Stand-in for the SDK's exception tree; CI does not install the SDK.

    The API raises subclasses of ``APIStatusError``, never that class itself.
    """

    class APIError(Exception):
        pass

    names = ("InternalServerError", "AuthenticationError", "BadRequestError")
    names += ("NotFoundError", "PermissionDeniedError")
    status_error = type("APIStatusError", (APIError,), {})
    sdk = SimpleNamespace(
        APIError=APIError,
        APIConnectionError=type("APIConnectionError", (APIError,), {}),
        **{name: type(name, (status_error,), {}) for name in names},
    )
    monkeypatch.setattr(llm_evaluator, "anthropic", sdk)
    return sdk


class TestEvaluateWithLLMAPIErrors:
    """Regression #43: API errors must increment ``errors`` and not crash."""

    def _make_problems(self):
        return [
            {
                "id": 1,
                "equation_1": "x * y = y * x",
                "equation_2": "x * x = x",
                "equation_1_id": 10,
                "equation_2_id": 20,
                "answer": True,
                "difficulty": "normal",
            },
        ]

    @patch("llm_evaluator.time.sleep")
    def test_api_exception_counts_as_error_and_continues(
        self, mock_sleep: MagicMock, tmp_path: Path, fake_sdk
    ):
        """A raised Anthropic SDK error on one problem doesn't break the loop."""
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = fake_sdk.InternalServerError(
            "simulated upstream 503"
        )

        cache = EvalCache(tmp_path / "cache.json")
        problems = self._make_problems()

        try:
            result = llm_evaluator.evaluate_with_llm(
                problems, "cheatsheet", cache=cache, client=mock_client
            )
        except fake_sdk.APIError as exc:
            pytest.fail(f"a server error ended the run: {exc!r}")

        # One problem, one API call attempted, exception caught → error tally.
        assert mock_client.messages.create.call_count == 1
        assert result["errors"] >= 1
        # On exception we skip classification, so tp+fp+tn+fn may be zero.
        assert result["tp"] + result["fp"] + result["tn"] + result["fn"] == 0

    @patch("llm_evaluator.time.sleep")
    def test_api_exception_does_not_poison_cache(
        self, mock_sleep: MagicMock, tmp_path: Path, fake_sdk
    ):
        """Failed API calls must not write a partial/garbage entry to the cache."""
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = fake_sdk.APIConnectionError("boom")

        cache_path = tmp_path / "cache.json"
        cache = EvalCache(cache_path)

        llm_evaluator.evaluate_with_llm(
            self._make_problems(), "cheatsheet", cache=cache, client=mock_client
        )
        cache.save()

        reloaded = EvalCache(cache_path)
        assert reloaded._entries == {}, "A failed API call leaked an entry into the persisted cache"

    @pytest.mark.parametrize(
        "name",
        ["AuthenticationError", "BadRequestError", "NotFoundError", "PermissionDeniedError"],
    )
    def test_error_that_would_repeat_ends_the_run(self, name: str, fake_sdk):
        """A rejected key or model name fails on every problem, so stop at once."""
        client = MagicMock()
        client.messages.create.side_effect = getattr(fake_sdk, name)("rejected")
        with pytest.raises(getattr(fake_sdk, name)):
            llm_evaluator.evaluate_with_llm(self._make_problems(), "cs", client=client)

    def test_unrelated_exception_is_raised(self, fake_sdk):
        client = MagicMock()
        client.messages.create.side_effect = KeyError("bug")
        with pytest.raises(KeyError):
            llm_evaluator.evaluate_with_llm(self._make_problems(), "cs", client=client)

    @pytest.mark.parametrize(
        ("status", "transient"),
        [(500, True), (503, True), (529, True), (429, True), (400, False), (401, False)],
    )
    def test_real_sdk_errors(self, status: int, transient: bool):
        """
        Scenario: The SDK maps an HTTP status to its own exception, without a network
        Given a server that answers with an error status
        When a problem is evaluated
        Then a transient error skips the problem and any other ends the run
        """
        anthropic = pytest.importorskip("anthropic")
        # The SDK's own HTTP client. Not skipped when missing: with the SDK
        # installed, that means the SDK has changed clients again.
        import httpx2

        transport = httpx2.MockTransport(lambda _req: httpx2.Response(status, json={}))
        client = anthropic.Anthropic(
            api_key="test", max_retries=0, http_client=httpx2.Client(transport=transport)
        )
        if transient:
            result = llm_evaluator.evaluate_with_llm(self._make_problems(), "cs", client=client)
            assert result["api_errors"] == 1
        else:
            with pytest.raises(anthropic.APIStatusError):
                llm_evaluator.evaluate_with_llm(self._make_problems(), "cs", client=client)


class TestReplies:
    """What counts as an answer."""

    PROBLEM = {"id": 1, "equation_1": "x = y", "equation_2": "x = x", "answer": True}

    def _evaluate(self, monkeypatch, content, stop_reason="end_turn", cache=None):
        monkeypatch.setattr(llm_evaluator.time, "sleep", lambda _s: None)
        client = MagicMock()
        client.messages.create.return_value = SimpleNamespace(
            content=content,
            stop_reason=stop_reason,
            usage=SimpleNamespace(input_tokens=1, output_tokens=1),
        )
        result = llm_evaluator.evaluate_with_llm([self.PROBLEM], "cs", cache=cache, client=client)
        return result, client.messages.create.call_args.kwargs

    def test_thinking_before_the_answer_is_skipped(self, monkeypatch):
        content = [
            SimpleNamespace(type="thinking", thinking="VERDICT: FALSE"),
            SimpleNamespace(type="text", text="VERDICT: TRUE"),
        ]
        result, _ = self._evaluate(monkeypatch, content)
        assert result["results"][0]["predicted"] is True

    @pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
    def test_unfinished_reply_is_not_an_answer(self, monkeypatch, tmp_path, stop_reason, caplog):
        """A cut-off reply can hold a verdict that the rest would have changed."""
        cache = EvalCache(tmp_path / "cache.json")
        content = [SimpleNamespace(type="text", text="VERDICT: TRUE")]
        result, _ = self._evaluate(monkeypatch, content, stop_reason, cache)
        assert (result["total"], result["unparseable"]) == (0, 1)
        assert cache._entries == {}
        assert stop_reason in caplog.text

    def test_request_leaves_room_for_thinking(self, monkeypatch):
        """Thinking counts towards max_tokens, so 1024 cut answers off."""
        content = [SimpleNamespace(type="text", text="VERDICT: TRUE")]
        _, request = self._evaluate(monkeypatch, content)
        assert request["model"] == DEFAULT_MODEL
        assert request["max_tokens"] >= 16000
        assert request["output_config"] == {"effort": llm_evaluator.EFFORT}


class TestBackend:
    """Who runs, and pays for, the questions."""

    PROBLEM = TestReplies.PROBLEM

    def test_account_is_the_default_even_with_a_key(self, monkeypatch):
        client = MagicMock()
        client.messages.create.side_effect = ClaudeAccountError("limit reached", transient=True)
        monkeypatch.setattr(llm_evaluator, "ClaudeAccountClient", lambda: client)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        result = llm_evaluator.evaluate_with_llm([self.PROBLEM], "cs")
        assert result["backend"] == "account"
        assert result["api_errors"] == 1

    def test_lasting_account_error_ends_the_run(self):
        client = MagicMock()
        client.messages.create.side_effect = ClaudeAccountError("no such model", transient=False)
        with pytest.raises(ClaudeAccountError):
            llm_evaluator.evaluate_with_llm([self.PROBLEM], "cs", client=client)

    def test_unknown_backend_is_rejected(self):
        with pytest.raises(ValueError, match="backend"):
            llm_evaluator.evaluate_with_llm([self.PROBLEM], "cs", backend="accuont")


class TestMain:
    """The command line: exit codes, coverage report and cache saving."""

    @pytest.fixture
    def run_main(self, monkeypatch, tmp_path):
        """Run main() on two problems; returns the output and cache paths."""
        cheatsheet = tmp_path / "cs.txt"
        cheatsheet.write_text("cs", encoding="utf-8")
        problems = [
            {"id": i, "equation_1": "x = y", "equation_2": f"x = x{i}", "answer": True}
            for i in (1, 2)
        ]
        monkeypatch.setattr(llm_evaluator, "generate_problems", lambda *_a: problems)
        monkeypatch.setattr(llm_evaluator.time, "sleep", lambda _s: None)
        paths = SimpleNamespace(out=tmp_path / "out.json", cache=tmp_path / "cache.json")
        argv = [
            "llm_evaluator",
            "--backend",
            "api",
            "--cheatsheet",
            str(cheatsheet),
            "--sample",
            "2",
        ]
        argv += ["--output", str(paths.out), "--cache-file", str(paths.cache)]
        monkeypatch.setattr("sys.argv", argv)
        return paths

    def _use_client(self, monkeypatch, fake_sdk, side_effect):
        client = MagicMock()
        client.messages.create.side_effect = side_effect
        fake_sdk.Anthropic = lambda **_kw: client
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    def _reply(self, text: str):
        usage = SimpleNamespace(input_tokens=1, output_tokens=1)
        content = [SimpleNamespace(type="text", text=text)]
        return SimpleNamespace(content=content, usage=usage, stop_reason="end_turn")

    def test_environment_error_exits_one(self, run_main, monkeypatch, capsys):
        def fail(*_a, **_kw):
            raise OSError("ANTHROPIC_API_KEY is not set")

        monkeypatch.setattr(llm_evaluator, "evaluate_with_llm", fail)
        code = None
        try:
            llm_evaluator.main()
        except SystemExit as exc:
            code = exc.code
        except Exception as exc:  # e.g. carrying on without a result
            pytest.fail(f"main() did not exit cleanly: {exc!r}")
        assert code == 1
        assert "ANTHROPIC_API_KEY" in capsys.readouterr().err

    def test_reports_the_cheatsheet_size_in_bytes(
        self, run_main, monkeypatch, fake_sdk, capsys, tmp_path
    ):
        """The competition limit is in bytes, and ``◇`` takes three of them."""
        sheet = tmp_path / "symbols.txt"
        sheet.write_text("x ◇ y", encoding="utf-8")
        monkeypatch.setattr("sys.argv", [*sys.argv, "--cheatsheet", str(sheet)])
        self._use_client(monkeypatch, fake_sdk, [self._reply("VERDICT: TRUE")] * 2)
        llm_evaluator.main()
        assert "Cheatsheet size: 7 bytes" in capsys.readouterr().out

    def test_paid_replies_are_saved_when_the_run_aborts(self, run_main, monkeypatch, fake_sdk):
        replies = [self._reply("VERDICT: TRUE"), fake_sdk.AuthenticationError("revoked")]
        self._use_client(monkeypatch, fake_sdk, replies)
        with pytest.raises(fake_sdk.AuthenticationError):
            llm_evaluator.main()
        assert run_main.cache.exists(), "the first reply was paid for but not saved"
        assert len(EvalCache(run_main.cache)._entries) == 1

    def test_exits_one_when_every_call_fails(self, run_main, monkeypatch, fake_sdk, capsys):
        errors = [fake_sdk.InternalServerError("overloaded")] * 2
        self._use_client(monkeypatch, fake_sdk, errors)
        code = 0
        try:
            llm_evaluator.main()
        except SystemExit as exc:
            code = exc.code
        out = capsys.readouterr().out
        assert code == 1
        assert "Coverage: 0/2" in out
        assert "API errors: 2, unparseable replies: 0" in out
        assert "Accuracy" not in out
        assert not run_main.out.exists()

    def test_partial_failure_reports_coverage(self, run_main, monkeypatch, fake_sdk, capsys):
        replies = [self._reply("VERDICT: TRUE"), fake_sdk.InternalServerError("overloaded")]
        self._use_client(monkeypatch, fake_sdk, replies)
        llm_evaluator.main()
        out = capsys.readouterr().out
        assert "Coverage: 1/2" in out
        assert "Accuracy: 100.00% (1/1)" in out
        assert json.loads(run_main.out.read_text())["api_errors"] == 1

    def test_input_and_output_tokens_have_their_own_price(
        self, run_main, monkeypatch, fake_sdk, capsys
    ):
        """Given two replies of 1000 tokens in and 500 out, When run, Then the cost is $0.028."""
        reply = self._reply("VERDICT: TRUE")
        reply.usage = SimpleNamespace(input_tokens=1000, output_tokens=500)
        self._use_client(monkeypatch, fake_sdk, [reply] * 2)
        llm_evaluator.main()
        out = capsys.readouterr().out
        assert "Tokens (this run): 2000 in + 1000 out (~$0.0280 at API prices)" in out

    def test_a_correct_false_counts_as_correct(self, run_main, monkeypatch, fake_sdk, capsys):
        """
        Scenario: One right and one wrong FALSE verdict
        Given a false and a true implication
        When the model answers FALSE to both
        Then the accuracy is 50% and the tokens of both replies are shown
        """
        problems = [
            {"id": i, "equation_1": "x = y", "equation_2": f"x = x{i}", "answer": i == 2}
            for i in (1, 2)
        ]
        monkeypatch.setattr(llm_evaluator, "generate_problems", lambda *_a: problems)
        self._use_client(monkeypatch, fake_sdk, [self._reply("VERDICT: FALSE")] * 2)
        llm_evaluator.main()
        out = capsys.readouterr().out
        assert "Accuracy: 50.00% (1/2)" in out
        assert "Tokens (all time): 2 in + 2 out" in out
        assert "[1/2] OK " in out
        assert "[2/2] WRONG " in out
        result = json.loads(run_main.out.read_text())
        assert (result["tn"], result["fn"], result["accuracy"]) == (1, 1, 0.5)


class TestGenerateProblems:
    """The problems sent to the model are drawn from the implication matrix."""

    @pytest.fixture
    def generate(self, equations_file, oracle_csv, tmp_path, monkeypatch):
        """Use the five shared laws, and leave the global random state alone."""
        folder = tmp_path / "research" / "data" / "etp"
        folder.mkdir(parents=True)
        equations_file.rename(folder / "equations.txt")
        oracle_csv.rename(folder / "implications.csv")
        monkeypatch.chdir(tmp_path)
        state = random.getstate()
        yield llm_evaluator.generate_problems
        random.setstate(state)

    def test_problems_carry_the_answer_of_the_matrix(self, generate):
        """
        Scenario: Draw normal and hard problems
        Given five laws and their matrix
        When 20 normal and 5 hard problems are drawn
        Then each has its laws, its answer and its difficulty
        """
        problems = generate(20, 5)
        oracle = ImplicationOracle("research/data/etp/implications.csv")
        laws = Path("research/data/etp/equations.txt").read_text(encoding="utf-8").splitlines()
        assert [p["id"] for p in problems] == list(range(1, 26))
        assert [p["difficulty"] for p in problems] == ["normal"] * 20 + ["hard"] * 5
        for p in problems:
            h, t = p["equation_1_id"], p["equation_2_id"]
            assert h != t
            assert (p["equation_1"], p["equation_2"]) == (laws[h - 1], laws[t - 1])
            assert p["answer"] is oracle.query(h, t)
        assert {p["answer"] for p in problems} == {True, False}

    def test_hard_problems_leave_out_the_easy_hypotheses(self, generate):
        """Given E1 (x = x) and E2 (collapse), When hard ones are drawn, Then neither is used."""
        pairs = {(p["equation_1_id"], p["equation_2_id"]) for p in generate(0, 40)}
        assert pairs == {(3, 2), (3, 4), (4, 2), (4, 3)}

    def test_every_run_draws_the_same_problems(self, generate):
        """Given a fixed seed, When drawn twice, Then the results can be compared."""
        assert generate(10, 3) == generate(10, 3)
