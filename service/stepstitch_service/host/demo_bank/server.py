"""Serve the demo bank app on its own loopback port, next to the console."""

from __future__ import annotations

import socket
import threading
import time
import urllib.error
from pathlib import Path
from typing import Any

from ..loopback import DIRECT as _DIRECT
from .app import create_bank_app

DEMO_BANK_PORT = 8322
_HOST = "127.0.0.1"
_UP_TIMEOUT_S = 10.0


def _is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((_HOST, port))
        except OSError:
            return False
    return True


def pick_port(preferred: int, attempts: int = 10) -> int:
    """The first free loopback port from ``preferred`` up, trying ``attempts`` ports."""
    for port in range(preferred, preferred + attempts):
        if _is_free(port):
            return port
    raise OSError(
        f"No free port between {preferred} and {preferred + attempts - 1} for the demo app."
    )


class BankServerThread(threading.Thread):
    """The bank server thread. ``stop()`` asks it to exit and waits for it."""

    def __init__(self, server: Any) -> None:
        super().__init__(name="stepstitch-demo-bank", daemon=True)
        self.server = server

    def run(self) -> None:
        self.server.run()

    def stop(self, timeout: float = 5.0) -> None:
        self.server.should_exit = True
        if self.is_alive():
            self.join(timeout)


def _wait_until_up(thread: BankServerThread, url: str, timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not thread.is_alive():
            break
        try:
            with _DIRECT.open(url + "/", timeout=1) as resp:
                if resp.status < 500:
                    return
        except urllib.error.HTTPError:
            return  # it answered, so it is up
        except (urllib.error.URLError, OSError):
            time.sleep(0.05)
    thread.stop()
    raise RuntimeError(f"The demo app did not start on {url}. Try again, or run without --demo.")


def start_bank_server(root: Path, port: int) -> tuple[BankServerThread, str]:
    """Run the bank app on 127.0.0.1:``port`` in a daemon thread; wait until it answers.

    Returns the thread and its URL. The thread has a ``stop()`` method.
    """
    import uvicorn

    config = uvicorn.Config(
        create_bank_app(Path(root)), host=_HOST, port=port, log_level="warning"
    )
    thread = BankServerThread(uvicorn.Server(config))
    thread.start()
    url = f"http://{_HOST}:{port}"
    _wait_until_up(thread, url, _UP_TIMEOUT_S)
    return thread, url
