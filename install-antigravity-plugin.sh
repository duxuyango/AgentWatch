#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="$HOME/.gemini/config/plugins/agentwatch"

echo ""
echo "  ============================================================"
echo "    AgentWatch — Antigravity Sidebar Plugin Installer (macOS)"
echo "  ============================================================"
echo ""

if [ -f "$SCRIPT_DIR/integrations/antigravity-plugin/plugin.json" ]; then
  SRC_DIR="$SCRIPT_DIR/integrations/antigravity-plugin"
  DEFAULT_AW_ROOT="$SCRIPT_DIR"
elif [ -f "$SCRIPT_DIR/plugin.json" ]; then
  SRC_DIR="$SCRIPT_DIR"
  DEFAULT_AW_ROOT="$HOME/AgentWatch"
else
  echo "  [ERROR] Could not locate plugin.json in $SCRIPT_DIR"
  exit 1
fi

AW_ROOT="${1:-${AGENTWATCH_ROOT:-$DEFAULT_AW_ROOT}}"

if [ ! -f "$AW_ROOT/pyproject.toml" ]; then
  echo "  [INFO] AgentWatch core directory not found at: $AW_ROOT"
  read -r -p "  Enter your AgentWatch folder path (e.g. $HOME/AgentWatch): " USER_ROOT
  if [ -n "$USER_ROOT" ]; then
    AW_ROOT="${USER_ROOT/#\~/$HOME}"
  fi
fi

mkdir -p "$TARGET_DIR"
cp -R "$SRC_DIR"/. "$TARGET_DIR"/
printf '%s\n' "$AW_ROOT" > "$TARGET_DIR/agentwatch_root.txt"

echo "  [OK] Plugin installed to: $TARGET_DIR"
echo "  [OK] Linked AgentWatch root: $AW_ROOT"
echo ""
echo "  Next steps:"
echo "    1. Reload or reopen Antigravity."
echo "    2. Open Plugins Manager and enable 'AgentWatch Monitor'."
echo "    3. Click the AgentWatch icon in the sidebar to view live Antigravity / Codex / DSH telemetry."
echo ""
