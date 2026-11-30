# SPDX-License-Identifier: GPL-2.0-or-later
"""Linux /proc discovery and non-blocking process_vm_readv memory reader."""

from __future__ import annotations

import ctypes
import errno
import os
from pathlib import Path
import struct

from .game_data import LOW_MIN, MIN_IMAGE_BYTES, USER_MIN


class _IOVec(ctypes.Structure):
    _fields_ = [("iov_base", ctypes.c_void_p), ("iov_len", ctypes.c_size_t)]


def _load_process_vm_readv():
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    fn = libc.process_vm_readv
    fn.argtypes = [
        ctypes.c_int,
        ctypes.POINTER(_IOVec),
        ctypes.c_ulong,
        ctypes.POINTER(_IOVec),
        ctypes.c_ulong,
        ctypes.c_ulong,
    ]
    fn.restype = ctypes.c_ssize_t
    return fn


_PROCESS_VM_READV = _load_process_vm_readv()


def find_probe_pid(probe_bin: Path | None = None, proc_root: Path = Path("/proc")) -> int | None:
    """Locate a running bb-probe process PID via /proc."""
    target = str(probe_bin) if probe_bin is not None else ""
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return None

    for name in entries:
        if not name.isdigit():
            continue
        pid_dir = proc_root / name
        if target:
            try:
                exe = os.readlink(pid_dir / "exe").removesuffix(" (deleted)")
                if exe == target:
                    return int(name)
            except OSError:
                pass

        try:
            comm = (pid_dir / "comm").read_text(encoding="utf-8", errors="replace").strip()
            if comm == "bb-probe":
                return int(name)
        except OSError:
            continue
    return None


def parse_proc_maps_ranges(
    pid: int, proc_root: Path = Path("/proc")
) -> list[tuple[int, int, str, int, str]]:
    """Parse /proc/<pid>/maps into (start, end, perms, inode, pathname) tuples."""
    ranges: list[tuple[int, int, str, int, str]] = []
    try:
        text = (proc_root / str(pid) / "maps").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ranges

    for line in text.splitlines():
        parts = line.split(None, 5)
        if len(parts) < 5:
            continue
        addr_range, perms, _offset, _dev, inode_str = parts[:5]
        pathname = parts[5].strip() if len(parts) > 5 else ""
        try:
            start_s, end_s = addr_range.split("-", 1)
            ranges.append((int(start_s, 16), int(end_s, 16), perms, int(inode_str), pathname))
        except ValueError:
            continue
    return ranges


def find_image_base_from_maps(
    ranges: list[tuple[int, int, str, int, str]],
    required_offsets: tuple[int, ...] = (),
    low_min: int = LOW_MIN,
    user_min: int = USER_MIN,
    min_image_bytes: int = MIN_IMAGE_BYTES,
) -> int | None:
    """Locate the guest eboot image base by coalescing contiguous low-arena VMAs."""
    runs: list[tuple[int, int]] = []
    readable: list[tuple[int, int]] = []

    for start, end, perms, inode, pathname in ranges:
        if inode != 0 or pathname or not (low_min <= start < user_min):
            continue
        if "r" in perms:
            readable.append((start, end))
        if runs and runs[-1][1] == start:
            runs[-1] = (runs[-1][0], end)
        else:
            runs.append((start, end))

    def is_readable(addr: int) -> bool:
        return any(s <= addr < e for s, e in readable)

    for run_start, run_end in runs:
        if run_end - run_start < min_image_bytes:
            continue
        if all(is_readable(run_start + offset) for offset in required_offsets):
            return run_start
    return None


class ProcessMemoryReader:
    """Non-intrusive read-only memory reader backed by Linux process_vm_readv."""

    def __init__(
        self,
        pid: int,
        required_offsets: tuple[int, ...] = (),
        proc_root: Path = Path("/proc"),
    ) -> None:
        self.pid = int(pid)
        self.required_offsets = required_offsets
        self.proc_root = proc_root
        self.image_base: int | None = None
        self.perm_denied = False

    def read_bytes(self, addr: int, size: int) -> bytes | None:
        if self.perm_denied or addr < 0x10000 or addr >= 0x7FFFFFFFFFFF or size <= 0:
            return None
        buf = (ctypes.c_ubyte * size)()
        local = _IOVec(ctypes.addressof(buf), size)
        remote = _IOVec(addr, size)
        ctypes.set_errno(0)
        got = _PROCESS_VM_READV(self.pid, ctypes.byref(local), 1, ctypes.byref(remote), 1, 0)
        if got != size:
            if ctypes.get_errno() == errno.EPERM:
                self.perm_denied = True
            return None
        return bytes(buf)

    def _read_fmt(self, addr: int, fmt: str) -> int | None:
        size = struct.calcsize(fmt)
        raw = self.read_bytes(addr, size)
        return struct.unpack(fmt, raw)[0] if raw is not None else None

    def read_u64(self, addr: int) -> int | None:
        return self._read_fmt(addr, "<Q")

    def read_u32(self, addr: int) -> int | None:
        return self._read_fmt(addr, "<I")

    def read_u8(self, addr: int) -> int | None:
        return self._read_fmt(addr, "<B")

    def read_i32(self, addr: int) -> int | None:
        return self._read_fmt(addr, "<i")

    def ensure_image_base(self) -> int | None:
        if self.image_base is not None:
            return self.image_base
        ranges = parse_proc_maps_ranges(self.pid, self.proc_root)
        self.image_base = find_image_base_from_maps(
            ranges, required_offsets=self.required_offsets
        )
        return self.image_base
