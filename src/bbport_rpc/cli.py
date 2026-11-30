# SPDX-License-Identifier: GPL-2.0-or-later
"""CLI entry point, launcher integration, and desktop shortcut installer."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from . import __version__
from .config import (
    PresenceConfig,
    default_config_path,
    load_config,
    save_config,
    xdg_data_home,
)
from .discord_ipc import DiscordIPC, find_ipc_sockets
from .monitor import SessionOrchestrator
from .presence import PresencePayload


def _find_icon(port_dir: Path) -> str:
    candidates = [
        port_dir.parent / "CUSA03173" / "sce_sys" / "icon0.png",
        port_dir / "packaging" / "bbport.png",
        xdg_data_home() / "icons" / "hicolor" / "256x256" / "apps" / "bbport.png",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return "bbport"


def _quote_arg(value: str) -> str:
    return f'"{value}"' if any(ch in value for ch in ' "\\') else value


def install_desktop_entries(config: PresenceConfig, script_path: Path | None = None) -> list[Path]:
    """Create GUI and direct-play .desktop shortcuts wired through this RPC wrapper."""
    if config.port_dir is None:
        raise FileNotFoundError("Could not locate bloodborne_pc directory; pass --port-dir")

    apps_dir = xdg_data_home() / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    icon = _find_icon(config.port_dir)
    if script_path is not None and script_path.is_file():
        base_cmd = [sys.executable, str(script_path.resolve())]
    else:
        base_cmd = [sys.executable, "-m", "bbport_rpc"]
    port_args = ["--port-dir", str(config.port_dir)]

    entries = [
        (
            apps_dir / "io.github.bbport.Launcher.desktop",
            (
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Bloodborne (bbport)\n"
                "GenericName=Bloodborne PC Launcher\n"
                "Comment=Native PS4 Translation Layer for Bloodborne (with Discord Rich Presence)\n"
                f"Exec={' '.join(_quote_arg(a) for a in [*base_cmd, '--gui', *port_args])}\n"
                f"Path={config.port_dir}\n"
                f"Icon={icon}\n"
                "Terminal=false\n"
                "Categories=Game;\n"
                "Keywords=bloodborne;bbport;ps4;\n"
                "StartupWMClass=io.github.bbport.Launcher\n"
            ),
        ),
        (
            apps_dir / "bloodborne-play.desktop",
            (
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Bloodborne\n"
                "GenericName=Bloodborne PC\n"
                "Comment=Play Bloodborne directly with saved bbport settings and Discord Rich Presence\n"
                f"Exec={' '.join(_quote_arg(a) for a in [*base_cmd, '--play', *port_args])}\n"
                f"Path={config.port_dir}\n"
                f"Icon={icon}\n"
                "Terminal=false\n"
                "Categories=Game;\n"
                "Keywords=bloodborne;bbport;ps4;play;\n"
                "StartupWMClass=bbport\n"
            ),
        ),
    ]

    written: list[Path] = []
    for path, content in entries:
        path.write_text(content, encoding="utf-8")
        written.append(path)

    cfg_path = default_config_path()
    existing: dict[str, object] = {}
    if cfg_path.is_file():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            pass
    existing["port_dir"] = str(config.port_dir)
    save_config(cfg_path, existing)
    return written


def run_test_ipc(config: PresenceConfig, duration: float = 5.0) -> int:
    """Connect to Discord IPC briefly and display a test Bloodborne presence."""
    sockets = find_ipc_sockets()
    if not sockets:
        print(
            "Error: no Discord IPC socket found (is Discord or Vesktop running?)",
            file=sys.stderr,
        )
        return 1

    print("Found IPC socket(s):", ", ".join(str(s) for s in sockets))
    rpc = DiscordIPC(config.client_id)
    if not rpc.connect():
        print(f"Error connecting to Discord IPC: {rpc.last_error}", file=sys.stderr)
        return 1

    payload = PresencePayload(
        details="Testing Rich Presence",
        state=config.default_state,
        large_image=config.large_image or None,
        large_text=config.large_text or None,
    )
    try:
        pid = os.getpid()
        if not rpc.set_activity(pid, int(time.time()), payload, buttons=config.buttons):
            print(f"Error setting activity: {rpc.last_error}", file=sys.stderr)
            return 1
        print(f"Connected! Showing 'Bloodborne' ({config.default_state}) for {duration:.0f}s...")
        time.sleep(max(0.5, duration))
    finally:
        rpc.clear_activity(os.getpid())
        print("Cleared activity and closed connection.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bbport-discord-rpc",
        description="Linux Discord Rich Presence companion for deadinside28/bloodborne_pc (bbport).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gui", action="store_true", help="Open bbport GTK4 launcher and watch bb-probe")
    mode.add_argument("--play", action="store_true", help="Launch Bloodborne directly without GUI launcher")
    mode.add_argument("--watch", action="store_true", help="Watch an already running bb-probe")
    mode.add_argument("--test-ipc", action="store_true", help="Test Discord IPC briefly and exit")
    mode.add_argument(
        "--install-desktop",
        action="store_true",
        help="Install ~/.local/share/applications desktop entries and save config",
    )
    mode.add_argument("--print-config", action="store_true", help="Print resolved configuration JSON")

    parser.add_argument("--port-dir", help="Path to bloodborne_pc directory")
    parser.add_argument("--client-id", help="Override Discord Application Client ID")
    parser.add_argument("--config", type=Path, help="Path to JSON config file")
    parser.add_argument("--duration", type=float, default=5.0, help="Duration for --test-ipc")
    parser.add_argument("--verbose", action="store_true", help="Print Rich Presence updates to stdout")
    parser.add_argument("--no-live", action="store_true", help="Disable live memory reading")
    parser.add_argument(
        "--no-activity",
        action="store_true",
        help="Show build stats instead of live actions (shops, NPCs, combat, menus)",
    )
    parser.add_argument("--no-boss", action="store_true", help="Hide active boss names")
    parser.add_argument("--no-boss-hp", action="store_true", help="Hide boss HP percentage")
    parser.add_argument("--no-build", action="store_true", help="Hide Blood Level and build archetype")
    parser.add_argument("--no-echoes", action="store_true", help="Hide Blood Echoes count")
    parser.add_argument("--no-insight", action="store_true", help="Hide Insight count")
    parser.add_argument("--no-deaths", action="store_true", help="Hide death counter and YOU DIED flash")
    parser.add_argument("--no-party", action="store_true", help="Hide co-op / PvP party status")
    return parser


def main(argv: list[str] | None = None, entry_script: Path | None = None) -> int:
    parser = build_parser()
    args, extra = parser.parse_known_args(argv)

    overrides = {
        "live_memory": False if args.no_live else None,
        "show_activity": False if args.no_activity else None,
        "show_boss": False if args.no_boss else None,
        "show_boss_hp": False if args.no_boss_hp else None,
        "show_build": False if args.no_build else None,
        "show_echoes": False if args.no_echoes else None,
        "show_insight": False if args.no_insight else None,
        "show_deaths": False if args.no_deaths else None,
        "show_death_flash": False if args.no_deaths else None,
        "show_party": False if args.no_party else None,
    }
    config = load_config(
        config_path=args.config,
        port_dir_override=args.port_dir,
        client_id_override=args.client_id,
        overrides=overrides,
    )

    if args.print_config:
        dump = asdict(config)
        dump["port_dir"] = str(config.port_dir) if config.port_dir else None
        print(json.dumps(dump, indent=2))
        return 0

    if args.install_desktop:
        candidate = entry_script or (Path(__file__).resolve().parents[2] / "bbport_discord_rpc.py")
        target = candidate if candidate.is_file() else None
        try:
            written = install_desktop_entries(config, target)
        except FileNotFoundError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        for path in written:
            print(f"Installed: {path}")
        print(f"Config saved: {default_config_path()}")
        return 0

    if args.test_ipc:
        return run_test_ipc(config, duration=args.duration)

    orchestrator = SessionOrchestrator(config, verbose=args.verbose)
    if args.watch:
        return orchestrator.run(child=None, watch_only=True)

    launcher_sh = config.launcher_sh
    if launcher_sh is None or not launcher_sh.is_file():
        print(
            "Error: could not find bbport launcher (launcher/bb-launcher.sh). "
            "Pass --port-dir /path/to/bloodborne_pc.",
            file=sys.stderr,
        )
        return 1

    cmd = [str(launcher_sh)]
    if args.play:
        cmd.append("--play")
    cmd.extend(extra)

    child = subprocess.Popen(cmd, cwd=str(config.port_dir))
    return orchestrator.run(child=child, watch_only=False)
