from __future__ import annotations

import os

from slot_analyzer.browser_profiles import (
    DAILY_PLAYWRIGHT_PROFILE,
    SHARED_PLAYWRIGHT_PROFILE,
    chrome_cmd_uses_profile,
    isolate_hyena_from_daily_cdp,
    playwright_profile_dir,
)


def test_playwright_profile_dir_splits_by_role(monkeypatch) -> None:
    monkeypatch.setenv("SLOT_ANALYZER_BROWSER_ROLE", "daily")
    assert playwright_profile_dir() == DAILY_PLAYWRIGHT_PROFILE
    monkeypatch.setenv("SLOT_ANALYZER_BROWSER_ROLE", "hyena")
    assert playwright_profile_dir() == SHARED_PLAYWRIGHT_PROFILE


def test_playwright_profile_dir_default_keeps_shared(monkeypatch) -> None:
    monkeypatch.delenv("SLOT_ANALYZER_BROWSER_ROLE", raising=False)
    assert playwright_profile_dir() == SHARED_PLAYWRIGHT_PROFILE
    os.environ.pop("SLOT_ANALYZER_BROWSER_ROLE", None)


def test_chrome_cmd_uses_profile_does_not_match_daily_as_shared() -> None:
    shared = SHARED_PLAYWRIGHT_PROFILE
    daily = DAILY_PLAYWRIGHT_PROFILE
    daily_cmd = f'chrome.exe --user-data-dir={daily}'
    shared_cmd = f'chrome.exe --user-data-dir={shared}'
    work_cmd = f'chrome.exe --user-data-dir={shared.parent / "playwright_profile_work"}'

    assert chrome_cmd_uses_profile(daily_cmd, daily)
    assert not chrome_cmd_uses_profile(daily_cmd, shared)
    assert chrome_cmd_uses_profile(shared_cmd, shared)
    assert not chrome_cmd_uses_profile(shared_cmd, daily)
    assert chrome_cmd_uses_profile(work_cmd, shared)


def test_isolate_hyena_from_daily_cdp(monkeypatch) -> None:
    monkeypatch.setenv("PSCUBE_CDP_URL", "http://127.0.0.1:9222")
    monkeypatch.setenv("SLOT_ANALYZER_BROWSER_ROLE", "hyena")
    isolate_hyena_from_daily_cdp()
    assert "PSCUBE_CDP_URL" not in os.environ

    monkeypatch.setenv("PSCUBE_CDP_URL", "http://127.0.0.1:9222")
    monkeypatch.setenv("SLOT_ANALYZER_BROWSER_ROLE", "daily")
    isolate_hyena_from_daily_cdp()
    assert os.environ.get("PSCUBE_CDP_URL") == "http://127.0.0.1:9222"
