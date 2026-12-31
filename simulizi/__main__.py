"""Start Simulizi: python3 -m simulizi"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from . import __version__
from .media import missing_tools
from .server import Server


def main() -> int:
    ask = argparse.ArgumentParser(prog="simulizi", description="Turn a written story into a narrated, captioned film.")
    ask.add_argument("--folder", type=Path, default=Path("~/Simulizi"), help="where stories are kept (default: ~/Simulizi)")
    ask.add_argument("--port", type=int, default=5230)
    ask.add_argument("--no-browser", action="store_true", help="do not open the page")
    ask.add_argument("--version", action="version", version=__version__)
    given = ask.parse_args()
    if missing := missing_tools():
        print(f"Simulizi needs {' and '.join(missing)}. On Ubuntu: sudo apt install ffmpeg", file=sys.stderr)
        return 1
    try:
        server = Server(given.folder, given.port)
    except OSError as error:
        print(f"Port {given.port} could not be opened ({error.strerror}). Simulizi may be running already. Try --port {given.port + 1}.", file=sys.stderr)
        return 1
    address = f"http://localhost:{server.server_port}"
    print(f"Simulizi is at {address}\nStories are in {server.shelf.folder}\nPress Ctrl+C to stop.", flush=True)
    if not given.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
