# SPDX-License-Identifier: GPL-2.0-or-later
"""Configuration loading and bbport directory discovery."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import Any

DEFAULT_CLIENT_ID = "1573767625723609229"
DEFAULT_LARGE_IMAGE = "icon0"


def xdg_config_home() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    return Path(base).expanduser() if base else Path.home() / ".config"


def xdg_data_home() -> Path:
    base = os.environ.get("XDG_DATA_HOME")
    return Path(base).expanduser() if base else Path.home() / ".local" / "share"


def default_config_path() -> Path:
    return xdg_config_home() / "bbport-discord-rpc" / "config.json"


def _is_valid_port_dir(path: Path) -> bool:
    return (path / "launcher" / "bb-launcher.sh").is_file() or (path / "out" / "bb-probe").is_file()


def discover_port_dir(explicit: str | Path | None = None) -> Path | None:
    """Resolve the bbport repository/installation directory."""
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_dir = os.environ.get("BBPORT_DIR")
    if env_dir:
        candidates.append(Path(env_dir).expanduser())

    candidates.extend([
        Path.home() / "Games" / "Bloodborne" / "bloodborne_pc",
        Path.home() / "Games" / "bloodborne_pc",
        Path.home() / "bloodborne_pc",
        Path.cwd() / "bloodborne_pc",
        Path.cwd(),
    ])

    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve() if candidate.exists() else candidate
        if resolved in seen:
            continue
        seen.add(resolved)
        if _is_valid_port_dir(resolved):
            return resolved
    return None


def read_port_version(port_dir: Path | None) -> str:
    """Read VERSION from the bbport directory if present."""
    if port_dir is None:
        return ""
    try:
        return (port_dir / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


@dataclass(frozen=True)
class PresenceConfig:
    """Runtime settings controlling Discord Rich Presence behavior and privacy."""

    client_id: str = DEFAULT_CLIENT_ID
    port_dir: Path | None = None
    port_version: str = ""
    fallback_details: str = "Hunting in Yharnam"
    custom_state: str = ""
    large_image: str = DEFAULT_LARGE_IMAGE
    large_text: str = "Bloodborne"
    area_images: bool = False
    small_images: dict[str, str] = field(default_factory=dict)
    buttons: list[dict[str, str]] = field(default_factory=list)
    live_memory: bool = True
    show_activity: bool = True
    show_boss: bool = True
    show_boss_hp: bool = True
    show_build: bool = True
    show_echoes: bool = True
    show_insight: bool = True
    show_stats_tooltip: bool = True
    show_deaths: bool = True
    show_death_flash: bool = True
    show_party: bool = True
    death_flash_sec: float = 8.0
    combat_hold_sec: float = 6.0
    idle_threshold_sec: float = 45.0
    poll_interval_sec: float = 2.0
    min_update_sec: float = 4.0

    @property
    def probe_bin(self) -> Path | None:
        if self.port_dir is None:
            return None
        return (self.port_dir / "out" / "bb-probe").resolve()

    @property
    def launcher_sh(self) -> Path | None:
        if self.port_dir is None:
            return None
        return self.port_dir / "launcher" / "bb-launcher.sh"

    @property
    def default_state(self) -> str:
        if self.custom_state:
            return self.custom_state
        if self.port_version:
            return f"Native PC • bbport v{self.port_version}"
        return "Native PC • bbport"


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def _load_json_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def load_config(
    config_path: Path | None = None,
    port_dir_override: str | None = None,
    client_id_override: str | None = None,
    overrides: dict[str, Any] | None = None,
) -> PresenceConfig:
    """Build PresenceConfig from config.json, environment variables, and CLI overrides."""
    file_cfg = _load_json_config(config_path or default_config_path())
    merged_overrides = {k: v for k, v in (overrides or {}).items() if v is not None}

    raw_port_dir = port_dir_override or merged_overrides.get("port_dir") or file_cfg.get("port_dir")
    port_dir = discover_port_dir(raw_port_dir)
    port_version = read_port_version(port_dir)

    client_id = str(
        client_id_override
        or merged_overrides.get("client_id")
        or os.environ.get("BB_RPC_CLIENT_ID")
        or file_cfg.get("client_id")
        or DEFAULT_CLIENT_ID
    )

    def get_bool(key: str, env_name: str, default: bool) -> bool:
        if key in merged_overrides:
            return bool(merged_overrides[key])
        if env_name in os.environ:
            return _parse_bool_env(env_name, default)
        if key in file_cfg:
            return bool(file_cfg[key])
        return default

    raw_small = file_cfg.get("small_images")
    small_images = {str(k): str(v) for k, v in raw_small.items()} if isinstance(raw_small, dict) else {}

    raw_buttons = file_cfg.get("buttons")
    buttons: list[dict[str, str]] = []
    if isinstance(raw_buttons, list):
        for item in raw_buttons[:2]:
            if isinstance(item, dict) and item.get("label") and item.get("url"):
                buttons.append({"label": str(item["label"]), "url": str(item["url"])})

    return PresenceConfig(
        client_id=client_id,
        port_dir=port_dir,
        port_version=port_version,
        fallback_details=str(
            os.environ.get("BB_RPC_DETAILS")
            or file_cfg.get("fallback_details")
            or "Hunting in Yharnam"
        ),
        custom_state=str(os.environ.get("BB_RPC_STATE") or file_cfg.get("state") or ""),
        large_image=str(
            os.environ.get("BB_RPC_LARGE_IMAGE") or file_cfg.get("large_image") or DEFAULT_LARGE_IMAGE
        ),
        large_text=str(
            os.environ.get("BB_RPC_LARGE_TEXT") or file_cfg.get("large_text") or "Bloodborne"
        ),
        area_images=get_bool("area_images", "BB_RPC_AREA_IMAGES", False),
        small_images=small_images,
        buttons=buttons,
        live_memory=get_bool("live_memory", "BB_RPC_LIVE", True),
        show_activity=get_bool("show_activity", "BB_RPC_SHOW_ACTIVITY", True),
        show_boss=get_bool("show_boss", "BB_RPC_SHOW_BOSS", True),
        show_boss_hp=get_bool("show_boss_hp", "BB_RPC_SHOW_BOSS_HP", True),
        show_build=get_bool("show_build", "BB_RPC_SHOW_BUILD", True),
        show_echoes=get_bool("show_echoes", "BB_RPC_SHOW_ECHOES", True),
        show_insight=get_bool("show_insight", "BB_RPC_SHOW_INSIGHT", True),
        show_stats_tooltip=get_bool("show_stats_tooltip", "BB_RPC_SHOW_STATS_TOOLTIP", True),
        show_deaths=get_bool("show_deaths", "BB_RPC_SHOW_DEATHS", True),
        show_death_flash=get_bool("show_death_flash", "BB_RPC_SHOW_DEATH_FLASH", True),
        show_party=get_bool("show_party", "BB_RPC_SHOW_PARTY", True),
    )


def save_config(path: Path, data: dict[str, Any]) -> None:
    """Persist user configuration to JSON atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
