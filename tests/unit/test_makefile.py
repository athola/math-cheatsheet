"""Every make target must exist, be listed by ``make help`` and be runnable."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MAKEFILE = (ROOT / "Makefile").read_text(encoding="utf-8")
TARGETS = re.findall(r"^([A-Za-z0-9_-]+):(?!=)", MAKEFILE, re.MULTILINE)

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="make is not installed")


def make(*args: str) -> str:
    done = subprocess.run(
        ["make", "--no-print-directory", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def recipe(target: str) -> str:
    """The commands a target would run, without running them."""
    return make("--dry-run", target)


def test_help_lists_every_target():
    listed = set(re.findall(r"\x1b\[36m(\S+)", make("help")))
    assert set(TARGETS) == listed


@pytest.mark.parametrize("target", TARGETS)
def test_scripts_a_target_runs_exist(target: str):
    scripts = re.findall(r"(?<![\w/.-])[\w./-]+\.(?:py|sh)\b", recipe(target))
    assert [s for s in scripts if not (ROOT / s).is_file()] == []


def test_documented_targets_exist():
    documents = [ROOT / "README.md", *(ROOT / "docs").glob("*.md"), *ROOT.glob("*/README.md")]
    used = {
        name
        for path in documents
        for name in re.findall(r"(?:^|`)make ([a-z][a-z0-9-]*)", path.read_text(), re.MULTILINE)
    }
    assert used - set(TARGETS) == set()


WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
CI_TARGETS = {
    name
    for path in WORKFLOWS
    for words in re.findall(r"run: make ([^\n&|;]+)", path.read_text(encoding="utf-8"))
    for name in words.split()
    if "=" not in name
}


def test_ci_runs_the_same_checks_as_make():
    assert CI_TARGETS - set(TARGETS) == set()
    assert CI_TARGETS >= {
        "setup",
        "pre-commit",
        "lint",
        "typecheck",
        "test-rust",
        "test-cross-language",
        "accuracy-gate",
        "tla-check",
        "lean-check",
    }


def test_ci_targets_do_not_need_the_venv():
    """CI installs into its own Python; only ``setup`` and the hooks make a venv."""
    commands = "".join(
        make("--dry-run", target, "PYTHON=python")
        for target in sorted(CI_TARGETS - {"setup", "pre-commit"})
    )
    assert "venv/bin" not in commands


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_ci_jobs_are_limited(workflow: Path):
    """The prover can hang when it is broken, and GitHub waits six hours by default."""
    text = workflow.read_text(encoding="utf-8")
    assert text.count("runs-on:") == text.count("timeout-minutes:") > 0
    assert "\npermissions:\n  contents: read\n" in text


def test_install_rust_works_without_an_activated_venv():
    """maturin only finds the environment through VIRTUAL_ENV or ``.venv``."""
    assert f'VIRTUAL_ENV="{ROOT}/venv"' in recipe("install-rust")


@pytest.mark.parametrize("target", ["competition-sim", "generate-data", "evaluate-llm"])
def test_generated_files_do_not_replace_committed_ones(target: str):
    assert re.search(r"--out(put|put-dir)? build/", recipe(target))


def test_quick_tests_leave_out_the_slow_ones():
    assert "not slow" in recipe("test-quick")


def test_llm_evaluation_is_small_by_default():
    """It uses up the plan of whoever runs it."""
    assert "--sample 10" in recipe("evaluate-llm")
