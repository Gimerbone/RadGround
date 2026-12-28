"""Start the service. Normally the desktop app does this, see app/API.md.

CXR_TOKEN=<secret> python -m cxr.api --port 0
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn

from cxr.api.app import create_app
from cxr.gates import ROOT


class Server(uvicorn.Server):
    async def startup(self, sockets=None) -> None:
        await super().startup(sockets)
        if self.started and sockets:
            print(json.dumps({"port": sockets[0].getsockname()[1]}), flush=True)


def wait_until_stdin_closes() -> None:
    if sys.platform == "win32":
        import _winapi
        import msvcrt

        handle = msvcrt.get_osfhandle(0)
        if _winapi.GetFileType(handle) == _winapi.FILE_TYPE_PIPE:
            # Never wait inside a read here: while one is pending, Windows blocks every library
            # that looks at stdin when it loads, and PyTorch's do. The service would freeze.
            try:
                while True:
                    waiting, _ = _winapi.PeekNamedPipe(handle, 0)
                    if waiting:
                        os.read(0, waiting)
                    time.sleep(0.25)
            except OSError:
                return
    while sys.stdin.buffer.read(4096):
        pass


def stop_with_parent(server: uvicorn.Server) -> None:
    """The app holds our stdin open. When it is gone, for whatever reason, so are we."""
    wait_until_stdin_closes()
    server.should_exit = True
    time.sleep(5)
    os._exit(0)  # a request was still running


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--saved", type=Path, default=ROOT / "data", help="holds reviews/ and settings/")
    a = p.parse_args()
    token = os.environ.pop("CXR_TOKEN", "")
    if not token:
        sys.exit("CXR_TOKEN is not set")
    app = create_app(token, a.saved)
    listener = socket.socket()
    listener.bind(("127.0.0.1", a.port))
    config = uvicorn.Config(
        app, log_level="warning", access_log=False, lifespan="off", server_header=False
    )
    server = Server(config)
    threading.Thread(target=stop_with_parent, args=(server,), daemon=True).start()
    server.run(sockets=[listener])


if __name__ == "__main__":
    main()
