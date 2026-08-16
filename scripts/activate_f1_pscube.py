#!/usr/bin/env python3
"""F-1 (7055) 用の薄いラッパー。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHOP_KEY = "f1_kyoto_kawaramachi"


def main() -> int:
    args = sys.argv[1:]
    cmd = [sys.executable, str(PROJECT_ROOT / "scripts" / "activate_pscube.py"), "--shop", SHOP_KEY, *args]
    return subprocess.call(cmd, cwd=PROJECT_ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
