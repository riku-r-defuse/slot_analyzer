"""日次取得とハイエナ監視で Chrome / Playwright プロファイルを分ける."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"

ROLE_DAILY = "daily"
ROLE_HYENA = "hyena"

# 既存の共有フォルダ。ハイエナ監視がクッキーを持っているので残す。
SHARED_PLAYWRIGHT_PROFILE = DATA_DIR / "playwright_profile"
DAILY_PLAYWRIGHT_PROFILE = DATA_DIR / "playwright_profile_daily"

_PATH_BOUNDARIES = frozenset(" \"'\\/\t,")


def browser_role() -> str:
    return (os.environ.get("SLOT_ANALYZER_BROWSER_ROLE") or "").strip().lower()


def playwright_profile_dir() -> Path:
    """Playwright persistent Chrome の user-data-dir.

    daily: 日次取得専用（ハイエナの Chrome を殺さない）
    hyena: 既存 playwright_profile（監視の CF クッキーを維持）
    """
    role = browser_role()
    if role == ROLE_DAILY:
        path = DAILY_PLAYWRIGHT_PROFILE
    elif role == ROLE_HYENA:
        path = SHARED_PLAYWRIGHT_PROFILE
    else:
        path = SHARED_PLAYWRIGHT_PROFILE
    path.mkdir(parents=True, exist_ok=True)
    return path


def isolate_hyena_from_daily_cdp() -> None:
    """ハイエナ監視は日次の CDP Chrome (9222) に接続しない."""
    if browser_role() == ROLE_HYENA:
        os.environ.pop("PSCUBE_CDP_URL", None)


def _profile_needles(profile_dir: Path) -> list[str]:
    resolved = profile_dir.resolve()
    raw = [
        str(resolved),
        str(resolved).replace("\\", "/"),
        str(profile_dir),
        str(profile_dir).replace("\\", "/"),
    ]
    needles: list[str] = []
    for needle in raw:
        if needle and needle not in needles:
            needles.append(needle)
    return needles


def _is_path_boundary(cmd: str, end: int) -> bool:
    if end >= len(cmd):
        return True
    return cmd[end] in _PATH_BOUNDARIES


def _needle_at_path_boundary(cmd: str, needle: str) -> bool:
    start = 0
    while True:
        idx = cmd.find(needle, start)
        if idx < 0:
            return False
        end = idx + len(needle)
        if _is_path_boundary(cmd, end):
            return True
        start = idx + 1


def chrome_cmd_uses_profile(cmd: str, profile_dir: Path) -> bool:
    """コマンドラインが指定プロファイル（または *_work 複製）を使っているか.

    `playwright_profile` は `playwright_profile_daily` の接頭辞なので、
    単純な部分一致だと日次 Chrome まで落ちる。パス境界で判定する。
    """
    if not cmd:
        return False
    candidates = [profile_dir, profile_dir.parent / f"{profile_dir.name}_work"]
    for candidate in candidates:
        for needle in _profile_needles(candidate):
            if _needle_at_path_boundary(cmd, needle):
                return True
    return False
