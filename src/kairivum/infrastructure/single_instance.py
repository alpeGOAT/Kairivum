"""Per-user single-instance lock and window-activation handoff via local IPC."""

from __future__ import annotations

import getpass
import hashlib
import time
from collections.abc import Callable

from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def default_server_name() -> str:
    """Return a deterministic per-user ASCII local-server name."""
    try:
        user = getpass.getuser()
    except Exception:
        user = "default"
    digest = hashlib.sha256(user.encode("utf-8", errors="replace")).hexdigest()[:12]
    return f"Kairivum-{digest}"


def notify_existing_instance(
    server_name: str | None = None,
    *,
    timeout_ms: int = 300,
) -> bool:
    """If another Kairivum instance is listening, ask it to show and return True."""
    target = server_name if server_name is not None else default_server_name()
    app = QCoreApplication.instance()
    socket = QLocalSocket()
    socket.connectToServer(target)

    deadline = time.monotonic() + (timeout_ms / 1000.0)
    while socket.state() == QLocalSocket.LocalSocketState.ConnectingState:
        if app is not None:
            app.processEvents()
        if socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
            break
        if time.monotonic() >= deadline:
            break
        socket.waitForConnected(15)

    if socket.state() != QLocalSocket.LocalSocketState.ConnectedState:
        socket.abort()
        return False

    socket.write(b"SHOW\n")
    socket.flush()
    ack_deadline = time.monotonic() + (timeout_ms / 1000.0)
    while socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
        if app is not None:
            app.processEvents()
        if socket.state() != QLocalSocket.LocalSocketState.ConnectedState:
            break
        if time.monotonic() >= ack_deadline:
            break
        socket.waitForDisconnected(15)

    socket.disconnectFromServer()
    return True


class SingleInstanceGuard:
    """Ensures a single Kairivum instance per user and wakes the primary window."""

    def __init__(
        self,
        server_name: str | None = None,
        *,
        on_activate: Callable[[], None] | None = None,
    ) -> None:
        self._server_name = server_name if server_name is not None else default_server_name()
        self._on_activate = on_activate
        self._server: QLocalServer | None = None

    @property
    def server_name(self) -> str:
        return self._server_name

    @property
    def is_listening(self) -> bool:
        return self._server is not None and self._server.isListening()

    def set_activate_callback(self, callback: Callable[[], None] | None) -> None:
        self._on_activate = callback

    def try_acquire(self, *, timeout_ms: int = 300) -> bool:
        """Acquire primary lock, or signal existing primary instance and return False.

        Returns False only when an active primary instance accepted the wake
        signal; fails open (returns True) if local pipe creation is restricted
        so the user is never locked out of launching Kairivum.
        """
        if notify_existing_instance(self._server_name, timeout_ms=timeout_ms):
            return False

        QLocalServer.removeServer(self._server_name)
        server = QLocalServer()
        server.newConnection.connect(self._on_new_connection)
        if server.listen(self._server_name):
            self._server = server
            return True
        server.close()
        server.deleteLater()
        return True

    def _on_new_connection(self) -> None:
        if self._server is None:
            return
        triggered = False
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is not None:
                conn.readAll()
                conn.close()
                conn.deleteLater()
                triggered = True
        if triggered and self._on_activate is not None:
            self._on_activate()

    def close(self) -> None:
        if self._server is not None:
            self._server.close()
            QLocalServer.removeServer(self._server_name)
            self._server = None
