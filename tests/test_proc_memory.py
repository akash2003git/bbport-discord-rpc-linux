import subprocess
import sys
import unittest
from unittest import mock

from bbport_rpc.proc_memory import ProcessMemoryReader, find_image_base_from_maps
from bbport_rpc.reader import REQUIRED_IMAGE_OFFSETS, GameStateReader


class TestProcMemoryAndReader(unittest.TestCase):
    def test_vma_coalescing_handles_mprotect_splits_and_segment_gaps(self) -> None:
        ranges = [
            (0x400000, 0x410000, "r-xp", 123, "/usr/bin/bb-probe"),
            (0x07F0000000, 0x07F0800000, "rw-p", 0, ""),
            (0x0800000000, 0x0800B84000, "r-xp", 0, ""),
            (0x0800B84000, 0x0800B85000, "rwxp", 0, ""),
            (0x0800B85000, 0x08050DA000, "r-xp", 0, ""),
            (0x08050DA000, 0x08050DC000, "---p", 0, ""),
            (0x08050DC000, 0x08056D4000, "rw-p", 0, ""),
        ]
        self.assertEqual(
            find_image_base_from_maps(ranges, required_offsets=REQUIRED_IMAGE_OFFSETS),
            0x0800000000,
        )

    def test_real_process_vm_readv_reads_all_game_structs(self) -> None:
        child_script = """
import ctypes, mmap, struct, sys

def alloc(sz):
    m = mmap.mmap(-1, sz, prot=mmap.PROT_READ | mmap.PROT_WRITE)
    return m, ctypes.addressof(ctypes.c_char.from_buffer(m))

base_m, base = alloc(0x2000)
entries_m, entries = alloc(0x1000)
arr_m, arr = alloc(0x1000)
list_m, mlist = alloc(0x1000)
gauge_m, gauge = alloc(0x2000)
chr_m, chr_ptr = alloc(0x1000)
world_m, world = alloc(0x1000)
mods_m, mods = alloc(0x1000)
hp_m, hp_data = alloc(0x1000)
slots_m, slots = alloc(0x1000)
local_m, local = alloc(0x1000)
match_m, matching = alloc(0x1000)
glob_m, glob = alloc(0x2000)
pop_m, pop = alloc(0x1000)

# Map list -> m21_00_00_00 (Hunter's Dream)
struct.pack_into("<I", entries_m, 1 * 0xA0 + 8, 0x15000000)
struct.pack_into("<i", arr_m, 0x18, 4)
struct.pack_into("<Q", arr_m, 0x20, entries)
struct.pack_into("<Q", list_m, 0x10, arr)
struct.pack_into("<i", list_m, 0x20, 1)

# Boss bar slot 0 -> Father Gascoigne (271000) with handle 0x4005 (block 1, index 5) + Boss HP 3200 / 5000 (64%)
struct.pack_into("<ii", gauge_m, 0x1658, 271000, 0x4005)
struct.pack_into("<i", gauge_m, 0x165C + 0x14, -1)
struct.pack_into("<i", gauge_m, 0x165C + 0x28, -1)
struct.pack_into("<i", gauge_m, 0x804, 1)
struct.pack_into("<i", gauge_m, 0x808, 2)
struct.pack_into("<i", gauge_m, 0xA0, 1)

boss_blk_m, boss_blk = alloc(0x1000)
boss_arr_m, boss_arr = alloc(0x1000)
boss_chr_m, boss_chr = alloc(0x1000)
boss_mods_m, boss_mods = alloc(0x1000)
boss_hp_m, boss_hp_data = alloc(0x1000)
struct.pack_into("<ii", boss_hp_m, 0xF8, 3200, 5000)
struct.pack_into("<Q", boss_mods_m, 0x20, boss_hp_data)
struct.pack_into("<Q", boss_chr_m, 0x3B0, boss_mods)
struct.pack_into("<Q", boss_arr_m, 5 * 0x38, boss_chr)
struct.pack_into("<IIQ", boss_blk_m, 0, 8, 0, boss_arr)
struct.pack_into("<Q", world_m, 0x850 + 1 * 8, boss_blk)

# Player HP: 420 / 650, Stamina: 72 / 110, XYZ: (12.5, -3.25, 84.0)
struct.pack_into("<ii", hp_m, 0xF8, 420, 650)
struct.pack_into("<ii", hp_m, 0x134, 72, 110)
struct.pack_into("<Q", mods_m, 0x20, hp_data)
struct.pack_into("<Q", chr_m, 0x3B0, mods)

phys_m, phys = alloc(0x1000)
pmods_m, pmods = alloc(0x1000)
pdata_m, pdata = alloc(0x1000)
proxy_m, proxy = alloc(0x1000)
struct.pack_into("<3f", phys_m, 0x1E0, 12.5, -3.25, 84.0)
struct.pack_into("<Q", pmods_m, 0x68, phys)
struct.pack_into("<Q", pdata_m, 0x3B0, pmods)
struct.pack_into("<Q", proxy_m, 0x08, pdata)
struct.pack_into("<Q", chr_m, 0x58, proxy)
struct.pack_into("<Q", world_m, 0x60, chr_ptr)

# MenuFlow -> past title (+0xB11=1), scene "GemEquip", overlay initially 0 (stale MenuMan+0x804 must NOT trigger loading)
mflow_m, mflow = alloc(0x1000)
mcont_m, mcont = alloc(0x1000)
mscene_m, mscene = alloc(0x1000)
mstr_m, mstr = alloc(0x100)
mstr_m[:18] = "GemEquip\\0".encode("utf-16le")
struct.pack_into("<Q", mscene_m, 0x30, mstr)
struct.pack_into("<Q", mcont_m, 0x58, 1)
struct.pack_into("<Q", mcont_m, 0x10, mscene)
struct.pack_into("<Q", mflow_m, 0xA88, mcont)
mflow_m[0xB11] = 1

mload_scene_m, mload_scene = alloc(0x100)
mload_str_m, mload_str = alloc(0x40)
mload_str_m[:22] = "NowLoading\\0".encode("utf-16le")
struct.pack_into("<Q", mload_scene_m, 0x30, mload_str)

mfade_scene_m, mfade_scene = alloc(0x100)
mfade_str_m, mfade_str = alloc(0x40)
mfade_str_m[:10] = "Fade\\0".encode("utf-16le")
struct.pack_into("<Q", mfade_scene_m, 0x30, mfade_str)

# WorldTalkMan -> Talking to Eileen (241315), TalkingTime=0.0 (active conv!), Player Damaged (1), Not Bonfire (0)
wtalk_m, wtalk = alloc(0x5000)
struct.pack_into("<i", wtalk_m, 0x3FFC, 241315)
struct.pack_into("<f", wtalk_m, 0x400C, 0.0)
wtalk_m[0x4040] = 1
wtalk_m[0x4048] = 0

# RemoManOwner -> Cutscene Playing (flag bit 0x1)
rowner_m, rowner = alloc(0x1000)
rman_m, rman = alloc(0x1000)
rman_m[0x168] = 1
struct.pack_into("<Q", rowner_m, 0x08, rman)

# PlayerGameData: VIT 16 (+0x40), END 12 (+0x48), unused 0 (+0x50), STR/SKL/BLT/ARC, Insight, Level, Echoes
struct.pack_into("<i", local_m, 0x40, 16)
struct.pack_into("<i", local_m, 0x48, 12)
struct.pack_into("<i", local_m, 0x50, 0)
struct.pack_into("<i", local_m, 0x58, 25)
struct.pack_into("<i", local_m, 0x60, 24)
struct.pack_into("<i", local_m, 0x68, 7)
struct.pack_into("<i", local_m, 0x70, 8)
struct.pack_into("<i", local_m, 0x84, 12)
struct.pack_into("<i", local_m, 0x90, 42)
struct.pack_into("<i", local_m, 0x94, 18500)
struct.pack_into("<Q", slots_m, 0x08, local)

# Multiplayer: Host (state=3), 1 cooperator, 0 invaders, 2 total members
struct.pack_into("<i", match_m, 0x124, 3)
struct.pack_into("<4i", pop_m, 0x08, 1, 0, 0, 2)
struct.pack_into("<Q", glob_m, 0x16F8, pop)

# Pointer table inside base_m at small offsets
struct.pack_into("<Q", base_m, 0x100, mlist)
struct.pack_into("<Q", base_m, 0x110, gauge)
struct.pack_into("<Q", base_m, 0x120, world)
struct.pack_into("<Q", base_m, 0x130, slots)
struct.pack_into("<Q", base_m, 0x150, matching)
struct.pack_into("<Q", base_m, 0x160, glob)
struct.pack_into("<Q", base_m, 0x170, mflow)
struct.pack_into("<Q", base_m, 0x180, wtalk)
struct.pack_into("<Q", base_m, 0x190, rowner)
struct.pack_into("<i", base_m, 0x1A0, -1)

print(base, flush=True)
for line in sys.stdin:
    cmd = line.strip()
    if cmd == "load":
        struct.pack_into("<Q", mflow_m, 0xA78, mload_scene)
    elif cmd == "fade":
        struct.pack_into("<Q", mflow_m, 0xA78, mfade_scene)
    else:
        break
    print("ok", flush=True)
"""
        proc = subprocess.Popen(
            [sys.executable, "-c", child_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            fake_base = int(proc.stdout.readline().strip())
            mem = ProcessMemoryReader(proc.pid)
            mem.image_base = fake_base

            with (
                mock.patch("bbport_rpc.reader.CURRENT_MAP_LIST_PTR_OFFSET", 0x100),
                mock.patch("bbport_rpc.reader.BOSS_GAUGE_PTR_OFFSET", 0x110),
                mock.patch("bbport_rpc.reader.MENU_MAN_PTR_OFFSET", 0x110),
                mock.patch("bbport_rpc.reader.WORLD_CHR_MAN_PTR_OFFSET", 0x120),
                mock.patch("bbport_rpc.reader.PLAYER_SLOT_MANAGER_PTR_OFFSET", 0x130),
                mock.patch("bbport_rpc.reader.MATCHING_STATE_PTR_OFFSET", 0x150),
                mock.patch("bbport_rpc.reader.GLOBAL_STATE_PTR_OFFSET", 0x160),
                mock.patch("bbport_rpc.reader.MENU_FLOW_PTR_OFFSET", 0x170),
                mock.patch("bbport_rpc.reader.WORLD_TALK_MAN_PTR_OFFSET", 0x180),
                mock.patch("bbport_rpc.reader.REMO_MAN_OWNER_PTR_OFFSET", 0x190),
                mock.patch("bbport_rpc.reader.USING_LAMP_OFFSET", 0x1A0),
            ):
                snap = GameStateReader().read(mem)

                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write("load\n")
                proc.stdin.flush()
                self.assertEqual(proc.stdout.readline().strip(), "ok")
                snap_load = GameStateReader().read(mem)

                proc.stdin.write("fade\n")
                proc.stdin.flush()
                self.assertEqual(proc.stdout.readline().strip(), "ok")
                snap_fade = GameStateReader().read(mem)

            self.assertTrue(snap.memory_accessible)
            self.assertTrue(snap.in_world)
            self.assertEqual(snap.area_name, "Hunter's Dream")
            self.assertEqual(snap.boss_name, "Father Gascoigne")
            self.assertEqual(snap.boss_hp_pct, 64)
            self.assertEqual((snap.hp, snap.max_hp), (420, 650))
            self.assertEqual((snap.stamina, snap.max_stamina), (72, 110))
            self.assertEqual(snap.position, (12.5, -3.25, 84.0))
            self.assertEqual((snap.stats.vitality, snap.stats.endurance), (16, 12))
            self.assertEqual(snap.level, 42)
            self.assertEqual(snap.insight, 12)
            self.assertEqual(snap.echoes, 18500)
            self.assertEqual(snap.build_name, "Quality Build")
            self.assertEqual((snap.session_state, snap.party_members, snap.cooperators), (3, 2, 1))
            self.assertEqual(snap.menu_name, "GemEquip")
            self.assertEqual(snap.menu_activity, "Fortifying Blood Gems")
            self.assertFalse(snap.is_loading)
            self.assertTrue(snap_load.is_loading)
            self.assertFalse(snap_fade.is_loading)
            self.assertEqual(snap.loading_screen_id, 2)
            self.assertFalse(snap.on_title)
            self.assertTrue(snap.in_cutscene)
            self.assertEqual(snap.talking_id, 241315)
            self.assertTrue(snap.player_damaged)
            self.assertFalse(snap.resting_at_lamp)
        finally:
            if proc.stdin:
                proc.stdin.close()
            if proc.stdout:
                proc.stdout.close()
            proc.kill()
            proc.wait(timeout=2)


if __name__ == "__main__":
    unittest.main()
