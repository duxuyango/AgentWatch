#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

echo ""
echo "  ============================================================"
echo "    AgentWatch — macOS / Unix One-Click Setup & Launcher"
echo "  ============================================================"
echo ""

# 1. Locate Python 3.11+ (supports Apple Silicon Homebrew, Intel Homebrew, pyenv, python.org)
PYTHON_BIN=""
for cand in \
  "${PYTHON_BIN_OVERRIDE:-}" \
  "/opt/homebrew/bin/python3" \
  "/usr/local/bin/python3" \
  "$(command -v python3 2>/dev/null || true)" \
  "$(command -v python 2>/dev/null || true)"; do
  if [ -n "$cand" ] && [ -x "$cand" ]; then
    if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >/dev/null 2>&1; then
      PYTHON_BIN="$cand"
      break
    fi
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "  [ERROR] Python 3.11+ is required."
  echo "  Install via Homebrew:  brew install python@3.12"
  echo "  Or download from:      https://www.python.org/downloads/macos/"
  exit 1
fi

echo "  [1/3] Using Python: $("$PYTHON_BIN" --version) ($PYTHON_BIN)"

# 2. Create isolated virtual environment
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  echo "  [2/3] Creating virtual environment (.venv)..."
  "$PYTHON_BIN" -m venv "$ROOT/.venv"
else
  echo "  [2/3] Reusing existing virtual environment (.venv)."
fi

# 3. Install AgentWatch + dependencies (pywebview + Cocoa WKWebView on macOS)
echo "  [3/3] Installing AgentWatch dependencies..."
"$ROOT/.venv/bin/python" -m pip install --upgrade pip >/dev/null
"$ROOT/.venv/bin/python" -m pip install -e "$ROOT"

chmod +x "$ROOT/setup.sh" "$ROOT/start.sh" "$ROOT/start_dev.sh" "$ROOT/aw.sh" "$ROOT/install-antigravity-plugin.sh" 2>/dev/null || true

echo ""
echo "  [OK] Setup complete!"
echo "  Tip: Inside AgentWatch Settings you can also create ~/Applications/AgentWatch.app"
echo "       or ~/Desktop/AgentWatch.app with one click."
echo ""

if [ "${1:-}" = "--no-launch" ]; then
  exit 0
fi

echo "  Launching AgentWatch..."
exec "$ROOT/start.sh"
