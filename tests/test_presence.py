import unittest

from bbport_rpc.config import PresenceConfig
from bbport_rpc.game_data import (
    SESSION_STATE_GUEST,
    SESSION_STATE_HOST,
    BuildStats,
    GameSnapshot,
)
from bbport_rpc.presence import PresenceTracker


class TestPresenceLogic(unittest.TestCase):
    def setUp(self) -> None:
        self.config = PresenceConfig(
            port_version="0.7",
            small_images={"boss": "boss_badge", "death": "skull_badge", "coop": "bell_badge"},
        )
        self.tracker = PresenceTracker()

    def test_fallback_when_memory_unavailable(self) -> None:
        snap = GameSnapshot(memory_accessible=False, in_world=False)
        payload = self.tracker.build_payload(snap, self.config)
        self.assertEqual(payload.details, "Hunting in Yharnam")
        self.assertEqual(payload.state, "Native PC • bbport v0.7")

    def test_main_menu_title_character_creator_and_loading(self) -> None:
        snap_title = GameSnapshot(memory_accessible=True, in_world=False, on_title=True)
        self.assertEqual(self.tracker.build_payload(snap_title, self.config).details, "Title Screen")

        snap_create = GameSnapshot(
            memory_accessible=True,
            in_world=False,
            on_title=False,
            menu_activity="Creating a Hunter",
        )
        self.assertEqual(
            self.tracker.build_payload(snap_create, self.config).details,
            "Creating a Hunter",
        )

        snap_plain = GameSnapshot(memory_accessible=True, in_world=False)
        payload = self.tracker.build_payload(snap_plain, self.config)
        self.assertEqual(payload.details, "Main Menu")
        self.assertEqual(payload.state, "Native PC • bbport v0.7")

    def test_exploring_dream_and_hover_tooltip(self) -> None:
        dream = GameSnapshot(
            memory_accessible=True,
            in_world=True,
            area_name="Hunter's Dream",
            hp=650,
            max_hp=650,
            level=32,
            echoes=14500,
            insight=11,
            stats=BuildStats(
                strength=25, skill=24, bloodtinge=7, arcane=8, vitality=16, endurance=12
            ),
            build_name="Quality Build",
        )
        payload = self.tracker.build_payload(dream, self.config, now_mono=10.0)
        self.assertEqual(payload.details, "Hunter's Dream")
        self.assertEqual(payload.state, "Preparing for the Hunt")
        self.assertEqual(payload.large_text, "HP 650/650 • 0 Deaths")

        yharnam = GameSnapshot(
            memory_accessible=True,
            in_world=True,
            area_name="Central Yharnam",
            hp=650,
            max_hp=650,
            position=(10.0, 0.0, 20.0),
            level=32,
        )
        p_yhar = self.tracker.build_payload(yharnam, self.config, now_mono=12.0)
        self.assertEqual(p_yhar.details, "Central Yharnam")
        self.assertEqual(p_yhar.state, "Exploring")

        p_idle = self.tracker.build_payload(yharnam, self.config, now_mono=60.0)
        self.assertEqual(p_idle.state, "Resting")

    def test_workshop_npc_lamp_cutscene_and_loading_activities(self) -> None:
        cases = [
            (
                GameSnapshot(
                    memory_accessible=True,
                    in_world=True,
                    area_name="Hunter's Dream",
                    hp=500,
                    max_hp=500,
                    level=20,
                    menu_activity="Leveling Up with Plain Doll",
                ),
                "Leveling Up with Plain Doll",
            ),
            (
                GameSnapshot(
                    memory_accessible=True,
                    in_world=True,
                    area_name="Hunter's Dream",
                    hp=500,
                    max_hp=500,
                    level=20,
                    menu_activity="Shopping at Bath Messengers",
                ),
                "Shopping at Bath Messengers",
            ),
            (
                GameSnapshot(
                    memory_accessible=True,
                    in_world=True,
                    area_name="Hunter's Dream",
                    hp=500,
                    max_hp=500,
                    level=20,
                    menu_activity="Fortifying Blood Gems",
                ),
                "Fortifying Blood Gems",
            ),
            (
                GameSnapshot(
                    memory_accessible=True,
                    in_world=True,
                    area_name="Hunter's Dream",
                    hp=500,
                    max_hp=500,
                    level=20,
                    talking_id=210304,
                ),
                "Talking to Plain Doll",
            ),
            (
                GameSnapshot(
                    memory_accessible=True,
                    in_world=True,
                    area_name="Cathedral Ward",
                    hp=500,
                    max_hp=500,
                    level=20,
                    talking_id=240315,
                ),
                "Talking to Eileen the Crow",
            ),
            (
                GameSnapshot(
                    memory_accessible=True,
                    in_world=True,
                    area_name="Old Yharnam",
                    hp=500,
                    max_hp=500,
                    level=20,
                    talking_id=230001,
                ),
                "Resting at Lamp",
            ),
            (
                GameSnapshot(
                    memory_accessible=True,
                    in_world=True,
                    area_name="Byrgenwerth",
                    hp=500,
                    max_hp=500,
                    level=20,
                    in_cutscene=True,
                    menu_activity="Browsing Inventory",
                ),
                "Watching a Cutscene",
            ),
            (
                GameSnapshot(
                    memory_accessible=True,
                    in_world=True,
                    area_name="Central Yharnam",
                    hp=500,
                    max_hp=500,
                    level=20,
                    is_loading=True,
                    loading_screen_id=2,
                ),
                "Respawning...",
            ),
        ]
        for idx, (snap, expected_state) in enumerate(cases):
            with self.subTest(expected=expected_state):
                payload = self.tracker.build_payload(snap, self.config, now_mono=float(idx))
                self.assertEqual(payload.state, expected_state)

    def test_combat_hold_on_damage_or_stamina_spend(self) -> None:
        swinging = GameSnapshot(
            memory_accessible=True,
            in_world=True,
            area_name="Central Yharnam",
            hp=400,
            max_hp=500,
            stamina=40,
            max_stamina=100,
            level=18,
        )
        recovered = GameSnapshot(
            memory_accessible=True,
            in_world=True,
            area_name="Central Yharnam",
            hp=400,
            max_hp=500,
            stamina=100,
            max_stamina=100,
            level=18,
        )
        p1 = self.tracker.build_payload(swinging, self.config, now_mono=10.0)
        p2 = self.tracker.build_payload(recovered, self.config, now_mono=14.0)
        p3 = self.tracker.build_payload(recovered, self.config, now_mono=17.0)
        self.assertEqual(p1.state, "In Combat")
        self.assertEqual(p2.state, "In Combat")
        self.assertEqual(p3.state, "Exploring")

        dream_swing = GameSnapshot(
            memory_accessible=True,
            in_world=True,
            area_name="Hunter's Dream",
            hp=500,
            max_hp=500,
            stamina=10,
            max_stamina=100,
            level=18,
        )
        self.assertEqual(
            self.tracker.build_payload(dream_swing, self.config, now_mono=20.0).state,
            "Preparing for the Hunt",
        )

    def test_boss_battle_hp_pct_and_small_badge(self) -> None:
        snap = GameSnapshot(
            memory_accessible=True,
            in_world=True,
            area_name="Central Yharnam",
            boss_name="Cleric Beast",
            boss_hp_pct=64,
            hp=420,
            max_hp=500,
            level=18,
            echoes=3200,
            insight=4,
            build_name="Skill Build",
        )
        payload = self.tracker.build_payload(snap, self.config, now_mono=20.0)
        self.assertEqual(payload.details, "Central Yharnam")
        self.assertEqual(payload.state, "Fighting Cleric Beast (64%)")
        self.assertEqual(payload.large_text, "HP 420/500 • 0 Deaths")
        self.assertEqual(payload.small_image, "boss_badge")
        self.assertEqual(payload.small_text, "Boss: Cleric Beast")

        no_hp_cfg = PresenceConfig(port_version="0.7", show_boss_hp=False)
        self.assertEqual(
            self.tracker.build_payload(snap, no_hp_cfg, now_mono=21.0).state,
            "Fighting Cleric Beast",
        )

    def test_death_edge_increments_once_and_flashes_temporarily(self) -> None:
        alive = GameSnapshot(
            memory_accessible=True, in_world=True, area_name="Central Yharnam", hp=200, max_hp=500
        )
        dead = GameSnapshot(
            memory_accessible=True, in_world=True, area_name="Central Yharnam", hp=0, max_hp=500
        )

        self.tracker.build_payload(alive, self.config, now_mono=100.0)
        p1 = self.tracker.build_payload(dead, self.config, now_mono=102.0)
        p2 = self.tracker.build_payload(dead, self.config, now_mono=104.0)
        self.assertEqual(self.tracker.deaths, 1)
        self.assertEqual(p1.state, "YOU DIED")
        self.assertEqual(p1.large_text, "HP 0/500 • 1 Death")
        self.assertEqual(p1.small_image, "skull_badge")
        self.assertEqual(p2.state, "YOU DIED")

        respawned = GameSnapshot(
            memory_accessible=True, in_world=True, area_name="Hunter's Dream", hp=500, max_hp=500
        )
        p3 = self.tracker.build_payload(respawned, self.config, now_mono=115.0)
        self.assertEqual(p3.details, "Hunter's Dream")
        self.assertEqual(p3.state, "Preparing for the Hunt")
        self.assertEqual(p3.large_text, "HP 500/500 • 1 Death")

    def test_coop_party_and_classic_mode_flags(self) -> None:
        coop = GameSnapshot(
            memory_accessible=True,
            in_world=True,
            area_name="Old Yharnam",
            hp=700,
            max_hp=700,
            level=35,
            echoes=9000,
            insight=8,
            build_name="Strength Build",
            session_state=SESSION_STATE_HOST,
            party_members=2,
            cooperators=1,
            invaders=0,
        )
        p = self.tracker.build_payload(coop, self.config, now_mono=10.0)
        self.assertEqual(p.state, "Hosting Co-op")
        self.assertEqual(p.large_text, "HP 700/700 • 0 Deaths")
        self.assertEqual(p.party_size, (2, 3))
        self.assertIsNotNone(p.party_id)
        self.assertEqual(p.small_image, "bell_badge")

        classic_cfg = PresenceConfig(port_version="0.7", show_activity=False)
        p_classic = self.tracker.build_payload(coop, classic_cfg, now_mono=12.0)
        self.assertEqual(p_classic.state, "Hosting Co-op • BL 35 • 9,000 Echoes • 8 Insight")

        minimal_cfg = PresenceConfig(
            port_version="0.7",
            area_images=True,
            show_activity=False,
            show_boss=False,
            show_build=False,
            show_echoes=False,
            show_insight=False,
            show_stats_tooltip=False,
            show_deaths=False,
            show_death_flash=False,
            show_party=False,
        )
        p_min = self.tracker.build_payload(coop, minimal_cfg, now_mono=14.0)
        self.assertEqual(p_min.details, "Old Yharnam")
        self.assertEqual(p_min.state, "Native PC • bbport v0.7")
        self.assertEqual(p_min.large_image, "area_old_yharnam")
        self.assertEqual(p_min.large_text, "Bloodborne")
        self.assertIsNone(p_min.party_size)


if __name__ == "__main__":
    unittest.main()
