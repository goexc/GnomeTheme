"""Single-instance IPC manager matching PotPlayer's 'Single / Multiple Instances' runtime behavior."""

from __future__ import annotations

import json
import os
import tempfile
from typing import Callable


def get_ipc_server_name() -> str:
    """Per-user unique local socket path preferring $XDG_RUNTIME_DIR over temp directory."""
    raw_uid = os.getuid() if hasattr(os, "getuid") else os.environ.get("USERNAME", "user")
    safe_uid = "".join(ch for ch in str(raw_uid) if ch.isalnum() or ch in ("-", "_")) or "user"
    sock_name = f"potplayer-linux-ipc-{safe_uid}"

    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if runtime_dir and os.path.isdir(runtime_dir):
        return os.path.join(os.path.normpath(runtime_dir), sock_name)

    temp_dir = tempfile.gettempdir()
    if temp_dir and os.path.isdir(temp_dir):
        return os.path.join(os.path.normpath(temp_dir), sock_name)
    return sock_name


class SingleInstanceServer:
    """Qt LocalSocket IPC server allowing new invocations to forward media paths to the active player."""

    def __init__(self, on_message: Callable[[dict], None], server_name: str | None = None) -> None:
        self.server_name = server_name or get_ipc_server_name()
        self._on_message = on_message
        self._server = None

    def try_send_to_existing(self, payload: dict, timeout_ms: int = 350) -> bool:
        """If another instance is alive, send payload to it and return True."""
        from PySide6.QtNetwork import QLocalSocket

        sock = QLocalSocket()
        sock.connectToServer(self.server_name)
        if not sock.waitForConnected(timeout_ms):
            return False
        raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        sock.write(raw)
        sock.flush()
        sock.waitForBytesWritten(timeout_ms)
        sock.disconnectFromServer()
        return True

    def start(self) -> bool:
        """Bind the local IPC server (cleaning stale Unix sockets left by hard crashes)."""
        from PySide6.QtNetwork import QLocalServer

        QLocalServer.removeServer(self.server_name)
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(self.server_name):
            return False
        server.newConnection.connect(self._handle_connection)
        self._server = server
        return True

    def _handle_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            client = self._server.nextPendingConnection()
            if client is None:
                continue
            client.waitForReadyRead(300)
            data = bytes(client.readAll()).decode("utf-8", errors="replace")
            client.disconnectFromServer()
            client.deleteLater()
            for line in data.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                    if isinstance(payload, dict):
                        self._on_message(payload)
                except json.JSONDecodeError:
                    pass

    def close(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None
