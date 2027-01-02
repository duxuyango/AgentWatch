# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir spec for standalone Python-free AgentWatch (Windows & macOS)."""
import platform
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
IS_MAC = platform.system() == "Darwin"
IS_WIN = platform.system() == "Windows"

datas = [
    (str(SRC / "agentwatch" / "server" / "static"), "agentwatch/server/static"),
    (str(ROOT / "pricing.yaml"), "."),
]
datas += collect_data_files("webview")
if IS_WIN:
    datas += collect_data_files("clr_loader")
if (ROOT / "assets").exists():
    datas.append((str(ROOT / "assets"), "assets"))
if (ROOT / "integrations" / "antigravity-plugin").exists():
    datas.append((str(ROOT / "integrations" / "antigravity-plugin"), "integrations/antigravity-plugin"))

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "agentwatch",
    "agentwatch.server.app",
    "agentwatch.desktop.app",
    "agentwatch.plugin_bridge",
    "agentwatch.providers.antigravity",
    "agentwatch.providers.codex",
    "agentwatch.providers.dsh",
    "agentwatch.providers.discovered",
    "agentwatch.core.secrets",
    "agentwatch.core.diagnostics",
    "webview",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "psutil",
    "httpx",
    "yaml",
    "sqlite3",
    "zstandard",
] + collect_submodules("agentwatch")
if IS_WIN:
    hiddenimports.extend(["pystray", "pystray._win32", "webview.platforms.edgechromium", "clr_loader", "pythonnet"])
if IS_MAC:
    hiddenimports.extend(["webview.platforms.cocoa", "objc", "AppKit", "WebKit", "Foundation"])

icon_path = None
if IS_WIN and (ROOT / "assets" / "agentwatch.ico").exists():
    icon_path = str(ROOT / "assets" / "agentwatch.ico")
elif IS_MAC and (ROOT / "assets" / "agentwatch.icns").exists():
    icon_path = str(ROOT / "assets" / "agentwatch.icns")

a = Analysis(
    [str(SRC / "agentwatch" / "__main__.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "scipy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AgentWatch",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=icon_path,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="AgentWatch",
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="AgentWatch.app",
        icon=icon_path,
        bundle_identifier="com.duxuyango.agentwatch",
        info_plist={
            "CFBundleName": "AgentWatch",
            "CFBundleDisplayName": "AgentWatch",
            "CFBundleShortVersionString": "1.2.0",
            "CFBundleVersion": "1.2.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
