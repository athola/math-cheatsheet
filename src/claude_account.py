"""Ask Claude through the account that Claude Code is signed in to.

``ClaudeAccountClient`` offers the one call of the Anthropic SDK that
``llm_evaluator`` makes, ``client.messages.create``, but runs it with the
``claude`` program. Usage then counts against that account's plan, and no API
key is needed.

Each question is a new conversation with no tools, settings, plugins or
CLAUDE.md. Claude Code still adds a short note of its own (the date, the
platform, an empty working directory and the account's email address), so
the prompt is close to, but not the same as, the one sent through the API.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
from types import SimpleNamespace
from typing import Any

# Replaces Claude Code's own long system prompt.
SYSTEM_PROMPT = "Answer the user's message in the format it asks for."

# With one of these set, ``claude`` would use it instead of the account.
_API_CREDENTIALS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


class ClaudeAccountError(Exception):
    """A question got no usable reply.

    ``transient`` tells whether the next question may still succeed.
    """

    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


class ClaudeAccountClient:
    """Stand-in for ``anthropic.Anthropic`` that uses the signed-in account."""

    def __init__(self, timeout: float = 600.0) -> None:
        """Raise ``OSError`` if ``claude`` is missing or signed out."""
        program = shutil.which("claude")
        if program is None:
            raise OSError(
                "The `claude` program was not found. Install Claude Code and run"
                " `claude auth login`, or use the API backend."
            )
        self._program = program
        self._timeout = timeout
        self._env = {k: v for k, v in os.environ.items() if k not in _API_CREDENTIALS}
        if not self._signed_in():
            raise OSError(
                "Claude Code is not signed in. Run `claude auth login`, or use the API backend."
            )
        self.messages = SimpleNamespace(create=self._create)

    def _signed_in(self) -> bool:
        status = subprocess.run(
            [self._program, "auth", "status"],
            capture_output=True,
            encoding="utf-8",
            env=self._env,
            timeout=60,
            check=False,
        )
        try:
            return json.loads(status.stdout)["loggedIn"] is True
        except (ValueError, KeyError, TypeError):
            return False

    def _create(
        self,
        *,
        model: str,
        max_tokens: int,
        messages: list[dict[str, str]],
        output_config: dict[str, str],
    ) -> SimpleNamespace:
        [message] = messages
        command = [self._program, "--print", "--output-format", "json"]
        command += ["--model", model, "--effort", output_config["effort"]]
        command += ["--system-prompt", SYSTEM_PROMPT, "--tools", "", "--restricted"]
        command += ["--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"]
        env = {**self._env, "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(max_tokens)}
        stdout, stderr = self._run(command, message["content"], env)

        try:
            reply = json.loads(stdout)
            failed = reply["is_error"]
        except (ValueError, KeyError, TypeError) as exc:
            detail = (stderr or stdout).strip()[:500]
            raise ClaudeAccountError(
                f"`claude` gave no readable reply: {detail}", transient=False
            ) from exc
        if failed:
            status = reply.get("api_error_status")
            raise ClaudeAccountError(
                f"{reply.get('result')} (status {status})", transient=_is_transient(status)
            )
        _check_model(model, reply["modelUsage"])

        usage = reply["usage"]
        # Claude Code caches the prompt, so ``input_tokens`` alone is about 2.
        input_tokens = (
            usage["input_tokens"]
            + usage["cache_creation_input_tokens"]
            + usage["cache_read_input_tokens"]
        )
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=reply["result"])],
            stop_reason=reply["stop_reason"],
            usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=usage["output_tokens"]),
        )

    def _run(self, command: list[str], prompt: str, env: dict[str, str]) -> tuple[str, str]:
        # An empty directory, so that no project's CLAUDE.md is picked up.
        with tempfile.TemporaryDirectory(prefix="claude-eval-") as empty:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
                cwd=empty,
                env=env,
                start_new_session=True,
            )
            try:
                return process.communicate(prompt, timeout=self._timeout)
            except BaseException as exc:
                # Its own session keeps Ctrl-C from reaching it, so stop it here.
                _kill_group(process)
                if isinstance(exc, subprocess.TimeoutExpired):
                    raise ClaudeAccountError(
                        f"no reply within {self._timeout:g} seconds", transient=True
                    ) from exc
                raise


def _is_transient(status: int | None) -> bool:
    """No status means that no reply came back, for example without a network."""
    return status is None or status in (408, 409, 429) or status >= 500


def _check_model(model: str, used: dict[str, Any]) -> None:
    """Reject a reply that another model wrote, wholly or in part."""
    if set(used) == {model}:
        return
    raise ClaudeAccountError(
        f"asked for {model} but {', '.join(sorted(used)) or 'no model'} answered;"
        " use the model's full name",
        # If the right model took part, a one-off fallback is the likely cause.
        transient=model in used,
    )


def _kill_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()
