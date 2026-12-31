"""The local pre-commit hooks must report the exit status of the tests they run.

Each hook's ``entry`` is run as written in .pre-commit-config.yaml, against stub
``venv/bin/python`` and ``cargo`` executables.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

_CONFIG = Path(__file__).resolve().parents[2] / ".pre-commit-config.yaml"


def _entry(hook_id: str) -> str:
    # Regex rather than a YAML parser: PyYAML is not a dev dependency.
    text = _CONFIG.read_text(encoding="utf-8")
    match = re.search(rf"- id: {hook_id}\n(?:(?!\s*- id:).*\n)*?\s*entry: (.*)\n", text)
    assert match is not None, f"no entry for hook {hook_id}"
    return match.group(1)


def _run(hook_id: str, cwd: Path) -> int:
    (cwd / "rust").mkdir(exist_ok=True)
    env = {**os.environ, "PATH": f"{cwd / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin"}
    return subprocess.run(
        shlex.split(_entry(hook_id)), cwd=cwd, env=env, capture_output=True, timeout=60
    ).returncode


def _stub(path: Path, exit_code: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho some output\nexit {exit_code}\n")
    path.chmod(0o755)


_HOOKS = [("pytest-check", "venv/bin/python"), ("rust-test", "bin/cargo")]


@pytest.mark.parametrize(("hook_id", "tool"), _HOOKS)
def test_failing_tests_fail_the_hook(tmp_path, hook_id, tool):
    _stub(tmp_path / tool, 1)
    assert _run(hook_id, tmp_path) != 0


@pytest.mark.parametrize(("hook_id", "tool"), _HOOKS)
def test_passing_tests_pass_the_hook(tmp_path, hook_id, tool):
    _stub(tmp_path / tool, 0)
    assert _run(hook_id, tmp_path) == 0


def test_missing_venv_fails_the_hook(tmp_path):
    assert _run("pytest-check", tmp_path) != 0


def test_commit_msg_hooks_are_installed():
    """`pre-commit install` only installs commit-msg hooks when asked to."""
    text = _CONFIG.read_text(encoding="utf-8")
    assert "stages: [commit-msg]" in text
    assert re.search(r"^default_install_hook_types: \[.*\bcommit-msg\b.*\]$", text, re.MULTILINE)


def test_dependency_changes_run_the_rust_tests():
    """``types: [rust]`` matches only .rs files, so Cargo.toml was left out."""
    hook = _CONFIG.read_text(encoding="utf-8").split("- id: rust-test\n")[1].split("- id:")[0]
    assert "files: ^rust/\n" in hook
    assert "types:" not in hook
