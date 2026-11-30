# SPDX-License-Identifier: GPL-2.0-or-later
"""Session lifecycle orchestrator tying process discovery, memory reader, logic, and IPC."""

from __future__ import annotations

import signal
import subprocess
import time

from .config import PresenceConfig
from .discord_ipc import DiscordIPC
from .presence import PresencePayload, PresenceTracker
from .proc_memory import ProcessMemoryReader, find_probe_pid
from .reader import REQUIRED_IMAGE_OFFSETS, GameStateReader


class SessionOrchestrator:
    """Monitors bb-probe and pushes rate-limited Rich Presence updates to Discord."""

    def __init__(
        self,
        config: PresenceConfig,
        verbose: bool = False,
    ) -> None:
        self.config = config
        self.verbose = verbose
        self.rpc = DiscordIPC(config.client_id)
        self.tracker = PresenceTracker()
        self.state_reader = GameStateReader()

    def _poll_once(
        self,
        probe_pid: int | None,
        mem_reader: ProcessMemoryReader | None,
        session_start: int | None,
        last_sent: PresencePayload | None,
        last_update_mono: float,
    ) -> tuple[int | None, ProcessMemoryReader | None, int | None, PresencePayload | None, float]:
        if probe_pid is None:
            return None, None, None, None, last_update_mono

        if mem_reader is None or mem_reader.pid != probe_pid:
            session_start = session_start if session_start is not None else int(time.time())
            mem_reader = ProcessMemoryReader(
                probe_pid, required_offsets=REQUIRED_IMAGE_OFFSETS
            )
            self.tracker.reset()
            last_sent = None

        if not self.rpc.is_alive():
            if self.rpc.connect():
                last_sent = None

        if self.rpc.connected and session_start is not None:
            now_mono = time.monotonic()
            snapshot = (
                self.state_reader.read(mem_reader)
                if self.config.live_memory
                else self.state_reader.read(None)
            )
            payload = self.tracker.build_payload(snapshot, self.config, now_mono=now_mono)
            due = (now_mono - last_update_mono) >= self.config.min_update_sec
            if last_sent is None or (payload != last_sent and due):
                if self.rpc.set_activity(
                    probe_pid,
                    session_start,
                    payload,
                    buttons=self.config.buttons,
                ):
                    last_sent = payload
                    last_update_mono = now_mono
                    if self.verbose:
                        print(f"[rpc] {payload.details} | {payload.state}", flush=True)
                else:
                    last_sent = None

        return probe_pid, mem_reader, session_start, last_sent, last_update_mono

    def run(
        self,
        child: subprocess.Popen[bytes] | None = None,
        watch_only: bool = False,
    ) -> int:
        stop_requested = False

        def _handle_signal(_signum: int, _frame: object) -> None:
            nonlocal stop_requested
            stop_requested = True

        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)

        active_pid: int | None = None
        mem_reader: ProcessMemoryReader | None = None
        session_start: int | None = None
        last_sent: PresencePayload | None = None
        last_update_mono = 0.0

        try:
            while not stop_requested:
                probe_pid = find_probe_pid(self.config.probe_bin)
                if probe_pid is not None:
                    active_pid, mem_reader, session_start, last_sent, last_update_mono = (
                        self._poll_once(
                            probe_pid,
                            mem_reader,
                            session_start,
                            last_sent,
                            last_update_mono,
                        )
                    )
                else:
                    if active_pid is not None:
                        self.rpc.clear_activity(active_pid)
                        active_pid = None
                        mem_reader = None
                        session_start = None
                        last_sent = None
                        self.tracker.reset()
                    elif self.rpc.connected:
                        self.rpc.close()

                if not watch_only and child is not None:
                    if child.poll() is not None and probe_pid is None:
                        break

                time.sleep(self.config.poll_interval_sec)
        finally:
            if active_pid is not None:
                self.rpc.clear_activity(active_pid)
            self.rpc.close()
            if child is not None and child.poll() is None and stop_requested:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()

        if child is not None and child.returncode is not None:
            return int(child.returncode)
        return 0
