#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Standalone entrypoint so checkout users can run without installing via pip."""

from __future__ import annotations

from pathlib import Path
import sys

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from bbport_rpc.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(entry_script=Path(__file__).resolve()))
