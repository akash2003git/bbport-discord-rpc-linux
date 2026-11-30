import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import threading
import unittest
from unittest import mock

from bbport_rpc.discord_ipc import OP_FRAME, OP_HANDSHAKE, DiscordIPC
from bbport_rpc.presence import PresencePayload


def recv_exact(conn: socket.socket, count: int) -> bytes:
    buf = b""
    while len(buf) < count:
        chunk = conn.recv(count - len(buf))
        if not chunk:
            raise EOFError("socket closed")
        buf += chunk
    return buf


class FakeDiscordServer:
    def __init__(self, sock_path: Path) -> None:
        self.frames: list[tuple[int, dict]] = []
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(str(sock_path))
        self._srv.listen(4)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        self._srv.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(1.0)
                while not self._stop.is_set():
                    try:
                        hdr = recv_exact(conn, 8)
                    except (EOFError, OSError, TimeoutError):
                        break
                    opcode, length = struct.unpack("<II", hdr)
                    body = json.loads(recv_exact(conn, length).decode("utf-8"))
                    self.frames.append((opcode, body))
                    reply = {"cmd": body.get("cmd", "DISPATCH"), "evt": "READY", "data": {}}
                    if opcode == OP_HANDSHAKE:
                        reply = {"cmd": "DISPATCH", "evt": "READY", "data": {"v": 1}}
                    raw = json.dumps(reply).encode("utf-8")
                    conn.sendall(struct.pack("<II", OP_FRAME, len(raw)) + raw)

    def close(self) -> None:
        self._stop.set()
        self._srv.close()
        self._thread.join(timeout=2.0)


class TestDiscordIPC(unittest.TestCase):
    def test_handshake_rich_activity_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = FakeDiscordServer(Path(tmp) / "discord-ipc-0")
            try:
                with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}, clear=False):
                    client = DiscordIPC("1573767625723609229")
                    self.assertTrue(client.connect(), client.last_error)
                    self.assertTrue(client.is_alive())
                    payload = PresencePayload(
                        details="Cathedral Ward",
                        state="Hosting Co-op • BL 30",
                        large_image="bloodborne",
                        large_text="Skill Build • BL 30",
                        small_image="bell_badge",
                        small_text="Hosting Co-op",
                        party_id="party123",
                        party_size=(2, 3),
                    )
                    buttons = [{"label": "bbport", "url": "https://github.com/deadinside28/bloodborne_pc"}]
                    self.assertTrue(client.set_activity(4242, 1700000000, payload, buttons=buttons))
                    client.clear_activity(4242)
                    self.assertFalse(client.connected)
            finally:
                srv.close()

            self.assertEqual(len(srv.frames), 3)
            self.assertEqual(srv.frames[0][0], OP_HANDSHAKE)
            act = srv.frames[1][1]["args"]["activity"]
            self.assertEqual(act["details"], "Cathedral Ward")
            self.assertEqual(act["assets"]["small_image"], "bell_badge")
            self.assertEqual(act["party"], {"id": "party123", "size": [2, 3]})
            self.assertEqual(act["buttons"], buttons)
            self.assertIsNone(srv.frames[2][1]["args"]["activity"])


if __name__ == "__main__":
    unittest.main()
