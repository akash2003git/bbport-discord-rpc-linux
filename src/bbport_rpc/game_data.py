# SPDX-License-Identifier: GPL-2.0-or-later
"""Bloodborne 1.09 static offsets, lookup tables, and immutable state models."""

from __future__ import annotations

from dataclasses import dataclass
import re

# Guest low-memory arena bounds (src/runtime_memory/low.c & src/runtime_memory.c).
LOW_MIN = 0x0800000000
USER_MIN = 0x1000000000
MIN_IMAGE_BYTES = 0x4000000

# Bloodborne 1.09 guest-image-relative singleton offsets (from bloodborne_re.cpp / thd_session.cpp / boot-linked.bin).
GLOBAL_STATE_PTR_OFFSET = 0x05556678
WORLD_CHR_MAN_PTR_OFFSET = 0x0553E878
PLAYER_SLOT_MANAGER_PTR_OFFSET = 0x0553B130
CURRENT_MAP_LIST_PTR_OFFSET = 0x0553B148
MATCHING_STATE_PTR_OFFSET = 0x05540290
BOSS_GAUGE_PTR_OFFSET = 0x05562878
MENU_MAN_PTR_OFFSET = BOSS_GAUGE_PTR_OFFSET
MENU_FLOW_PTR_OFFSET = 0x05580E38
WORLD_TALK_MAN_PTR_OFFSET = 0x05540508
REMO_MAN_OWNER_PTR_OFFSET = 0x05540058
USING_LAMP_OFFSET = 0x05127ACC

MAP_ENTRY_STRIDE = 0xA0

# Struct member offsets verified in bloodborne_re.cpp and boot-linked.bin (1.09).
# Note: +0x50 is an unused CharaInitParam slot (always 0 in Bloodborne).
SLOT_LOCAL_DATA_OFF = 0x08
SLOT_VITALITY_OFF = 0x40
SLOT_ENDURANCE_OFF = 0x48
SLOT_STRENGTH_OFF = 0x58
SLOT_SKILL_OFF = 0x60
SLOT_BLOODTINGE_OFF = 0x68
SLOT_ARCANE_OFF = 0x70
SLOT_INSIGHT_OFF = 0x84
SLOT_LEVEL_OFF = 0x90
SLOT_ECHOES_OFF = 0x94

CHR_LOCAL_PLAYER_OFF = 0x60
CHR_PROXY_OFF = 0x58
CHR_PROXY_DATA_OFF = 0x08
CHR_MODULES_OFF = 0x3B0
CHR_HP_MODULE_OFF = 0x20
CHR_PHYSICS_MODULE_OFF = 0x68
CHR_HP_OFF = 0xF8
CHR_MAX_HP_OFF = 0xFC
CHR_STAMINA_OFF = 0x134
CHR_MAX_STAMINA_OFF = 0x138
CHR_POS_VEC_OFF = 0x1E0

WORLD_CHR_BLOCK_BASE_OFF = 0x850
WORLD_CHR_BLOCK_COUNT = 64
CHR_BLOCK_COUNT_OFF = 0x00
CHR_BLOCK_ARRAY_OFF = 0x08
CHR_BLOCK_ENTRY_STRIDE = 0x38

BOSS_SLOT_COUNT = 3
BOSS_SLOT_STRIDE = 0x14
BOSS_ID_OFF = 0x1658
BOSS_HANDLE_OFF = 0x165C

# MenuFlow (0x05580E38) and Scaleform MenuContainer/MenuScene offsets.
MENU_FLOW_OVERLAY_SCENE_OFF = 0xA78
MENU_FLOW_SCENE_CONTAINER_OFF = 0xA88
MENU_FLOW_PAST_TITLE_OFF = 0xB11
MENU_CONTAINER_SLOTS_OFF = 0x10
MENU_CONTAINER_COUNT_OFF = 0x58
MENU_CONTAINER_MAX_SCENES = 8
MENU_SCENE_NAME_PTR_OFF = 0x30

# MenuMan (0x05562878) direct submenu & loading flags (verified in 0x176b7e0 / 0x17703ab / 0x1c4b240).
MENU_MAN_REPAIR_OFF = 0x64
MENU_MAN_UPGRADE_OFF = 0x68
MENU_MAN_LEVEL_UP_OFF = 0x90
MENU_MAN_RUNES_OFF = 0x98
MENU_MAN_STORAGE_OFF = 0x9C
MENU_MAN_SHOP_OFF = 0xA0
MENU_MAN_LOADING_STATE_OFF = 0x804
MENU_MAN_LOADING_SCREEN_ID_OFF = 0x808
LOADING_SCREEN_DEATH = 2

# WorldTalkMan (0x05540508) offsets (verified in 0x204d54e / 0x2040dc9).
TALK_NOW_ID_OFF = 0x3FFC
TALK_TIME_OFF = 0x400C
TALK_PLAYER_DAMAGED_OFF = 0x4040
TALK_IS_BONFIRE_BEGIN_OFF = 0x4048

# SprjRemoMan ([[0x05540058] + 0x08]) cutscene flag (verified in 0x176945e / 0x1cfa519 / 0x1cfb63f).
REMO_OWNER_MAN_OFF = 0x08
REMO_MAN_FLAGS_OFF = 0x168
REMO_FLAG_PLAYING = 0x01

MATCHING_SESSION_STATE_OFF = 0x124
GLOBAL_POPULATION_PTR_OFF = 0x16F8
POP_COOP_OFF = 0x08
POP_INVADER_OFF = 0x0C
POP_ALL_OFF = 0x14

SESSION_STATE_HOST = 3
SESSION_STATE_GUEST = 6

PLACE_NAMES: dict[int, str] = {
    2100: "Hunter's Dream",
    2110: "Abandoned Old Workshop",
    2200: "Hemwick Charnel Lane",
    2300: "Old Yharnam",
    2400: "Cathedral Ward",
    2410: "Central Yharnam",
    2411: "Iosefka's Clinic",
    2420: "Upper Cathedral Ward",
    2421: "Healing Church Workshop",
    2422: "Altar of Despair",
    2500: "Forsaken Cainhurst Castle",
    2600: "Nightmare of Mensis",
    2700: "Forbidden Woods",
    2800: "Yahar'gul, Unseen Village",
    3200: "Byrgenwerth",
    3201: "Lecture Building",
    3202: "Moonside Lake",
    3300: "Nightmare Frontier",
    3400: "Hunter's Nightmare",
    3500: "Research Hall",
    3600: "Fishing Hamlet",
}

BOSS_NAMES: dict[int, str] = {
    1000: "Madman's Escort",
    1010: "Forgotten Madman",
    6400: "Old Hunter Henryk",
    6500: "Valtr, Master of the League",
    6505: "Valtr, Beast Eater",
    6530: "Yamamura the Wanderer",
    6540: "Younger Madaras Twin",
    6550: "Mensis Scholar Damian",
    6600: "Henriett",
    6640: "Defector Antal",
    7040: "Tomb Prospector Olek",
    7045: "Tomb Prospector Gremia",
    7060: "Beastclaw Jozef",
    7160: "Queen Killer",
    7300: "Vitus",
    7310: "Madman Wallar",
    101000: "Degenerate Beast",
    106000: "Brainsucker",
    127000: "Maneater Boar",
    209000: "Blood-starved Beast",
    209010: "Blood-starved Beast",
    210000: "The Witch of Hemwick",
    212010: "Shadow of Yharnam",
    212020: "Shadow of Yharnam",
    212030: "Shadow of Yharnam",
    216000: "Keeper of the Old Lords",
    218000: "Loran Silverbeast",
    232000: "Martyr Logarius",
    251000: "Ebrietas, Daughter of the Cosmos",
    251010: "Ebrietas, Daughter of the Cosmos",
    257000: "Celestial Emissary",
    257010: "Celestial Emissary",
    271000: "Father Gascoigne",
    272000: "Father Gascoigne",
    304000: "Merciless Watcher",
    304001: "Watcher Chieftain",
    304002: "Merciless Watcher",
    304003: "Merciless Watcher",
    305000: "Pthumerian Descendant",
    305001: "Pthumerian Descendant",
    305002: "Pthumerian Elder",
    306000: "Pthumerian Bride",
    306001: "Yharnam, Pthumerian Queen",
    313000: "Undead Giant",
    403000: "Living Failures",
    450000: "Laurence, the First Vicar",
    451000: "Ludwig the Accursed",
    451005: "Ludwig, the Holy Blade",
    452000: "Lady Maria of the Astral Clocktower",
    453000: "Orphan of Kos",
    454000: "Orphan of Kos",
    500000: "Cleric Beast",
    501000: "Watchdog of the Old Lords",
    502000: "Vicar Amelia",
    504000: "Loran Darkbeast",
    504010: "Abhorrent Beast",
    507000: "The One Reborn",
    508000: "Darkbeast Paarl",
    508010: "Loran Darkbeast",
    509000: "Bloodletting Beast",
    509010: "Bloodletting Beast",
    510000: "Rom, the Vacuous Spider",
    510010: "Rom, the Vacuous Spider",
    511000: "Great One Beast",
    512000: "Amygdala",
    512010: "Amygdala",
    540000: "Moon Presence",
    551000: "Mergo's Wet Nurse",
    551010: "Mergo's Wet Nurse",
    750000: "Beast-possessed Soul",
    802000: "Slug Princess",
    803000: "Heroine Doll",
    804000: "Gehrman, the First Hunter",
    805000: "Gehrman, the First Hunter",
    899000: "Micolash, Host of the Nightmare",
    899010: "Vileblood Hunter Alfred",
    900020: "The Vileblood",
    900030: "The Executioners",
    900040: "Hunter of Hunters",
    901040: "Nameless Tomb Prospector",
    901060: "Izzy's Admirer",
    901070: "Nameless Madman",
    901110: "Bone Ash Hunter Carla",
    901150: "Drifting Vileblood Leo",
    901160: "Ardeo Man",
    901170: "Defeated Hunter",
    901180: "Choir Intelligencer Edgar",
}


@dataclass(frozen=True)
class BuildStats:
    """Character attributes read from PlayerGameData."""

    strength: int
    skill: int
    bloodtinge: int
    arcane: int
    vitality: int = 0
    endurance: int = 0


# Scaleform scene names registered in boot-linked.bin (0x1f5d1e0 / 0x1c1cce0) mapped to user-facing activities.
MENU_SCENE_ACTIVITIES: dict[str, str] = {
    "Title": "Title Screen",
    "Title_DLC": "Title Screen",
    "Title_DLC_EU": "Title Screen",
    "TitleInformation": "Title Screen",
    "Trial_Title": "Title Screen",
    "Tos": "Title Screen",
    "Logo": "Title Screen",
    "Fe": "Main Menu",
    "ProfileSelect": "Selecting Hunter",
    "Trial_CharacterSelect": "Selecting Hunter",
    "ChrMake": "Creating a Hunter",
    "ChrMakeTop": "Creating a Hunter",
    "ChrMakeCommandList": "Creating a Hunter",
    "ChrMake_OriginSelect": "Creating a Hunter",
    "ChrMake_BasicParamSelect": "Creating a Hunter",
    "ChrMake_BodyIconGrid": "Creating a Hunter",
    "ChrMake_ChildCommandList": "Creating a Hunter",
    "ChrMake_IconGrid": "Creating a Hunter",
    "ChrMake_MultiSlider": "Creating a Hunter",
    "ChrMake_SkinColorSelect": "Creating a Hunter",
    "LevelUp": "Leveling Up with Plain Doll",
    "MessengerTop": "Shopping at Bath Messengers",
    "WeaponUpgrade": "Fortifying Weapons",
    "GemEquip": "Fortifying Blood Gems",
    "ItemStatus_WeaponDetail_GemEquip": "Fortifying Blood Gems",
    "depository": "Organizing Storage Box",
    "WarpMenu": "At Awakening Headstone",
    "ChannelGenerate": "At Chalice Ritual Altar",
    "ChannelInvest": "Searching Chalice Dungeons",
    "ChannelSearchCondition": "Searching Chalice Dungeons",
    "ChannelSearchResult": "Searching Chalice Dungeons",
    "ChannelTop": "At Chalice Ritual Altar",
    "ChannelWarp": "Awakening at Chalice Altar",
    "AutoGenAlter": "At Chalice Ritual Altar",
    "QuickMatchAlter": "Searching Short Ritual Chalice",
    "BloodMessage": "Notebook & Notes",
    "BloodMessageEdit": "Writing a Note",
    "BloodMessageList": "Reading Notes",
    "TombMessage": "Viewing Hunter Roster",
    "TombMessageList": "Viewing Hunter Roster",
    "OptionSetting": "In System Settings",
    "Tgs_OptionSetting": "In System Settings",
    "Trial_OptionSetting": "In System Settings",
    "PlayerStatus": "Inspecting Hunter Status",
    "PlayerStatus_Equipment": "Inspecting Hunter Status",
    "Equipment": "Managing Equipment",
    "ItemStatus_WeaponDetail_Equip": "Managing Equipment",
    "inventory": "Browsing Inventory",
    "GestureTop": "Selecting Gestures",
    "GestureRepository": "Selecting Gestures",
    "LeagueRanking": "Viewing The League Register",
    "Ranking": "Viewing Vileblood Register",
    "RankingPlayerStatus": "Viewing Vileblood Register",
    "RankingPlayerStatus_Equipment": "Viewing Vileblood Register",
    "NowLoading": "Loading...",
    "Trial_NowLoading": "Loading...",
}

# Verified Hunter's Dream object/altar/messenger talk IDs (script/talk/m21_00_00_00.talkesdbnd.dcx).
DREAM_TALK_ACTIVITIES: dict[int, tuple[str, str]] = {
    210000: ("lamp", "At Awakening Headstone"),
    210001: ("lamp", "At Awakening Headstone"),
    210002: ("lamp", "At Awakening Headstone"),
    210003: ("lamp", "At Awakening Headstone"),
    210010: ("lamp", "At Awakening Headstone"),
    210020: ("lamp", "At Awakening Headstone"),
    210030: ("lamp", "At Awakening Headstone"),
    210040: ("lamp", "At Awakening Headstone"),
    210050: ("altar", "At Makeshift Altar"),
    210060: ("altar", "At Chalice Ritual Altar"),
    210070: ("altar", "At Chalice Ritual Altar"),
    210080: ("altar", "At Chalice Ritual Altar"),
    210090: ("altar", "At Chalice Ritual Altar"),
    210100: ("altar", "At Chalice Ritual Altar"),
    210110: ("altar", "At Chalice Ritual Altar"),
    210610: ("shop", "Shopping at Bath Messengers"),
    210611: ("shop", "Shopping at Bath Messengers"),
    210612: ("shop", "Shopping at Bath Messengers"),
    210613: ("shop", "Shopping at Bath Messengers"),
    210614: ("shop", "Shopping at Bath Messengers"),
    210615: ("shop", "Shopping at Bath Messengers"),
    210616: ("shop", "Shopping at Bath Messengers"),
    210617: ("shop", "Shopping at Bath Messengers"),
    210618: ("shop", "Shopping at Bath Messengers"),
    210619: ("shop", "Shopping at Bath Messengers"),
    210630: ("shop", "Shopping with Insight"),
    210631: ("shop", "Shopping with Insight"),
    210632: ("shop", "Shopping with Insight"),
    210633: ("shop", "Shopping with Insight"),
    210634: ("shop", "Shopping with Insight"),
    210635: ("shop", "Shopping with Insight"),
    210691: ("shop", "Shopping at Bath Messengers"),
    210692: ("workshop", "At Workshop Workbench"),
    210693: ("workshop", "Organizing Storage Box"),
    210694: ("talk", "Choosing Starting Weapon"),
    210695: ("talk", "Choosing Starting Firearm"),
    210696: ("workshop", "Adorning Messengers"),
    210697: ("workshop", "Adorning Messengers"),
    210698: ("shop", "Shopping with Insight"),
    210699: ("workshop", "At the Memory Altar"),
    210720: ("talk", "With Dream Messengers"),
    210721: ("talk", "With Dream Messengers"),
}

# Verified non-lamp NPC Talk ESD IDs mapped from talkesdbnd + menu.msgbnd dialogue/choices.
NPC_TALK_NAMES: dict[int, str] = {
    210304: "Plain Doll",
    210600: "Plain Doll",
    210305: "Gehrman",
    240118: "Arianna",
    240215: "Eileen the Crow",
    240315: "Eileen the Crow",
    240318: "Arianna",
    240343: "Alfred",
    241190: "Chapel Dweller",
    241313: "Djura",
    241314: "Alfred",
    241315: "Eileen the Crow",
    241318: "Arianna",
    241319: "Chapel Dweller",
    241320: "Young Girl",
    241332: "Young Girl",
    241334: "Alfred",
    242307: "Altar of Despair",
    250307: "Queen Annalise",
    270503: "Valtr",
    350506: "Saint Adeline",
    350512: "Saint Adeline",
}


@dataclass(frozen=True)
class GameSnapshot:
    """Single point-in-time read of live Bloodborne state (None fields mean unavailable)."""

    memory_accessible: bool
    in_world: bool
    area_name: str | None = None
    boss_name: str | None = None
    boss_hp_pct: int | None = None
    hp: int | None = None
    max_hp: int | None = None
    stamina: int | None = None
    max_stamina: int | None = None
    position: tuple[float, float, float] | None = None
    level: int | None = None
    echoes: int | None = None
    insight: int | None = None
    stats: BuildStats | None = None
    build_name: str | None = None
    session_state: int | None = None
    party_members: int = 0
    cooperators: int = 0
    invaders: int = 0
    is_loading: bool = False
    loading_screen_id: int | None = None
    on_title: bool | None = None
    in_cutscene: bool = False
    menu_name: str | None = None
    menu_activity: str | None = None
    talking_id: int | None = None
    player_damaged: bool = False
    resting_at_lamp: bool = False


def classify_talk_id(talk_id: int) -> tuple[str, str]:
    """Classify a WorldTalkMan NowTalkingId into (kind, activity_label)."""
    if talk_id in DREAM_TALK_ACTIVITIES:
        return DREAM_TALK_ACTIVITIES[talk_id]
    if talk_id in NPC_TALK_NAMES:
        name = NPC_TALK_NAMES[talk_id]
        if name == "Altar of Despair":
            return "altar", "At Altar of Despair"
        return "talk", f"Talking to {name}"
    if talk_id in (100000, 211000) or (290110 <= talk_id <= 290119) or (
        talk_id >= 220000 and (talk_id % 1000) < 10
    ):
        return "lamp", "Resting at Lamp"
    return "talk", "Talking to an NPC"


def format_area_name(packed_map: int) -> str:
    """Convert a packed mXX_YY_ZZ_WW map id into its area display name."""
    area = (packed_map >> 24) & 0xFF
    block = (packed_map >> 16) & 0xFF
    if area == 29:
        return "Chalice Dungeon"
    if area * 100 + block * 10 in PLACE_NAMES:
        return PLACE_NAMES[area * 100 + block * 10]
    if area * 100 in PLACE_NAMES:
        return PLACE_NAMES[area * 100]
    return f"m{area:02d}_{block:02d}"


def format_boss_name(boss_id: int) -> str:
    """Resolve an NpcName boss id into a readable boss name."""
    return BOSS_NAMES.get(boss_id, "Boss Battle")


def area_image_key(area_name: str) -> str:
    """Normalize an area display name into a Discord art asset key slug."""
    slug = re.sub(r"[^a-z0-9]+", "_", area_name.lower()).strip("_")
    return f"area_{slug}" if slug else "bloodborne"


def classify_build(stats: BuildStats | None) -> str | None:
    """Derive archetype label matching BBSC's BbscBuildName logic."""
    if stats is None:
        return None
    entries = [
        (stats.strength, "Strength"),
        (stats.skill, "Skill"),
        (stats.bloodtinge, "Bloodtinge"),
        (stats.arcane, "Arcane"),
    ]
    if any(not (1 <= value <= 99) for value, _ in entries):
        return None

    ranked = sorted(entries, key=lambda pair: pair[0], reverse=True)
    top = ranked[0][0]
    if top < 15:
        return None

    def near_top(value: int) -> bool:
        return value >= 15 and value >= top - 3

    if near_top(stats.strength) and near_top(stats.skill):
        return "Quality Build"
    if near_top(ranked[1][0]):
        return f"{ranked[0][1]}/{ranked[1][1]} Build"
    return f"{ranked[0][1]} Build"
