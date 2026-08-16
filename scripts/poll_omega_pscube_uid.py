#!/usr/bin/env python3
"""mitm キャプチャに pscube UID が現れるまで待ち、見つかったら auto-activate する。"""
from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOG_FILE = PROJECT_ROOT / "data" / "logs" / "omega_pscube_poll.log"
INTERVAL_SEC = 15
MAX_MINUTES = 60


def log(msg: str) -> None:
    line = f"{msg}\n"
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as fp:
        fp.write(line)
    print(msg, flush=True)


def main() -> int:
    deadline = datetime.now() + timedelta(minutes=MAX_MINUTES)
    log(f"=== omega pscube poll start {datetime.now():%Y-%m-%d %H:%M:%S} ===")

    extract = [
        sys.executable,
        str(PROJECT_ROOT / "scripts" / "extract_pscube_from_mitm.py"),
        "--shop",
        "entertainment_omega_teramachi",
        "--auto-activate",
    ]

    while datetime.now() < deadline:
        completed = subprocess.run(extract, cwd=PROJECT_ROOT, check=False)
        if completed.returncode == 0:
            log(f"=== SUCCESS {datetime.now():%Y-%m-%d %H:%M:%S} exit=0 ===")
            return 0
        time.sleep(INTERVAL_SEC)

    log(f"=== TIMEOUT {datetime.now():%Y-%m-%d %H:%M:%S} ===")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
