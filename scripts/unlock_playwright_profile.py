#!/usr/bin/env python3
"""Stop processes that lock the Playwright profile and clear Singleton locks."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

PROFILE = Path(__file__).resolve().parents[1] / "data" / "playwright_profile"
LOCK_NAMES = ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile")


def _chrome_pids_using_profile() -> list[str]:
    ps = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            (
                "Get-CimInstance Win32_Process -Filter \"name='chrome.exe' or name='chromium.exe'\" | "
                "Where-Object { $_.CommandLine -like '*playwright_profile*' } | "
                "Select-Object -ExpandProperty ProcessId"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return [line.strip() for line in ps.stdout.splitlines() if line.strip().isdigit()]


def _clear_singleton_locks(profile_dir: Path) -> int:
    cleared = 0
    if not profile_dir.exists():
        return 0
    for path in profile_dir.rglob("*"):
        if path.is_file() and path.name in LOCK_NAMES:
            try:
                path.unlink(missing_ok=True)
                cleared += 1
            except OSError:
                pass
    return cleared


def main() -> int:
    pids = _chrome_pids_using_profile()
    if pids:
        print(f"Stopping {len(pids)} Chrome process(es) locking profile...", flush=True)
        for pid in pids:
            subprocess.run(["taskkill", "/PID", pid, "/F"], check=False)
            print(f"  stopped {pid}", flush=True)
        time.sleep(2)
    else:
        print(f"No chrome lock: {PROFILE}", flush=True)

    cleared = _clear_singleton_locks(PROFILE)
    work = PROFILE.parent / "playwright_profile_work"
    cleared += _clear_singleton_locks(work)
    if cleared:
        print(f"Cleared {cleared} singleton lock file(s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
