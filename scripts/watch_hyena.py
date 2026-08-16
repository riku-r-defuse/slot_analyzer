#!/usr/bin/env python3
"""狙い目ルール付きハイエナ通知エントリ（watch_hyena_ptown の薄いラッパ）.

計画上の入口名。実体は watch_hyena_ptown.py。
"""
from __future__ import annotations

import runpy
from pathlib import Path

if __name__ == "__main__":
    target = Path(__file__).with_name("watch_hyena_ptown.py")
    runpy.run_path(str(target), run_name="__main__")
