# SPDX-License-Identifier: GPL-2.0-or-later
"""Dependency-free Discord Unix domain socket IPC transport."""

from __future__ import annotations

import json
import os
from pathlib import Path
import select
import socket
import struct
import uuid

from .presence import PresencePayload

OP_HANDSHAKE = 0
OP_FRAME = 1
MAX_FRAME_BYTES = 1024 * 1024


def find_ipc_sockets() -> list[Path]:
    """Return candidate Discord / arRPC Unix socket paths in priority order."""
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    search_dirs: list[str] = []
    if runtime_dir:
        search_dirs.extend([
            runtime_dir,
            os.path.join(runtime_dir, "app", "com.discordapp.Discord"),
            os.path.join(runtime_dir, "snap.discord"),
        ])
    for var in ("TMPDIR", "TMP", "TEMP"):
        value = os.environ.get(var)
        if value:
            search_dirs.append(value)
    search_dirs.append("/tmp")

    seen: set[Path] = set()
    sockets: list[Path] = []
    for base in search_dirs:
        if not os.path.isdir(base):
            continue
        for idx in range(10):
            candidate = Path(base) / f"discord-ipc-{idx}"
            if candidate not in seen and candidate.exists():
                seen.add(candidate)
                sockets.append(candidate)
    return sockets


def recv_exact(sock: socket.socket, count: int) -> bytes:
    """Read `count` bytes cleanly or raise ConnectionError."""
    chunks: list[bytes] = []
    remaining = count
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("Discord IPC socket closed")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _is_error_reply(reply: dict) -> bool:
    return reply.get("evt") == "ERROR" or reply.get("cmd") == "ERROR"


def build_activity_dict(
    payload: PresencePayload,
    start_ts: int,
    buttons: list[dict[str, str]] | None = None,
) -> dict[str, object]:
    """Serialize a PresencePayload into Discord's SET_ACTIVITY activity schema."""
    activity: dict[str, object] = {
        "details": payload.details,
        "state": payload.state,
        "timestamps": {"start": int(start_ts)},
    }
    assets: dict[str, str] = {}
    if payload.large_image:
        assets["large_image"] = payload.large_image
        if payload.large_text:
            assets["large_text"] = payload.large_text
    if payload.small_image:
        assets["small_image"] = payload.small_image
        if payload.small_text:
            assets["small_text"] = payload.small_text
    if assets:
        activity["assets"] = assets

    if payload.party_id and payload.party_size:
        activity["party"] = {
            "id": payload.party_id,
            "size": [payload.party_size[0], payload.party_size[1]],
        }
    if buttons:
        activity["buttons"] = buttons[:2]
    return activity


class DiscordIPC:
    """Manages connection, SET_ACTIVITY frames, and cleanup on discord-ipc-N."""

    def __init__(self, client_id: str) -> None:
        self.client_id = str(client_id)
        self.sock: socket.socket | None = None
        self.last_error = ""

    @property
    def connected(self) -> bool:
        return self.sock is not None

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _send_frame(self, opcode: int, payload: dict) -> None:
        if self.sock is None:
            raise ConnectionError("Not connected to Discord IPC")
        body = json.dumps(payload).encode("utf-8")
        self.sock.sendall(struct.pack("<II", opcode, len(body)) + body)

    def _recv_frame(self) -> tuple[int, dict]:
        if self.sock is None:
            raise ConnectionError("Not connected to Discord IPC")
        header = recv_exact(self.sock, 8)
        opcode, length = struct.unpack("<II", header)
        if length > MAX_FRAME_BYTES:
            raise ValueError(f"Discord IPC frame too large: {length} bytes")
        raw = recv_exact(self.sock, length)
        return opcode, json.loads(raw.decode("utf-8"))

    def connect(self) -> bool:
        self.close()
        self.last_error = ""
        candidates = find_ipc_sockets()
        if not candidates:
            self.last_error = "No discord-ipc socket found"
            return False

        for path in candidates:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.settimeout(3.0)
                sock.connect(str(path))
                self.sock = sock
                self._send_frame(OP_HANDSHAKE, {"v": 1, "client_id": self.client_id})
                _op, reply = self._recv_frame()
                if _is_error_reply(reply):
                    self.last_error = json.dumps(reply)
                    self.close()
                    continue
                sock.settimeout(2.0)
                return True
            except (OSError, ValueError, ConnectionError, json.JSONDecodeError) as exc:
                self.last_error = str(exc)
                self.close()
        return False

    def set_activity(
        self,
        pid: int,
        start_ts: int,
        payload: PresencePayload,
        buttons: list[dict[str, str]] | None = None,
    ) -> bool:
        frame = {
            "cmd": "SET_ACTIVITY",
            "args": {
                "pid": int(pid),
                "activity": build_activity_dict(payload, start_ts, buttons),
            },
            "nonce": str(uuid.uuid4()),
        }
        try:
            self._send_frame(OP_FRAME, frame)
            _op, reply = self._recv_frame()
            if _is_error_reply(reply):
                self.last_error = json.dumps(reply)
                self.close()
                return False
            return True
        except (OSError, ValueError, ConnectionError, json.JSONDecodeError) as exc:
            self.last_error = str(exc)
            self.close()
            return False

    def clear_activity(self, pid: int) -> None:
        if self.sock is None:
            return
        frame = {
            "cmd": "SET_ACTIVITY",
            "args": {"pid": int(pid), "activity": None},
            "nonce": str(uuid.uuid4()),
        }
        try:
            self.sock.settimeout(1.0)
            self._send_frame(OP_FRAME, frame)
            self._recv_frame()
        except (OSError, ValueError, ConnectionError, json.JSONDecodeError):
            pass
        finally:
            self.close()

    def is_alive(self) -> bool:
        if self.sock is None:
            return False
        try:
            readable, _, _ = select.select([self.sock], [], [], 0)
            while readable:
                _op, reply = self._recv_frame()
                if _is_error_reply(reply):
                    self.last_error = json.dumps(reply)
                    self.close()
                    return False
                readable, _, _ = select.select([self.sock], [], [], 0)
            return True
        except (OSError, ValueError, ConnectionError, json.JSONDecodeError):
            self.close()
            return False
