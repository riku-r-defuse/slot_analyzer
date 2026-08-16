from __future__ import annotations

from slot_analyzer.pscube_client import WarmupBlockedError
from slot_analyzer.pscube_warm import (
    is_hard_block_text,
    is_listing_blocked_error,
    page_is_ready,
    pick_ready_pscube_page,
)


def test_is_listing_blocked_detects_http_403_message() -> None:
    assert is_listing_blocked_error(RuntimeError("HTTP Error 403: "))
    assert is_listing_blocked_error(WarmupBlockedError("HTTP warmup blocked (403) for x"))
    assert is_listing_blocked_error(RuntimeError("listing_blocked_403: curl"))
    assert is_listing_blocked_error(RuntimeError("Cloudflare/auth challenge timeout: x"))
    assert not is_listing_blocked_error(RuntimeError("connection reset by peer"))


def test_cookie_jar_roundtrip(tmp_path) -> None:
    from slot_analyzer.pscube_warm import load_cookie_jar, save_cookie_jar

    path = tmp_path / "pscube_cf_cookies.json"
    save_cookie_jar(
        path,
        [{"name": "cf_clearance", "value": "abc", "domain": ".pscube.jp", "path": "/"}],
    )
    loaded = load_cookie_jar(path)
    assert loaded[0]["name"] == "cf_clearance"
    assert loaded[0]["value"] == "abc"


class _Resp:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class _HttpExc(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP Error {status_code}")
        self.response = _Resp(status_code)


def test_is_listing_blocked_reads_response_status() -> None:
    assert is_listing_blocked_error(_HttpExc(403))
    assert is_listing_blocked_error(_HttpExc(429))
    assert not is_listing_blocked_error(_HttpExc(404))


class _FakePage:
    def __init__(self, url: str, title: str) -> None:
        self.url = url
        self._title = title

    def title(self) -> str:
        return self._title


class _FakeContext:
    def __init__(self, pages: list[_FakePage]) -> None:
        self.pages = pages


def test_pick_ready_pscube_page_prefers_titled_machine_tab() -> None:
    uid = "c734601"
    empty = _FakePage(f"https://www.pscube.jp/x/{uid}/", "")
    challenge = _FakePage(f"https://www.pscube.jp/x/{uid}/", "認証確認中")
    ready = _FakePage(
        f"https://www.pscube.jp/x/{uid}/cgi-bin/nc-v05-003.php",
        "P'sCUBE｜LB異世界かるてっと",
    )
    other = _FakePage("https://www.pscube.jp/x/c999999/", "P'sCUBE｜他店")
    ctx = _FakeContext([empty, challenge, other, ready])
    picked = pick_ready_pscube_page(ctx, uid)
    assert picked is ready
    assert page_is_ready(ready)
    assert not page_is_ready(empty)
    assert not page_is_ready(challenge)


def test_try_send_discord_message_soft_fails(monkeypatch) -> None:
    from slot_analyzer import discord_notify

    def boom(*_a, **_k):
        raise ConnectionError("dns fail")

    monkeypatch.setattr(discord_notify, "send_discord_message", boom)
    assert discord_notify.try_send_discord_message("hi") is False
