import unittest

from bbport_rpc.game_data import (
    BuildStats,
    area_image_key,
    classify_build,
    format_area_name,
    format_boss_name,
)


class TestGameData(unittest.TestCase):
    def test_area_names(self) -> None:
        self.assertEqual(format_area_name(0x15000000), "Hunter's Dream")
        self.assertEqual(format_area_name(0x18010000), "Central Yharnam")
        self.assertEqual(format_area_name(0x18000000), "Cathedral Ward")
        self.assertEqual(format_area_name(0x1D030000), "Chalice Dungeon")
        self.assertEqual(format_area_name(0x22000000), "Hunter's Nightmare")
        self.assertEqual(format_area_name(0x63040000), "m99_04")

    def test_area_image_slugs(self) -> None:
        self.assertEqual(area_image_key("Hunter's Dream"), "area_hunter_s_dream")
        self.assertEqual(area_image_key("Yahar'gul, Unseen Village"), "area_yahar_gul_unseen_village")

    def test_boss_lookup(self) -> None:
        self.assertEqual(format_boss_name(500000), "Cleric Beast")
        self.assertEqual(format_boss_name(452000), "Lady Maria of the Astral Clocktower")
        self.assertEqual(format_boss_name(9999999), "Boss Battle")

    def test_build_classification(self) -> None:
        self.assertIsNone(classify_build(None))
        self.assertIsNone(classify_build(BuildStats(10, 12, 7, 8)))
        self.assertIsNone(classify_build(BuildStats(0, 20, 10, 10)))
        self.assertEqual(classify_build(BuildStats(25, 24, 7, 8)), "Quality Build")
        self.assertEqual(classify_build(BuildStats(12, 30, 8, 28)), "Skill/Arcane Build")
        self.assertEqual(classify_build(BuildStats(40, 14, 7, 8)), "Strength Build")


if __name__ == "__main__":
    unittest.main()
