# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only adapter extracting Bloodborne 1.09 GameSnapshot values from bb-probe memory."""

from __future__ import annotations

import math
import struct
from typing import NamedTuple

from .game_data import (
    BOSS_GAUGE_PTR_OFFSET,
    BOSS_HANDLE_OFF,
    BOSS_ID_OFF,
    BOSS_SLOT_COUNT,
    BOSS_SLOT_STRIDE,
    CHR_BLOCK_ARRAY_OFF,
    CHR_BLOCK_COUNT_OFF,
    CHR_BLOCK_ENTRY_STRIDE,
    CHR_HP_MODULE_OFF,
    CHR_HP_OFF,
    CHR_LOCAL_PLAYER_OFF,
    CHR_MAX_STAMINA_OFF,
    CHR_MODULES_OFF,
    CHR_STAMINA_OFF,
    CHR_PHYSICS_MODULE_OFF,
    CHR_POS_VEC_OFF,
    CHR_PROXY_DATA_OFF,
    CHR_PROXY_OFF,
    CURRENT_MAP_LIST_PTR_OFFSET,
    GLOBAL_POPULATION_PTR_OFF,
    GLOBAL_STATE_PTR_OFFSET,
    MAP_ENTRY_STRIDE,
    MATCHING_SESSION_STATE_OFF,
    MATCHING_STATE_PTR_OFFSET,
    MENU_CONTAINER_COUNT_OFF,
    MENU_CONTAINER_MAX_SCENES,
    MENU_CONTAINER_SLOTS_OFF,
    MENU_FLOW_OVERLAY_SCENE_OFF,
    MENU_FLOW_PAST_TITLE_OFF,
    MENU_FLOW_PTR_OFFSET,
    MENU_FLOW_SCENE_CONTAINER_OFF,
    MENU_MAN_LEVEL_UP_OFF,
    MENU_MAN_LOADING_SCREEN_ID_OFF,
    MENU_MAN_LOADING_STATE_OFF,
    MENU_MAN_PTR_OFFSET,
    MENU_MAN_REPAIR_OFF,
    MENU_MAN_RUNES_OFF,
    MENU_MAN_SHOP_OFF,
    MENU_MAN_STORAGE_OFF,
    MENU_MAN_UPGRADE_OFF,
    MENU_SCENE_ACTIVITIES,
    MENU_SCENE_NAME_PTR_OFF,
    PLAYER_SLOT_MANAGER_PTR_OFFSET,
    POP_ALL_OFF,
    POP_COOP_OFF,
    POP_INVADER_OFF,
    REMO_FLAG_PLAYING,
    REMO_MAN_FLAGS_OFF,
    REMO_MAN_OWNER_PTR_OFFSET,
    REMO_OWNER_MAN_OFF,
    SLOT_ARCANE_OFF,
    SLOT_BLOODTINGE_OFF,
    SLOT_ECHOES_OFF,
    SLOT_ENDURANCE_OFF,
    SLOT_INSIGHT_OFF,
    SLOT_LEVEL_OFF,
    SLOT_LOCAL_DATA_OFF,
    SLOT_SKILL_OFF,
    SLOT_STRENGTH_OFF,
    SLOT_VITALITY_OFF,
    TALK_IS_BONFIRE_BEGIN_OFF,
    TALK_NOW_ID_OFF,
    TALK_PLAYER_DAMAGED_OFF,
    USING_LAMP_OFFSET,
    WORLD_CHR_BLOCK_BASE_OFF,
    WORLD_CHR_BLOCK_COUNT,
    WORLD_CHR_MAN_PTR_OFFSET,
    WORLD_TALK_MAN_PTR_OFFSET,
    BuildStats,
    GameSnapshot,
    classify_build,
    format_area_name,
    format_boss_name,
)
from .proc_memory import ProcessMemoryReader

REQUIRED_IMAGE_OFFSETS = (
    CURRENT_MAP_LIST_PTR_OFFSET,
    BOSS_GAUGE_PTR_OFFSET,
)

_GENERIC_SCENE_NAMES = frozenset({"inventory", "Fe", "Fade", "commandList"})
_LOADING_SCENE_NAMES = frozenset({"NowLoading", "NowLoading2", "Trial_NowLoading"})


class _MenuFlowState(NamedTuple):
    has_flow: bool
    on_title: bool | None
    scene_name: str | None
    has_overlay: bool
    overlay_name: str | None

_MENU_MAN_FLAG_ACTIVITIES: tuple[tuple[int, str], ...] = (
    (MENU_MAN_LEVEL_UP_OFF, "Leveling Up with Plain Doll"),
    (MENU_MAN_UPGRADE_OFF, "Fortifying Weapons"),
    (MENU_MAN_REPAIR_OFF, "Repairing Gear"),
    (MENU_MAN_RUNES_OFF, "Memorizing Caryll Runes"),
    (MENU_MAN_STORAGE_OFF, "Organizing Storage Box"),
    (MENU_MAN_SHOP_OFF, "Shopping at Bath Messengers"),
)


def _valid_ptr(addr: int | None) -> bool:
    return addr is not None and addr >= 0x10000


def _read_packed_map(reader: ProcessMemoryReader, image_base: int) -> int | None:
    map_list = reader.read_u64(image_base + CURRENT_MAP_LIST_PTR_OFFSET)
    if map_list is None:
        reader.image_base = None
        return None
    if not _valid_ptr(map_list):
        return None

    index = reader.read_i32(map_list + 0x20)
    map_array = reader.read_u64(map_list + 0x10)
    if index is None or index < 0 or not _valid_ptr(map_array):
        return None

    count = reader.read_i32(map_array + 0x18)
    entries = reader.read_u64(map_array + 0x20)
    if count is None or index >= count or not _valid_ptr(entries):
        return None

    return reader.read_u32(entries + index * MAP_ENTRY_STRIDE + 8)


def _resolve_chr_by_handle(
    reader: ProcessMemoryReader, world_chr: int, handle: int
) -> int | None:
    """Resolve a WorldChrMan entity handle to its ChrIns pointer."""
    if not _valid_ptr(world_chr) or handle <= 0:
        return None
    block_idx = (handle >> 14) & 0x3F
    if block_idx >= WORLD_CHR_BLOCK_COUNT:
        return None
    block_ptr = reader.read_u64(world_chr + WORLD_CHR_BLOCK_BASE_OFF + block_idx * 8)
    if not _valid_ptr(block_ptr):
        return None
    hdr = reader.read_bytes(block_ptr + CHR_BLOCK_COUNT_OFF, 16)
    if hdr is None:
        return None
    count, _pad, arr_ptr = struct.unpack("<IIQ", hdr)
    entry_idx = handle & 0x3FFF
    if entry_idx >= count or not _valid_ptr(arr_ptr):
        return None
    chr_ptr = reader.read_u64(arr_ptr + entry_idx * CHR_BLOCK_ENTRY_STRIDE)
    return chr_ptr if _valid_ptr(chr_ptr) else None


def _read_chr_vitals(
    reader: ProcessMemoryReader, chr_ptr: int
) -> tuple[int | None, int | None, int | None, int | None]:
    """Read (hp, max_hp, stamina, max_stamina) from a ChrIns's ChrDataModule."""
    if not _valid_ptr(chr_ptr):
        return None, None, None, None
    modules = reader.read_u64(chr_ptr + CHR_MODULES_OFF)
    if not _valid_ptr(modules):
        return None, None, None, None
    hp_data = reader.read_u64(modules + CHR_HP_MODULE_OFF)
    if not _valid_ptr(hp_data):
        return None, None, None, None
    span = (CHR_MAX_STAMINA_OFF + 4) - CHR_HP_OFF
    raw = reader.read_bytes(hp_data + CHR_HP_OFF, span)
    if raw is None:
        return None, None, None, None
    hp, max_hp = struct.unpack_from("<ii", raw, 0)
    if max_hp <= 0 or max_hp > 10_000_000 or hp < 0 or hp > max_hp:
        hp_val, max_hp_val = None, None
    else:
        hp_val, max_hp_val = hp, max_hp
    stam, max_stam = struct.unpack_from("<ii", raw, CHR_STAMINA_OFF - CHR_HP_OFF)
    if max_stam <= 0 or max_stam > 10_000 or stam < 0 or stam > max_stam:
        stam_val, max_stam_val = None, None
    else:
        stam_val, max_stam_val = stam, max_stam
    return hp_val, max_hp_val, stam_val, max_stam_val


def _read_active_boss(
    reader: ProcessMemoryReader, image_base: int, world_chr: int | None
) -> tuple[str | None, int | None]:
    """Read active boss name and remaining HP percentage (0..100) from MenuMan."""
    gauge = reader.read_u64(image_base + BOSS_GAUGE_PTR_OFFSET)
    if not _valid_ptr(gauge):
        return None, None
    for slot in range(BOSS_SLOT_COUNT):
        at = slot * BOSS_SLOT_STRIDE
        handle = reader.read_i32(gauge + BOSS_HANDLE_OFF + at)
        if handle is not None and handle != -1:
            boss_id = reader.read_i32(gauge + BOSS_ID_OFF + at)
            name = format_boss_name(boss_id) if boss_id is not None else "Boss Battle"
            hp_pct: int | None = None
            if _valid_ptr(world_chr):
                boss_chr = _resolve_chr_by_handle(reader, world_chr, handle)
                if boss_chr is not None:
                    b_hp, b_max, _, _ = _read_chr_vitals(reader, boss_chr)
                    if b_hp is not None and b_max is not None and b_max > 0:
                        pct = (b_hp * 100 + b_max // 2) // b_max
                        hp_pct = 1 if b_hp > 0 and pct == 0 else max(0, min(100, pct))
            return name, hp_pct
    return None, None


def _read_player_position(
    reader: ProcessMemoryReader, player_ptr: int
) -> tuple[float, float, float] | None:
    """Read player world XYZ coordinates from physics transform."""
    if not _valid_ptr(player_ptr):
        return None
    proxy = reader.read_u64(player_ptr + CHR_PROXY_OFF)
    if not _valid_ptr(proxy):
        return None
    proxy_data = reader.read_u64(proxy + CHR_PROXY_DATA_OFF)
    if not _valid_ptr(proxy_data):
        return None
    modules = reader.read_u64(proxy_data + CHR_MODULES_OFF)
    if not _valid_ptr(modules):
        return None
    physics = reader.read_u64(modules + CHR_PHYSICS_MODULE_OFF)
    if not _valid_ptr(physics):
        return None
    raw = reader.read_bytes(physics + CHR_POS_VEC_OFF, 12)
    if raw is None:
        return None
    x, y, z = struct.unpack("<3f", raw)
    if not all(math.isfinite(v) and abs(v) < 100_000.0 for v in (x, y, z)):
        return None
    return (x, y, z)


def _read_utf16le_z(reader: ProcessMemoryReader, ptr: int, max_bytes: int = 96) -> str | None:
    """Read a short NUL-terminated UTF-16LE string from guest memory."""
    if not _valid_ptr(ptr):
        return None
    raw = reader.read_bytes(ptr, max_bytes)
    if raw is None:
        return None
    end = 0
    while end + 1 < len(raw):
        if raw[end] == 0 and raw[end + 1] == 0:
            break
        end += 2
    if end == 0:
        return None
    text = raw[:end].decode("utf-16le", errors="ignore")
    if not text or not all(0x20 <= ord(ch) < 0x7F for ch in text):
        return None
    return text


def _read_menu_scene_name(reader: ProcessMemoryReader, scene_ptr: int | None) -> str | None:
    if not _valid_ptr(scene_ptr):
        return None
    name_ptr = reader.read_u64(scene_ptr + MENU_SCENE_NAME_PTR_OFF)
    return _read_utf16le_z(reader, name_ptr)


def _read_menu_flow(reader: ProcessMemoryReader, image_base: int) -> _MenuFlowState:
    """Read title gate, top scene, and overlay scene from MenuFlow."""
    menu_flow = reader.read_u64(image_base + MENU_FLOW_PTR_OFFSET)
    if not _valid_ptr(menu_flow):
        return _MenuFlowState(False, None, None, False, None)
    past_title = reader.read_u8(menu_flow + MENU_FLOW_PAST_TITLE_OFF)
    on_title = (past_title == 0) if past_title is not None else None

    overlay_ptr = reader.read_u64(menu_flow + MENU_FLOW_OVERLAY_SCENE_OFF)
    has_overlay = _valid_ptr(overlay_ptr)
    overlay_name = _read_menu_scene_name(reader, overlay_ptr) if has_overlay else None

    container = reader.read_u64(menu_flow + MENU_FLOW_SCENE_CONTAINER_OFF)
    if not _valid_ptr(container):
        return _MenuFlowState(True, on_title, None, has_overlay, overlay_name)
    count = reader.read_u64(container + MENU_CONTAINER_COUNT_OFF)
    if count is None or count == 0 or count > MENU_CONTAINER_MAX_SCENES:
        return _MenuFlowState(True, on_title, None, has_overlay, overlay_name)

    raw_slots = reader.read_bytes(container + MENU_CONTAINER_SLOTS_OFF, count * 8)
    if raw_slots is None:
        return _MenuFlowState(True, on_title, None, has_overlay, overlay_name)

    scene_names: list[str] = []
    for i in range(count):
        scene_ptr = struct.unpack_from("<Q", raw_slots, i * 8)[0]
        name = _read_menu_scene_name(reader, scene_ptr)
        if name:
            scene_names.append(name)

    scene_name: str | None = None
    for name in reversed(scene_names):
        if name in MENU_SCENE_ACTIVITIES and name not in _GENERIC_SCENE_NAMES:
            scene_name = name
            break
    if scene_name is None:
        for name in reversed(scene_names):
            if name in MENU_SCENE_ACTIVITIES:
                scene_name = name
                break
    if scene_name is None and scene_names:
        scene_name = scene_names[-1]

    return _MenuFlowState(True, on_title, scene_name, has_overlay, overlay_name)


def _read_menu_man_state(
    reader: ProcessMemoryReader, image_base: int
) -> tuple[int | None, int | None, str | None]:
    """Read (load_state, loading_screen_id, menu_man_activity) from MenuMan."""
    menu_man = reader.read_u64(image_base + MENU_MAN_PTR_OFFSET)
    if not _valid_ptr(menu_man):
        return None, None, None

    loading_raw = reader.read_bytes(menu_man + MENU_MAN_LOADING_STATE_OFF, 8)
    load_state: int | None = None
    loading_screen_id: int | None = None
    if loading_raw is not None:
        load_state, loading_screen_id = struct.unpack("<ii", loading_raw)

    span = (MENU_MAN_SHOP_OFF + 4) - MENU_MAN_REPAIR_OFF
    flags_raw = reader.read_bytes(menu_man + MENU_MAN_REPAIR_OFF, span)
    man_activity: str | None = None
    if flags_raw is not None:
        for off, label in _MENU_MAN_FLAG_ACTIVITIES:
            val = struct.unpack_from("<i", flags_raw, off - MENU_MAN_REPAIR_OFF)[0]
            if val != 0:
                man_activity = label
                break
    return load_state, loading_screen_id, man_activity


def _resolve_loading_state(flow: _MenuFlowState, man_load_state: int | None) -> bool:
    """Return True only when an actual loading overlay scene is up."""
    if flow.has_flow:
        if not flow.has_overlay:
            return False
        if flow.overlay_name is not None:
            return flow.overlay_name in _LOADING_SCENE_NAMES
        return man_load_state in (2, 3)
    return man_load_state in (2, 3)


def _read_talk_state(
    reader: ProcessMemoryReader, image_base: int
) -> tuple[int | None, bool, bool]:
    """Read (talking_id, player_damaged, resting_at_lamp) from WorldTalkMan + using_lamp."""
    using_lamp = reader.read_i32(image_base + USING_LAMP_OFFSET)
    lamp_active = using_lamp is not None and using_lamp != -1

    talk_man = reader.read_u64(image_base + WORLD_TALK_MAN_PTR_OFFSET)
    if not _valid_ptr(talk_man):
        return None, False, lamp_active

    span = (TALK_IS_BONFIRE_BEGIN_OFF + 1) - TALK_NOW_ID_OFF
    raw = reader.read_bytes(talk_man + TALK_NOW_ID_OFF, span)
    if raw is None:
        return None, False, lamp_active

    now_talking_id = struct.unpack_from("<i", raw, 0)[0]
    damaged = raw[TALK_PLAYER_DAMAGED_OFF - TALK_NOW_ID_OFF] != 0
    bonfire_begin = raw[TALK_IS_BONFIRE_BEGIN_OFF - TALK_NOW_ID_OFF] != 0

    # +0x3FFC stays set throughout an active NPC conversation and resets to -1 on exit
    # (+0x400C is only a 1s post-dialogue cooldown set when ending a conversation).
    active_talk = now_talking_id if now_talking_id > 0 else None
    return active_talk, damaged, (lamp_active or bonfire_begin)


def _read_cutscene_state(reader: ProcessMemoryReader, image_base: int) -> bool:
    """Return True if SprjRemoMan is currently playing an in-engine cutscene."""
    owner = reader.read_u64(image_base + REMO_MAN_OWNER_PTR_OFFSET)
    if not _valid_ptr(owner):
        return False
    remo_man = reader.read_u64(owner + REMO_OWNER_MAN_OFF)
    if not _valid_ptr(remo_man):
        return False
    flags = reader.read_u8(remo_man + REMO_MAN_FLAGS_OFF)
    return flags is not None and (flags & REMO_FLAG_PLAYING) != 0


def _read_player_slot_info(
    reader: ProcessMemoryReader, image_base: int
) -> tuple[BuildStats | None, int | None, int | None, int | None]:
    slots = reader.read_u64(image_base + PLAYER_SLOT_MANAGER_PTR_OFFSET)
    if not _valid_ptr(slots):
        return None, None, None, None
    local = reader.read_u64(slots + SLOT_LOCAL_DATA_OFF)
    if not _valid_ptr(local):
        return None, None, None, None

    span = (SLOT_ECHOES_OFF + 4) - SLOT_VITALITY_OFF
    raw = reader.read_bytes(local + SLOT_VITALITY_OFF, span)
    if raw is None:
        return None, None, None, None

    def _s32(abs_off: int) -> int:
        return struct.unpack_from("<i", raw, abs_off - SLOT_VITALITY_OFF)[0]

    candidate_stats = BuildStats(
        vitality=_s32(SLOT_VITALITY_OFF),
        endurance=_s32(SLOT_ENDURANCE_OFF),
        strength=_s32(SLOT_STRENGTH_OFF),
        skill=_s32(SLOT_SKILL_OFF),
        bloodtinge=_s32(SLOT_BLOODTINGE_OFF),
        arcane=_s32(SLOT_ARCANE_OFF),
    )
    stats = (
        candidate_stats
        if all(
            1 <= v <= 99
            for v in (
                candidate_stats.vitality,
                candidate_stats.endurance,
                candidate_stats.strength,
                candidate_stats.skill,
                candidate_stats.bloodtinge,
                candidate_stats.arcane,
            )
        )
        else None
    )
    raw_insight = _s32(SLOT_INSIGHT_OFF)
    insight = raw_insight if 0 <= raw_insight < 1000 else None
    raw_level = _s32(SLOT_LEVEL_OFF)
    level = raw_level if 1 <= raw_level <= 544 else None
    raw_echoes = _s32(SLOT_ECHOES_OFF)
    echoes = raw_echoes if 0 <= raw_echoes <= 999_999_999 else None
    return stats, level, insight, echoes


def _read_session_info(reader: ProcessMemoryReader, image_base: int) -> tuple[int | None, int, int, int]:
    multi_play = reader.read_u64(image_base + MATCHING_STATE_PTR_OFFSET)
    session_state = (
        reader.read_i32(multi_play + MATCHING_SESSION_STATE_OFF)
        if _valid_ptr(multi_play)
        else None
    )

    global_state = reader.read_u64(image_base + GLOBAL_STATE_PTR_OFFSET)
    if not _valid_ptr(global_state):
        return session_state, 0, 0, 0
    pop = reader.read_u64(global_state + GLOBAL_POPULATION_PTR_OFF)
    if not _valid_ptr(pop):
        return session_state, 0, 0, 0

    raw = reader.read_bytes(pop + POP_COOP_OFF, 16)
    if raw is None:
        return session_state, 0, 0, 0
    coop, inv, _others, total = struct.unpack("<4i", raw)
    if not (0 <= coop <= 8 and 0 <= inv <= 8 and 0 <= total <= 8):
        return session_state, 0, 0, 0
    return session_state, total, coop, inv


def _resolve_menu_activity(scene_name: str | None, man_activity: str | None) -> str | None:
    """Combine Scaleform scene name and MenuMan direct flags into one menu activity."""
    if scene_name in MENU_SCENE_ACTIVITIES and scene_name not in _GENERIC_SCENE_NAMES:
        return MENU_SCENE_ACTIVITIES[scene_name]
    if man_activity is not None:
        return man_activity
    if scene_name is not None:
        return MENU_SCENE_ACTIVITIES.get(scene_name)
    return None


class GameStateReader:
    """Reads structured Bloodborne gameplay state from an attached ProcessMemoryReader."""

    def read(self, reader: ProcessMemoryReader | None) -> GameSnapshot:
        if reader is None or reader.perm_denied:
            return GameSnapshot(memory_accessible=False, in_world=False)

        image_base = reader.ensure_image_base()
        if image_base is None or reader.perm_denied:
            return GameSnapshot(memory_accessible=False, in_world=False)

        packed_map = _read_packed_map(reader, image_base)
        if reader.perm_denied:
            return GameSnapshot(memory_accessible=False, in_world=False)

        flow = _read_menu_flow(reader, image_base)
        load_state, loading_screen_id, man_activity = _read_menu_man_state(reader, image_base)
        is_loading = _resolve_loading_state(flow, load_state)
        in_cutscene = _read_cutscene_state(reader, image_base)
        menu_activity = _resolve_menu_activity(flow.scene_name, man_activity)

        if packed_map is None or packed_map == 0 or packed_map == 0xFFFFFFFF:
            return GameSnapshot(
                memory_accessible=True,
                in_world=False,
                is_loading=is_loading,
                loading_screen_id=loading_screen_id,
                on_title=flow.on_title,
                in_cutscene=in_cutscene,
                menu_name=flow.scene_name,
                menu_activity=menu_activity,
            )

        area_name = format_area_name(packed_map)
        world_chr = reader.read_u64(image_base + WORLD_CHR_MAN_PTR_OFFSET)
        player_ptr = (
            reader.read_u64(world_chr + CHR_LOCAL_PLAYER_OFF)
            if _valid_ptr(world_chr)
            else None
        )
        hp, max_hp, stamina, max_stamina = (
            _read_chr_vitals(reader, player_ptr)
            if _valid_ptr(player_ptr)
            else (None, None, None, None)
        )
        position = _read_player_position(reader, player_ptr) if _valid_ptr(player_ptr) else None
        boss_name, boss_hp_pct = _read_active_boss(reader, image_base, world_chr)
        stats, level, insight, echoes = _read_player_slot_info(reader, image_base)
        session_state, total, coop, inv = _read_session_info(reader, image_base)
        talking_id, player_damaged, resting_at_lamp = _read_talk_state(reader, image_base)

        return GameSnapshot(
            memory_accessible=True,
            in_world=True,
            area_name=area_name,
            boss_name=boss_name,
            boss_hp_pct=boss_hp_pct,
            hp=hp,
            max_hp=max_hp,
            stamina=stamina,
            max_stamina=max_stamina,
            position=position,
            level=level,
            echoes=echoes,
            insight=insight,
            stats=stats,
            build_name=classify_build(stats),
            session_state=session_state,
            party_members=total,
            cooperators=coop,
            invaders=inv,
            is_loading=is_loading,
            loading_screen_id=loading_screen_id,
            on_title=flow.on_title,
            in_cutscene=in_cutscene,
            menu_name=flow.scene_name,
            menu_activity=menu_activity,
            talking_id=talking_id,
            player_damaged=player_damaged,
            resting_at_lamp=resting_at_lamp,
        )
