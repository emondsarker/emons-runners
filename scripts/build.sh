#!/bin/bash
# PyArmor build pipeline — obfuscate source + build wheel
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "=== Emon's Runners — PyArmor Build ==="
echo ""

# 1. Ensure PyArmor is installed
if ! command -v pyarmor &>/dev/null; then
    echo "[INFO] Installing PyArmor..."
    uv pip install pyarmor
fi

# 2. Clean previous build
rm -rf "$PROJECT_DIR/dist/obfuscated"
mkdir -p "$PROJECT_DIR/dist/obfuscated"

# 3. Obfuscate the source
echo "[INFO] Obfuscating source code..."
pyarmor gen \
    --output "$PROJECT_DIR/dist/obfuscated/src/emons_runners" \
    --recursive \
    "$PROJECT_DIR/src/emons_runners/"

# 4. Copy non-Python assets
echo "[INFO] Copying assets..."
cp -r "$PROJECT_DIR/prompts" "$PROJECT_DIR/dist/obfuscated/prompts/" 2>/dev/null || true
cp "$PROJECT_DIR/pyproject.toml" "$PROJECT_DIR/dist/obfuscated/"
cp "$PROJECT_DIR/README.md" "$PROJECT_DIR/dist/obfuscated/" 2>/dev/null || true

# 5. Copy public key for license verification
mkdir -p "$PROJECT_DIR/dist/obfuscated/src/emons_runners/licensing"
cp "$PROJECT_DIR/src/emons_runners/licensing/public_key.pem" \
   "$PROJECT_DIR/dist/obfuscated/src/emons_runners/licensing/" 2>/dev/null || true

# 6. Copy CSS for TUI
mkdir -p "$PROJECT_DIR/dist/obfuscated/src/emons_runners/tui/css"
cp "$PROJECT_DIR/src/emons_runners/tui/css/app.tcss" \
   "$PROJECT_DIR/dist/obfuscated/src/emons_runners/tui/css/"

# 7. Build wheel
echo "[INFO] Building wheel..."
cd "$PROJECT_DIR/dist/obfuscated"
uv build

echo ""
echo "=== Build complete ==="
echo "Wheel: $(ls dist/*.whl 2>/dev/null || echo 'check dist/obfuscated/dist/')"
echo ""
echo "To install: uv tool install ./dist/obfuscated/dist/emons_runners-*.whl"
