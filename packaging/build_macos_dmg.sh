#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-1.2.0}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-python3}"
if [ -x "$ROOT/.venv/bin/python" ]; then
  PYTHON="$ROOT/.venv/bin/python"
fi

echo "[1/4] Ensuring PyInstaller and .icns app icon..."
"$PYTHON" -c "import PyInstaller" 2>/dev/null || "$PYTHON" -m pip install --upgrade pyinstaller
"$PYTHON" -c "from agentwatch.core.branding import ensure_brand_icns; from pathlib import Path; d=ensure_brand_icns(Path('assets/agentwatch.icns')); print('ICNS ready:', d)"

echo "[2/4] Building standalone AgentWatch.app via PyInstaller..."
rm -rf "$ROOT/dist/AgentWatch" "$ROOT/dist/AgentWatch.app"
"$PYTHON" -m PyInstaller --noconfirm --clean "$ROOT/packaging/agentwatch.spec"

echo "[3/4] Running smoke check on AgentWatch.app binary..."
TMP_HOME="$(mktemp -d)"
AGENTWATCH_HOME="$TMP_HOME" "$ROOT/dist/AgentWatch.app/Contents/MacOS/AgentWatch" --web-only &
APP_PID=$!
OK=0
for _ in $(seq 1 80); do
  sleep 0.3
  if curl -fsS "http://127.0.0.1:18765/api/v1/hud" >/dev/null 2>&1; then
    OK=1
    break
  fi
done
kill "$APP_PID" >/dev/null 2>&1 || true
rm -rf "$TMP_HOME"
if [ "$OK" -ne 1 ]; then
  echo "[ERROR] AgentWatch.app smoke test failed!"
  exit 1
fi
echo "  [OK] Standalone AgentWatch.app booted cleanly!"

echo "[4/4] Packaging AgentWatch-v${VERSION}-macOS.dmg..."
mkdir -p "$ROOT/dist/installers"
STAGE="$(mktemp -d)"
cp -R "$ROOT/dist/AgentWatch.app" "$STAGE/AgentWatch.app"
ln -s /Applications "$STAGE/Applications"
DMG_PATH="$ROOT/dist/installers/AgentWatch-v${VERSION}-macOS.dmg"
rm -f "$DMG_PATH"
hdiutil create -volname "AgentWatch v${VERSION}" -srcfolder "$STAGE" -ov -format UDZO "$DMG_PATH"
rm -rf "$STAGE"
echo "  [OK] Created $DMG_PATH"
