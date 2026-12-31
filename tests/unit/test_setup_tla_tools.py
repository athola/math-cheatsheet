"""Tests for scripts/setup_tla_tools.sh, run with stand-ins for curl and java."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent.parent / "scripts" / "setup_tla_tools.sh"

# What the real programs print. TLC exits 1 even when it prints its help.
TLC_HELP = "echo 'TLC - provides model checking of TLA+ specifications'; exit 1"
NO_TLC = "echo 'Error: Could not find or load main class tlc2.TLC' >&2; exit 1"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A project without tla/tools, and a fake curl that writes the -o file."""
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _program(bin_dir / "curl", 'echo jar > "$3"')
    return tmp_path


def _program(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def _run(project: Path, java: str) -> subprocess.CompletedProcess[str]:
    _program(project / "bin" / "java", java)
    env = {**os.environ, "PATH": f"{project / 'bin'}:{os.environ['PATH']}"}
    return subprocess.run(
        ["bash", str(project / "scripts" / SCRIPT.name)], env=env, capture_output=True, text=True
    )


@pytest.mark.unit
def test_installs_into_tla_tools_when_the_directory_is_missing(project: Path):
    result = _run(project, TLC_HELP)
    assert result.returncode == 0, result.stderr
    assert (project / "tla" / "tools" / "tla2tools.jar").is_file()


@pytest.mark.unit
def test_failed_verification_exits_nonzero_and_installs_nothing(project: Path):
    result = _run(project, NO_TLC)
    assert result.returncode == 1
    assert list((project / "tla" / "tools").iterdir()) == []


@pytest.mark.unit
def test_existing_jar_is_verified(project: Path):
    jar = project / "tla" / "tools" / "tla2tools.jar"
    jar.parent.mkdir(parents=True)
    jar.write_text("truncated")
    assert _run(project, NO_TLC).returncode == 1
    assert _run(project, TLC_HELP).returncode == 0
    assert jar.read_text() == "truncated", "a working jar is not downloaded again"
