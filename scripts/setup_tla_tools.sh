#!/usr/bin/env bash
# Download TLA+ tools (tla2tools.jar) for model checking.
# Installs to tla/tools/ directory.

set -euo pipefail

TOOLS_DIR="$(cd "$(dirname "$0")/.." && pwd -P)/tla/tools"
JAR_PATH="$TOOLS_DIR/tla2tools.jar"
TLA2TOOLS_URL="https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"

# TLC exits 1 after printing its help, so judge it by the text. Looking for
# "TLC" is not enough: Java's "Could not find or load main class tlc2.TLC"
# contains it too.
runs_tlc() {
    local out
    out="$(java -cp "$1" tlc2.TLC -h 2>&1)" || true
    grep -q "model checking" <<<"$out"
}

if [ -f "$JAR_PATH" ]; then
    if runs_tlc "$JAR_PATH"; then
        echo "tla2tools.jar already installed at $JAR_PATH"
        exit 0
    fi
    echo "ERROR: $JAR_PATH exists but TLC does not start." >&2
    echo "Check that Java 11+ is installed; if it is, delete the jar and run this again." >&2
    exit 1
fi

echo "Downloading tla2tools.jar..."
mkdir -p "$TOOLS_DIR"
PART_PATH="$JAR_PATH.part"
trap 'rm -f "$PART_PATH"' EXIT

if command -v curl &>/dev/null; then
    curl -fSL -o "$PART_PATH" "$TLA2TOOLS_URL"
elif command -v wget &>/dev/null; then
    wget -q -O "$PART_PATH" "$TLA2TOOLS_URL"
else
    echo "ERROR: Neither curl nor wget found. Install one and retry." >&2
    exit 1
fi

echo "Verifying download..."
if ! runs_tlc "$PART_PATH"; then
    echo "ERROR: tla2tools.jar was downloaded but TLC does not start; not installing it." >&2
    echo "Check that Java 11+ is installed and retry." >&2
    exit 1
fi
mv "$PART_PATH" "$JAR_PATH"
echo "TLA+ tools installed successfully at $JAR_PATH"
