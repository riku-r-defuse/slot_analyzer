#!/usr/bin/env python3
"""Stop Chrome processes that lock a specific Playwright profile."""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.browser_profiles import chrome_cmd_uses_profile, playwright_profile_dir

LOCK_NAMES = ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile")


def _chrome_pids_using_profile(profile_dir: Path) -> list[str]:
    ps = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            (
                "Get-CimInstance Win32_Process -Filter \"name='chrome.exe' or name='chromium.exe'\" | "
                "ForEach-Object { '{0}`t{1}' -f $_.ProcessId, $_.CommandLine }"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    pids: list[str] = []
    for line in ps.stdout.splitlines():
        if "\t" not in line:
            continue
        pid, cmd = line.split("\t", 1)
        if not pid.strip().isdigit() or not cmd:
            continue
        if chrome_cmd_uses_profile(cmd, profile_dir):
            pids.append(pid.strip())
    return pids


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
    parser = argparse.ArgumentParser(description="Unlock a Playwright Chrome profile")
    parser.add_argument(
        "--profile",
        default="",
        help="Profile directory (default: role from SLOT_ANALYZER_BROWSER_ROLE)",
    )
    args = parser.parse_args()
    profile = Path(args.profile) if args.profile else playwright_profile_dir()
    pids = _chrome_pids_using_profile(profile)
    if pids:
        print(
            f"Stopping {len(pids)} Chrome process(es) locking {profile}...",
            flush=True,
        )
        for pid in pids:
            subprocess.run(["taskkill", "/PID", pid, "/F"], check=False)
            print(f"  stopped {pid}", flush=True)
        time.sleep(2)
    else:
        print(f"No chrome lock: {profile}", flush=True)

    cleared = _clear_singleton_locks(profile)
    work = profile.parent / f"{profile.name}_work"
    cleared += _clear_singleton_locks(work)
    if cleared:
        print(f"Cleared {cleared} singleton lock file(s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
