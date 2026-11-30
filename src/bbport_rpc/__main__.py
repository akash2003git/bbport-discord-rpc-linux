# SPDX-License-Identifier: GPL-2.0-or-later
"""Allow executing `python3 -m bbport_rpc`."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
