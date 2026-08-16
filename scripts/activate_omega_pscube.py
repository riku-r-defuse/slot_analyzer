#!/usr/bin/env python3
"""オメガ寺町 (7047) 用の薄いラッパー。F-1 と同じ activate_pscube を使う。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHOP_KEY = "entertainment_omega_teramachi"


def main() -> int:
    args = sys.argv[1:]
    cmd = [sys.executable, str(PROJECT_ROOT / "scripts" / "activate_pscube.py"), "--shop", SHOP_KEY, *args]
    return subprocess.call(cmd, cwd=PROJECT_ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
