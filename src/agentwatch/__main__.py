from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from agentwatch.core.config import get_project_root


def _setup_logging_and_streams(debug: bool = False) -> Path:
    data_dir = get_project_root() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    log_path = data_dir / "agentwatch.log"

    # Under pythonw.exe on Windows, sys.stdout / sys.stderr are None, which crashes
    # libraries (like uvicorn's DefaultFormatter) that call .isatty() or .write().
    redirected = False
    if sys.stdout is None or sys.stderr is None:
        log_stream = open(log_path, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_stream
        if sys.stderr is None:
            sys.stderr = log_stream
            redirected = True

    handlers: list[logging.Handler] = [
        logging.FileHandler(log_path, encoding="utf-8"),
    ]
    if not redirected and sys.stderr is not None and not getattr(sys.stderr, "closed", False):
        handlers.append(logging.StreamHandler(sys.stderr))

    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    return log_path


def main() -> None:
    # Fast CLI subcommands (status / report) without spinning up desktop GUI or uvicorn
    if len(sys.argv) >= 2 and sys.argv[1] in ("status", "report"):
        cmd = sys.argv[1]
        sub_parser = argparse.ArgumentParser(prog=f"agentwatch {cmd}")
        if cmd == "status":
            sub_parser.add_argument("--compact", action="store_true", help="1-line terminal statusline output")
            sub_parser.add_argument("--json", action="store_true", dest="as_json", help="JSON snapshot output")
            sub_parser.add_argument("--live", action="store_true", help="Force fresh direct local probe")
            sub_parser.add_argument("--lang", choices=["zh", "en"], default=None, help="Output language (zh / en)")
            sargs = sub_parser.parse_args(sys.argv[2:])
            from agentwatch.cli import run_cli_status

            sys.exit(run_cli_status(compact=sargs.compact, as_json=sargs.as_json, live=sargs.live, lang=sargs.lang))
        else:
            sub_parser.add_argument("--hours", type=int, default=24, help="Lookback window in hours")
            sub_parser.add_argument("--push", action="store_true", help="Also push report to configured webhook")
            sargs = sub_parser.parse_args(sys.argv[2:])
            from agentwatch.cli import run_cli_report

            sys.exit(run_cli_report(hours=sargs.hours, push=sargs.push))

    parser = argparse.ArgumentParser(description="AgentWatch desktop monitor")
    parser.add_argument("--web-only", action="store_true", help="Run local web server without desktop window")
    parser.add_argument("--minimized", action="store_true", help="Start minimized silently in the system tray")
    parser.add_argument("--debug", action="store_true", help="Enable debug logs")
    args = parser.parse_args()

    _setup_logging_and_streams(debug=args.debug)

    try:
        from agentwatch.desktop.app import DesktopApp

        app = DesktopApp(web_only=args.web_only, start_minimized=args.minimized)
        app.run()
    except Exception:
        logging.exception("Fatal error starting AgentWatch")
        raise


if __name__ == "__main__":
    main()
