"""One Shade per user: a second start shows the running one's window and quits.

Two copies would put two icons in the tray, fight over the global hotkeys and
write to the same sessions folder. A lock file says who runs (a lock left by a
crashed Shade is taken over); a local socket carries the "show yourself" request.
"""

from __future__ import annotations

import ctypes
import getpass
import logging
import re
import time
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger(__name__)

SHOW = b"show"
ASFW_ANY = -1
CONNECT_MS = 500
RETRIES = 6  # the running Shade may still be starting: up to ~3 s


def default_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:  # no user name in the environment
        user = "user"
    return "shade-" + re.sub(r"[^A-Za-z0-9_.-]", "_", user)


class SingleInstance(QObject):
    activated = Signal()  # another start asked this one to show itself

    def __init__(self, name: str | None = None, lock_dir: Path | None = None) -> None:
        super().__init__()
        self.name = name or default_name()
        self._lock = QLockFile(str(Path(lock_dir or QDir.tempPath()) / f"{self.name}.lock"))
        self._lock.setStaleLockTime(0)  # stale only when its process is gone
        self._server: QLocalServer | None = None

    def acquire(self) -> bool:
        """True when this is the only Shade (then call listen once the app is up)."""
        return self._lock.tryLock(100)

    def listen(self) -> None:
        self._server = QLocalServer(self)
        QLocalServer.removeServer(self.name)  # left over by a crash
        self._server.newConnection.connect(self._on_connection)
        if not self._server.listen(self.name):
            log.warning("Can't listen for other starts: %s", self._server.errorString())

    def _on_connection(self) -> None:
        while self._server is not None and self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._on_read(s))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._on_read(socket)

    def _on_read(self, socket: QLocalSocket) -> None:
        if SHOW in bytes(socket.readAll()):
            self.activated.emit()

    def show_running(self) -> bool:
        """Ask the running Shade to show its window. False if it doesn't answer."""
        # This process was started by the user, so it may hand the foreground
        # to the running Shade; without that Windows only flashes its taskbar button.
        ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
        for _ in range(RETRIES):
            socket = QLocalSocket()
            socket.connectToServer(self.name)
            if socket.waitForConnected(CONNECT_MS):
                socket.write(SHOW)
                socket.waitForBytesWritten(CONNECT_MS)
                socket.disconnectFromServer()
                return True
            time.sleep(CONNECT_MS / 1000)  # no server yet fails at once: wait before the next try
        return False

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None
        self._lock.unlock()
