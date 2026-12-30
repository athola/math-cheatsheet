"""Tests for running the evaluator on a signed-in Claude account.

A small fake ``claude`` program stands in for the real one, so the subprocess
handling is exercised without a network, a login or any use of quota.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from claude_account import ClaudeAccountClient, ClaudeAccountError

pytestmark = pytest.mark.skipif(os.name != "posix", reason="uses process groups")

MODEL = "claude-test-1"

FAKE_CLAUDE = """\
#!{python}
import json, os, pathlib, subprocess, sys, time
home = pathlib.Path({home!r})
plan = json.loads((home / "plan.json").read_text())
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({{"loggedIn": plan["logged_in"]}}))
    sys.exit(0 if plan["logged_in"] else 1)
(home / "call.json").write_text(json.dumps({{
    "argv": sys.argv[1:], "cwd": os.getcwd(), "files": os.listdir("."),
    "env": dict(os.environ), "stdin": sys.stdin.buffer.read().decode("utf-8"),
}}))
if plan.get("hang"):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    (home / "child.pid").write_text(str(child.pid))
    time.sleep(60)
sys.stderr.write(plan.get("stderr", ""))
sys.stdout.write(plan["stdout"])
sys.exit(plan.get("exit", 0))
"""


def reply(**changes) -> str:
    """The fields of a real ``--output-format json`` reply that are used."""
    data = {
        "is_error": False,
        "api_error_status": None,
        "stop_reason": "end_turn",
        "result": "VERDICT: TRUE",
        "usage": {
            "input_tokens": 2,
            "cache_creation_input_tokens": 742,
            "cache_read_input_tokens": 30,
            "output_tokens": 639,
        },
        "modelUsage": {MODEL: {}},
    }
    return json.dumps({**data, **changes})


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    """Put a scripted ``claude`` first on PATH; returns a function to script it."""
    home = tmp_path / "fake"
    home.mkdir()
    program = home / "claude"
    program.write_text(FAKE_CLAUDE.format(python=sys.executable, home=str(home)))
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{home}{os.pathsep}{os.environ['PATH']}")

    def script(**plan) -> Path:
        plan = {"logged_in": True, "stdout": reply(), **plan}
        (home / "plan.json").write_text(json.dumps(plan))
        return home

    script()
    return script


def ask(client: ClaudeAccountClient, prompt: str = "question"):
    return client.messages.create(
        model=MODEL,
        max_tokens=16000,
        output_config={"effort": "medium"},
        messages=[{"role": "user", "content": prompt}],
    )


class TestSignIn:
    def test_missing_program_is_an_environment_error(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PATH", str(tmp_path))
        with pytest.raises(OSError, match="claude"):
            ClaudeAccountClient()

    def test_signed_out_is_an_environment_error(self, fake_claude):
        fake_claude(logged_in=False)
        with pytest.raises(OSError, match="claude auth login"):
            ClaudeAccountClient()


class TestRequest:
    def test_reply_has_the_shape_of_an_sdk_message(self, fake_claude):
        message = ask(ClaudeAccountClient())
        assert [(b.type, b.text) for b in message.content] == [("text", "VERDICT: TRUE")]
        assert message.stop_reason == "end_turn"

    def test_cached_input_counts_as_input(self, fake_claude):
        """Almost all input is reported as cache writes, not ``input_tokens``."""
        usage = ask(ClaudeAccountClient()).usage
        assert (usage.input_tokens, usage.output_tokens) == (774, 639)

    def test_prompt_model_and_effort_reach_the_program(self, fake_claude):
        home = fake_claude()
        ask(ClaudeAccountClient(), "x \u25c7 y = y; --model other")
        call = json.loads((home / "call.json").read_text())
        argv = call["argv"]
        assert call["stdin"] == "x \u25c7 y = y; --model other"
        assert argv[argv.index("--model") + 1] == MODEL
        assert argv[argv.index("--effort") + 1] == "medium"
        assert call["env"]["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "16000"

    def test_model_gets_no_tools_or_project_files(self, fake_claude):
        """Tools or CLAUDE.md would change what the evaluation measures."""
        home = fake_claude()
        ask(ClaudeAccountClient())
        call = json.loads((home / "call.json").read_text())
        argv = call["argv"]
        assert argv[argv.index("--tools") + 1] == ""
        assert {"--restricted", "--strict-mcp-config", "--no-session-persistence"} <= set(argv)
        assert call["files"] == []
        assert not Path(call["cwd"]).exists()

    def test_api_credentials_are_not_passed_on(self, fake_claude, monkeypatch):
        """Otherwise a stray key would be billed instead of the account."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token")
        home = fake_claude()
        ask(ClaudeAccountClient())
        env = json.loads((home / "call.json").read_text())["env"]
        assert not {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"} & set(env)


class TestFailures:
    @pytest.mark.parametrize(
        ("status", "transient"),
        [(None, True), (408, True), (429, True), (500, True), (529, True)]
        + [(400, False), (401, False), (403, False), (404, False)],
    )
    def test_api_errors(self, fake_claude, status, transient):
        fake_claude(
            exit=1, stdout=reply(is_error=True, api_error_status=status, result="went wrong")
        )
        with pytest.raises(ClaudeAccountError, match="went wrong") as info:
            ask(ClaudeAccountClient())
        assert info.value.transient is transient

    @pytest.mark.parametrize("stdout", ["", "not json", "[]"])
    def test_unreadable_output_ends_the_run(self, fake_claude, stdout):
        """For example an old version that rejects an option."""
        fake_claude(exit=1, stdout=stdout, stderr="unknown option --restricted")
        with pytest.raises(ClaudeAccountError, match="unknown option") as info:
            ask(ClaudeAccountClient())
        assert info.value.transient is False

    @pytest.mark.parametrize(
        ("used", "transient"), [({"other": {}}, False), ({MODEL: {}, "other": {}}, True)]
    )
    def test_answer_from_another_model_is_rejected(self, fake_claude, used, transient):
        fake_claude(stdout=reply(modelUsage=used))
        with pytest.raises(ClaudeAccountError, match="other") as info:
            ask(ClaudeAccountClient())
        assert info.value.transient is transient

    def test_timeout_stops_the_program_and_its_children(self, fake_claude):
        home = fake_claude(hang=True)
        with pytest.raises(ClaudeAccountError, match="2 seconds") as info:
            ask(ClaudeAccountClient(timeout=2))
        assert info.value.transient is True
        pid = (home / "child.pid").read_text()
        for _ in range(50):
            state = subprocess.run(
                ["ps", "-o", "stat=", "-p", pid], capture_output=True, text=True, check=False
            ).stdout.strip()
            if not state or state.startswith("Z"):
                return
            time.sleep(0.1)
        pytest.fail("a child process outlived the timeout")
