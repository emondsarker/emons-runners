#!/bin/bash
# Create a distributable archive for shipping to customers
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
VERSION=$(grep 'version' "$PROJECT_DIR/pyproject.toml" | head -1 | sed 's/.*"\(.*\)".*/\1/')

echo "=== Emon's Runners — Distribution Package ==="
echo "Version: $VERSION"
echo ""

# Run the build first
bash "$SCRIPT_DIR/build.sh"

# Create distribution archive
DIST_DIR="$PROJECT_DIR/dist"
ARCHIVE_NAME="emons-runners-${VERSION}"
ARCHIVE_DIR="$DIST_DIR/$ARCHIVE_NAME"

rm -rf "$ARCHIVE_DIR"
mkdir -p "$ARCHIVE_DIR"

# Copy wheel
cp "$DIST_DIR/obfuscated/dist/"*.whl "$ARCHIVE_DIR/" 2>/dev/null || {
    echo "[ERROR] No wheel found. Build may have failed."
    exit 1
}

# Create install instructions
cat > "$ARCHIVE_DIR/INSTALL.md" << 'EOF'
# Emon's Runners — Installation

## Prerequisites
- Python 3.11+
- uv (recommended) or pip
- tmux (optional, for parallel workers)
- git, gh (GitHub CLI), claude (Claude Code CLI)

## Install
```bash
uv tool install ./emons_runners-*.whl
```

## Activate License
```bash
runner activate <your-license-key>
```

## Quick Start
```bash
runner config init     # Configure Jira credentials
runner tui             # Launch interactive TUI
runner scan            # Browse tickets (headless)
runner work PAI-123    # Work on a ticket
runner crab            # Crab tracker
```
EOF

# Create archive
cd "$DIST_DIR"
tar czf "${ARCHIVE_NAME}.tar.gz" "$ARCHIVE_NAME/"

echo ""
echo "=== Distribution package created ==="
echo "Archive: $DIST_DIR/${ARCHIVE_NAME}.tar.gz"
echo ""
echo "Ship this archive + a license key to customers."
