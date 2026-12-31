"""Runs TLC from Python, for tests that need its verdict on one invariant.

``make tla-check`` does not use this. It runs ``scripts/run_tla_checks.py``.
"""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

_logger = logging.getLogger(__name__)

# TLC exit codes (tlc2.output.EC.ExitStatus) for a completed check and for the
# violation of a checked state invariant. Every other code means that TLC did
# not reach a verdict: 10 false ASSUME, 75 evaluation error, 150 parse error,
# 151 bad configuration, 255 unexpected exception.
_TLC_SUCCESS = 0
_TLC_INVARIANT_VIOLATED = 12


class TLAModelChecker:
    """Interface to TLA+ model checker."""

    def __init__(self, tla_dir: str):
        self.tla_dir = tla_dir

    def _find_tla_tools(self) -> Path | None:
        """Locate tla2tools.jar in standard locations."""
        candidates = [
            Path(self.tla_dir).parent / "tools" / "tla2tools.jar",
            Path("/usr/share/tla/tla2tools.jar"),
            Path.home() / "tla" / "tools" / "tla2tools.jar",
        ]
        return next((p for p in candidates if p.exists()), None)

    def check_property(
        self, module: str, property_name: str, constants: dict[str, Any]
    ) -> tuple[bool, str | None]:
        """Run TLC to check that a state invariant holds in every reachable state.

        Args:
            module: TLA+ module name (without .tla extension). The module must
                define its behaviour as ``Spec``, as Size2Check.tla does.
            property_name: Operator in ``module`` to check as an INVARIANT.
            constants: Values for the module's CONSTANTS: ints, strings, bools
                or sets of these. TLC config files cannot hold tuples.

        Returns:
            (True, None) if the invariant holds; (False, trace) if TLC found a
            state that violates it, where trace is TLC's error output.

        Raises:
            RuntimeError: If tla2tools.jar is not found, TLC times out (>120 s),
                or TLC stops without a verdict (parse error, unknown property,
                missing constant, false ASSUME, evaluation error).
            FileNotFoundError: If the .tla module file does not exist.
            TypeError: If a constant cannot be written in a TLC config file.
        """
        jar = self._find_tla_tools()
        if jar is None:
            raise RuntimeError("tla2tools.jar not found. Run: bash scripts/setup_tla_tools.sh")

        tla_file = Path(self.tla_dir) / f"{module}.tla"
        if not tla_file.exists():
            raise FileNotFoundError(f"TLA+ module not found: {tla_file}")

        config = self._generate_config(property_name, constants)

        # -metadir keeps TLC's state files out of the source tree.
        with tempfile.TemporaryDirectory() as workdir:
            config_path = Path(workdir) / f"{module}.cfg"
            config_path.write_text(config, encoding="utf-8")
            cmd = [
                "java",
                "-XX:+UseParallelGC",
                "-cp",
                str(jar.resolve()),
                "tlc2.TLC",
                "-deadlock",
                "-noGenerateSpecTE",
                "-metadir",
                workdir,
                "-config",
                str(config_path),
                str(tla_file.resolve()),
            ]
            _logger.debug("Running TLC: %s", " ".join(cmd))
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=120,
                    cwd=self.tla_dir,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"TLC timed out after 120s for module {module}") from exc

        if proc.returncode == _TLC_SUCCESS:
            return True, None

        output = proc.stdout + proc.stderr
        if proc.returncode != _TLC_INVARIANT_VIOLATED:
            raise RuntimeError(
                f"TLC could not check {property_name} in {module} "
                f"(exit code {proc.returncode}):\n{output}"
            )
        error_at = output.find("Error:")
        return False, output[max(error_at, 0) :]

    def _generate_config(self, property_name: str, constants: dict[str, Any]) -> str:
        lines = ["SPECIFICATION Spec", f"INVARIANT {property_name}"]
        if constants:
            lines.append("CONSTANTS")
            lines.extend(
                f"    {name} = {self._format_tla_value(value)}" for name, value in constants.items()
            )
        return "\n".join(lines) + "\n"

    def _format_tla_value(self, value: Any) -> str:
        if isinstance(value, set):
            return "{" + ", ".join(self._format_tla_value(v) for v in value) + "}"
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        if isinstance(value, str):
            return f'"{value}"'
        if isinstance(value, int):
            return str(value)
        raise TypeError(f"TLC config files cannot express {value!r}")
