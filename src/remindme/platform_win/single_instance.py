"""Ensures only one instance of the app runs; a later launch activates the first one instead.

A `QLockFile` in the data directory elects the first process. It then listens on a per-user
`QLocalServer`; any later launch connects, sends one short command, and exits. See
docs/ARCHITECTURE.md section 8.
"""

import ctypes
import getpass
import logging
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

logger = logging.getLogger(__name__)

MAX_MESSAGE_BYTES = 256
ASFW_ANY = -1
COMMANDS = frozenset({"show-new", "show-view", "quit"})
SERVER_NAME = f"RemindMe-{getpass.getuser()}"


class SingleInstance(QObject):
    """Call `try_become_primary()` once at startup; connect `command_received` either way."""

    command_received = Signal(str)

    def __init__(self, lock_path: Path, parent: QObject | None = None):
        super().__init__(parent)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = QLockFile(str(lock_path))
        self._lock.setStaleLockTime(0)
        self._server: QLocalServer | None = None

    def try_become_primary(self) -> bool:
        """Returns whether this process is the first instance (and now owns the local server)."""
        if not self._lock.tryLock(100):
            return False
        QLocalServer.removeServer(SERVER_NAME)
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        server.newConnection.connect(self._on_connection)
        if not server.listen(SERVER_NAME):
            logger.warning("could not listen on local server %s", SERVER_NAME)
            self._lock.unlock()
            return False
        self._server = server
        return True

    def wait_until_free(self, timeout_ms: int = 5000) -> bool:
        """Wait for the running instance to exit (the installer needs its files released)."""
        if not self._lock.tryLock(timeout_ms):
            return False
        self._lock.unlock()
        return True

    def _on_connection(self) -> None:
        socket = self._server.nextPendingConnection()
        if socket is None:
            return
        socket.readyRead.connect(lambda: self._on_ready_read(socket))
        socket.disconnected.connect(socket.deleteLater)
        if socket.bytesAvailable():
            # The whole message can already be sitting in the buffer by the time we get here,
            # with no further readyRead signal to come.
            self._on_ready_read(socket)

    def _on_ready_read(self, socket: QLocalSocket) -> None:
        data = bytes(socket.readAll())[:MAX_MESSAGE_BYTES]
        socket.disconnectFromServer()
        command = data.decode("utf-8", errors="replace").strip()
        if command in COMMANDS:
            self.command_received.emit(command)


def send_command(command: str, timeout_ms: int = 500) -> bool:
    """Try to deliver `command` to an already-running instance. Returns whether it connected.

    No explicit disconnect once written: on Windows, disconnecting here can race the pipe's own
    delivery of the just-written bytes. The server closes its end once it has read the message.
    """
    if command not in COMMANDS:
        raise ValueError(f"unknown command {command!r}")
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if not socket.waitForConnected(timeout_ms):
        return False
    # This process was just started by the user, so it may pass its right to take focus on.
    ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
    socket.write(command.encode("utf-8"))
    deadline = time.monotonic() + timeout_ms / 1000
    while socket.bytesToWrite() and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        socket.waitForBytesWritten(10)
    return True
