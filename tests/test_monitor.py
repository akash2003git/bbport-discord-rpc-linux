import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from bbport_rpc.cli import install_desktop_entries
from bbport_rpc.config import PresenceConfig, load_config
from bbport_rpc.game_data import GameSnapshot
from bbport_rpc.monitor import SessionOrchestrator
from tests.test_discord_ipc import FakeDiscordServer


class TestConfigAndOrchestrator(unittest.TestCase):
    def test_load_config_from_json_and_install_desktop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            port_dir = tmp_path / "bloodborne_pc"
            (port_dir / "launcher").mkdir(parents=True)
            (port_dir / "launcher" / "bb-launcher.sh").write_text("#!/bin/sh\n")
            (port_dir / "VERSION").write_text("0.7\n")

            cfg_file = tmp_path / "config.json"
            cfg_file.write_text(
                json.dumps({"port_dir": str(port_dir), "show_deaths": False}),
                encoding="utf-8",
            )
            cfg = load_config(config_path=cfg_file)
            self.assertEqual(cfg.port_dir, port_dir.resolve())
            self.assertEqual(cfg.port_version, "0.7")
            self.assertFalse(cfg.show_deaths)

            script = tmp_path / "bbport_discord_rpc.py"
            script.write_text("#!/usr/bin/env python3\n")
            with mock.patch.dict(
                os.environ,
                {"XDG_DATA_HOME": str(tmp_path / "data"), "XDG_CONFIG_HOME": str(tmp_path / "cfg")},
                clear=False,
            ):
                written = install_desktop_entries(cfg, script)
                self.assertEqual(len(written), 2)
                self.assertIn("--play", written[1].read_text())

    def test_orchestrator_rate_limits_and_skips_duplicate_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = FakeDiscordServer(Path(tmp) / "discord-ipc-0")
            probes = [None, 7777, 7777, 7777, 7777, None]
            snaps = [
                GameSnapshot(True, False),
                GameSnapshot(True, False),
                GameSnapshot(True, True, area_name="Hunter's Dream", hp=500, max_hp=500),
                GameSnapshot(True, True, area_name="Central Yharnam", hp=500, max_hp=500),
            ]
            p_idx = 0
            s_idx = 0

            def fake_probe(_bin=None):
                nonlocal p_idx
                val = probes[min(p_idx, len(probes) - 1)]
                p_idx += 1
                return val

            def fake_read(_mem):
                nonlocal s_idx
                val = snaps[min(s_idx, len(snaps) - 1)]
                s_idx += 1
                return val

            class FakeChild:
                def __init__(self) -> None:
                    self.returncode = None
                    self.calls = 0

                def poll(self):
                    self.calls += 1
                    if self.calls >= 6:
                        self.returncode = 0
                    return self.returncode

            cfg = PresenceConfig(port_version="0.7", poll_interval_sec=0.01, min_update_sec=0.0)
            orch = SessionOrchestrator(cfg)
            try:
                with (
                    mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}, clear=False),
                    mock.patch("bbport_rpc.monitor.find_probe_pid", side_effect=fake_probe),
                    mock.patch.object(orch.state_reader, "read", side_effect=fake_read),
                ):
                    code = orch.run(child=FakeChild(), watch_only=False)
                    self.assertEqual(code, 0)
            finally:
                srv.close()

            sent_details = [
                f[1]["args"]["activity"]["details"]
                for f in srv.frames
                if f[1].get("cmd") == "SET_ACTIVITY" and f[1]["args"]["activity"] is not None
            ]
            self.assertEqual(sent_details, ["Main Menu", "Hunter's Dream", "Central Yharnam"])


if __name__ == "__main__":
    unittest.main()
