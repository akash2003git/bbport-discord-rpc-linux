# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure business logic mapping live game state and session history to Discord payloads."""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
import uuid

from .config import PresenceConfig
from .game_data import (
    LOADING_SCREEN_DEATH,
    SESSION_STATE_GUEST,
    SESSION_STATE_HOST,
    GameSnapshot,
    area_image_key,
    classify_talk_id,
)

DISCORD_FIELD_MAX = 128

_SHOP_KEYWORDS = ("Shopping", "Shop")
_WORKSHOP_KEYWORDS = ("Fortifying", "Repairing", "Memorizing", "Organizing", "Workbench")
_LAMP_KEYWORDS = ("Lamp", "Headstone", "Altar")


def _truncate_field(text: str, limit: int = DISCORD_FIELD_MAX) -> str:
    """Trim a Discord Rich Presence field at separator boundaries when possible."""
    if len(text) <= limit:
        return text
    parts = text.split(" • ")
    while len(parts) > 1 and len(" • ".join(parts)) > limit:
        parts.pop()
    joined = " • ".join(parts)
    if len(joined) <= limit:
        return joined
    return joined[: limit - 1].rstrip() + "…"


def _classify_menu_kind(activity: str) -> str:
    if any(word in activity for word in _SHOP_KEYWORDS):
        return "shop"
    if any(word in activity for word in _WORKSHOP_KEYWORDS):
        return "workshop"
    if any(word in activity for word in _LAMP_KEYWORDS):
        return "lamp"
    return "menu"


@dataclass(frozen=True)
class PresencePayload:
    """Resolved Rich Presence fields passed to the Discord IPC transport."""

    details: str
    state: str
    large_image: str | None = None
    large_text: str | None = None
    small_image: str | None = None
    small_text: str | None = None
    party_id: str | None = None
    party_size: tuple[int, int] | None = None


class PresenceTracker:
    """Tracks per-session deaths, combat/idle state, party IDs, and formats Presence cards."""

    def __init__(self) -> None:
        self.deaths = 0
        self._was_alive: bool | None = None
        self._death_flash_until = 0.0
        self._party_id: str | None = None
        self._combat_until = 0.0
        self._last_pos: tuple[float, float, float] | None = None
        self._last_move_mono: float | None = None

    def reset(self) -> None:
        self.deaths = 0
        self._was_alive = None
        self._death_flash_until = 0.0
        self._party_id = None
        self._combat_until = 0.0
        self._last_pos = None
        self._last_move_mono = None

    def _update_death_edge(
        self, snapshot: GameSnapshot, config: PresenceConfig, now_mono: float
    ) -> bool:
        if not snapshot.in_world or snapshot.hp is None:
            if not snapshot.in_world:
                self._was_alive = None
            return now_mono < self._death_flash_until and snapshot.in_world

        alive = snapshot.hp > 0
        if self._was_alive is True and not alive:
            self.deaths += 1
            if config.show_death_flash:
                self._death_flash_until = now_mono + config.death_flash_sec
        self._was_alive = alive
        return config.show_death_flash and now_mono < self._death_flash_until

    def _update_combat_state(
        self, snapshot: GameSnapshot, config: PresenceConfig, now_mono: float
    ) -> bool:
        busy_non_combat = (
            not snapshot.in_world
            or snapshot.hp == 0
            or snapshot.is_loading
            or snapshot.in_cutscene
            or snapshot.resting_at_lamp
            or snapshot.area_name == "Hunter's Dream"
        )
        if busy_non_combat:
            self._combat_until = 0.0
            return False

        heavy_stamina_spend = (
            not snapshot.menu_activity
            and snapshot.talking_id is None
            and snapshot.stamina is not None
            and snapshot.max_stamina is not None
            and snapshot.max_stamina > 0
            and snapshot.stamina <= int(snapshot.max_stamina * 0.70)
        )
        if snapshot.player_damaged or heavy_stamina_spend:
            self._combat_until = now_mono + config.combat_hold_sec
        return now_mono < self._combat_until

    def _update_idle_state(
        self, snapshot: GameSnapshot, config: PresenceConfig, now_mono: float
    ) -> bool:
        if not snapshot.in_world or snapshot.position is None or snapshot.is_loading:
            self._last_pos = None
            self._last_move_mono = None
            return False

        if self._last_pos is None or self._last_move_mono is None:
            self._last_pos = snapshot.position
            self._last_move_mono = now_mono
            return False

        dx = snapshot.position[0] - self._last_pos[0]
        dy = snapshot.position[1] - self._last_pos[1]
        dz = snapshot.position[2] - self._last_pos[2]
        if math.sqrt(dx * dx + dy * dy + dz * dz) > 0.5:
            self._last_pos = snapshot.position
            self._last_move_mono = now_mono
            return False

        return (now_mono - self._last_move_mono) >= config.idle_threshold_sec

    def _resolve_party(
        self, snapshot: GameSnapshot, config: PresenceConfig
    ) -> tuple[str | None, tuple[int, int] | None, str | None]:
        in_multiplayer = (
            config.show_party
            and snapshot.in_world
            and snapshot.session_state in (SESSION_STATE_HOST, SESSION_STATE_GUEST)
            and snapshot.party_members >= 2
        )
        if not in_multiplayer:
            self._party_id = None
            return None, None, None

        if self._party_id is None:
            self._party_id = uuid.uuid4().hex

        max_hunters = (
            5
            if os.environ.get("SHADPS4_BBSC_FIVE_HUNTERS") == "1" or snapshot.party_members > 3
            else 3
        )
        size = (min(snapshot.party_members, max_hunters), max_hunters)
        if snapshot.session_state == SESSION_STATE_HOST:
            role_label = "PvP / Co-op" if snapshot.invaders > 0 else "Hosting Co-op"
        elif snapshot.invaders > 0 and snapshot.cooperators == 0:
            role_label = "Invading"
        else:
            role_label = "Co-op"
        return self._party_id, size, role_label

    def _resolve_activity(
        self,
        snapshot: GameSnapshot,
        config: PresenceConfig,
        death_active: bool,
        boss_name: str | None,
        party_label: str | None,
        combat_active: bool,
        idle_active: bool,
    ) -> tuple[str | None, str | None]:
        if death_active:
            return "YOU DIED", "death"
        if config.show_activity and snapshot.in_cutscene:
            return "Watching a Cutscene", "cutscene"
        if config.show_activity and snapshot.is_loading:
            label = (
                "Respawning..."
                if snapshot.loading_screen_id == LOADING_SCREEN_DEATH
                else "Loading..."
            )
            return label, "loading"
        if boss_name:
            hp_suffix = (
                f" ({snapshot.boss_hp_pct}%)"
                if config.show_boss_hp and snapshot.boss_hp_pct is not None
                else ""
            )
            prefix = f"{party_label}: " if party_label else "Fighting "
            return f"{prefix}{boss_name}{hp_suffix}", "boss"

        if config.show_activity:
            if snapshot.menu_activity:
                return snapshot.menu_activity, _classify_menu_kind(snapshot.menu_activity)
            if snapshot.talking_id is not None:
                kind, label = classify_talk_id(snapshot.talking_id)
                return label, kind
            if snapshot.resting_at_lamp:
                label = (
                    "At Awakening Headstone"
                    if snapshot.area_name == "Hunter's Dream"
                    else "Resting at Lamp"
                )
                return label, "lamp"

        if party_label:
            return party_label, "coop"

        if not config.show_activity:
            return None, None
        if combat_active:
            return "In Combat", "combat"
        if snapshot.area_name == "Hunter's Dream":
            return ("Resting in the Dream" if idle_active else "Preparing for the Hunt"), "explore"
        return ("Resting" if idle_active else "Exploring"), "explore"

    def _format_tooltip(self, snapshot: GameSnapshot, config: PresenceConfig) -> str:
        if not (config.show_stats_tooltip and snapshot.in_world):
            return config.large_text

        parts: list[str] = []
        if snapshot.hp is not None and snapshot.max_hp is not None:
            parts.append(f"HP {snapshot.hp}/{snapshot.max_hp}")
        if config.show_deaths:
            unit = "Death" if self.deaths == 1 else "Deaths"
            parts.append(f"{self.deaths} {unit}")
        if not parts:
            return config.large_text
        return _truncate_field(" • ".join(parts))

    def _format_small_badge(
        self,
        config: PresenceConfig,
        activity_kind: str | None,
        activity_text: str | None,
        boss_name: str | None,
        party_label: str | None,
    ) -> tuple[str | None, str | None]:
        if activity_kind == "death":
            key, label = "death", "YOU DIED"
        elif activity_kind == "boss" and boss_name:
            key, label = "boss", f"Boss: {boss_name}"
        elif activity_kind == "coop" and party_label:
            key, label = "coop", party_label
        elif activity_kind and activity_kind in config.small_images and activity_text:
            key, label = activity_kind, activity_text
        else:
            key, label = "solo", config.default_state

        asset = config.small_images.get(key)
        return (asset, _truncate_field(label)) if asset else (None, None)

    def _build_state_line(
        self,
        snapshot: GameSnapshot,
        config: PresenceConfig,
        death_active: bool,
        boss_name: str | None,
        party_label: str | None,
        activity_text: str | None,
    ) -> str:
        if config.show_activity and activity_text:
            return _truncate_field(activity_text)

        parts: list[str] = []
        if activity_text:
            parts.append(activity_text)

        if config.show_build and snapshot.level is not None and not death_active:
            if (
                not config.show_activity
                and snapshot.build_name
                and not boss_name
                and not party_label
            ):
                parts.append(f"BL {snapshot.level} ({snapshot.build_name})")
            else:
                parts.append(f"BL {snapshot.level}")

        if not config.show_activity and not (death_active or boss_name):
            if config.show_echoes and snapshot.echoes is not None:
                parts.append(f"{snapshot.echoes:,} Echoes")
            if config.show_insight and snapshot.insight is not None:
                parts.append(f"{snapshot.insight} Insight")

        if config.show_deaths and self.deaths > 0:
            unit = "Death" if self.deaths == 1 else "Deaths"
            parts.append(f"{self.deaths} {unit}")

        return _truncate_field(" • ".join(parts)) if parts else config.default_state

    def build_payload(
        self,
        snapshot: GameSnapshot,
        config: PresenceConfig,
        now_mono: float = 0.0,
    ) -> PresencePayload:
        """Convert a GameSnapshot into the exact Discord Rich Presence payload."""
        if not snapshot.memory_accessible:
            return PresencePayload(
                details=config.fallback_details,
                state=config.default_state,
                large_image=config.large_image or None,
                large_text=config.large_text or None,
            )

        death_active = self._update_death_edge(snapshot, config, now_mono)
        combat_active = self._update_combat_state(snapshot, config, now_mono)
        idle_active = self._update_idle_state(snapshot, config, now_mono)

        if not snapshot.in_world:
            details = "Main Menu"
            state = config.default_state
            if config.show_activity:
                if snapshot.in_cutscene:
                    details = "Opening Cutscene"
                elif snapshot.is_loading:
                    details = "Loading..."
                elif snapshot.menu_activity:
                    details = snapshot.menu_activity
                elif snapshot.on_title is True:
                    details = "Title Screen"
            return PresencePayload(
                details=_truncate_field(details),
                state=_truncate_field(state),
                large_image=config.large_image or None,
                large_text=config.large_text or None,
            )

        area_name = snapshot.area_name or config.fallback_details
        boss_name = snapshot.boss_name if config.show_boss else None
        party_id, party_size, party_label = self._resolve_party(snapshot, config)
        activity_text, activity_kind = self._resolve_activity(
            snapshot,
            config,
            death_active,
            boss_name,
            party_label,
            combat_active,
            idle_active,
        )
        state_text = self._build_state_line(
            snapshot,
            config,
            death_active,
            boss_name,
            party_label,
            activity_text,
        )

        large_image = (
            area_image_key(area_name)
            if config.area_images and snapshot.area_name
            else (config.large_image or None)
        )
        small_image, small_text = self._format_small_badge(
            config, activity_kind, activity_text, boss_name, party_label
        )

        return PresencePayload(
            details=_truncate_field(area_name),
            state=state_text,
            large_image=large_image,
            large_text=self._format_tooltip(snapshot, config) if large_image else None,
            small_image=small_image,
            small_text=small_text,
            party_id=party_id,
            party_size=party_size,
        )
