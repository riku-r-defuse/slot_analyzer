"""P'sCUBE Cloudflare 対策: Playwright で cookie 温め / 一覧ブラウザ取得."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from slot_analyzer.config import AppConfig, ShopConfig
from slot_analyzer.browser_profiles import playwright_profile_dir
from slot_analyzer.parsers.ptown_parser import (
    MachineDailyRecord,
    MachineModel,
    parse_machine_daily,
    parse_machine_index,
)
from slot_analyzer.pscube_client import (
    CurlCffiClient,
    build_machine_page_urls,
    build_pscube_urls,
)


def _safe_print(message: str) -> None:
    try:
        print(message, flush=True)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(
            message.encode(enc, errors="replace").decode(enc, errors="replace"),
            flush=True,
        )


def is_challenge_title(title: str) -> bool:
    return any(
        token in title
        for token in ("認証確認", "しばらくお待ち", "Just a moment", "Attention Required")
    )


def page_is_ready(page: Any) -> bool:
    """Empty title / CF challenge 中でないページか."""
    try:
        title = (page.title() or "").strip()
    except Exception:
        return False
    return bool(title) and not is_challenge_title(title)


def pick_ready_pscube_page(context: Any, pscube_uid: str) -> Any | None:
    """CDP 上で既に通っている同店舗タブを優先して返す."""
    fallback = None
    for candidate in getattr(context, "pages", []) or []:
        try:
            url = candidate.url or ""
        except Exception:
            continue
        if "pscube.jp" not in url or pscube_uid not in url:
            continue
        if page_is_ready(candidate):
            return candidate
        if fallback is None:
            fallback = candidate
    return fallback


def is_hard_block_text(text: str) -> bool:
    return any(
        token in text
        for token in (
            "接続が拒否",
            "アクセスが拒否",
            "Access denied",
            "Attention Required! | Cloudflare",
        )
    )


def _try_click_cloudflare_widget(page: Any) -> None:
    """可能なら Turnstile / チェックボックスを一度クリックする."""
    selectors = (
        "iframe[src*='challenges.cloudflare.com']",
        "iframe[src*='turnstile']",
        "iframe[title*='Widget']",
        "input[type='checkbox']",
        "#challenge-stage",
        ".cf-turnstile",
    )
    for selector in selectors:
        try:
            loc = page.locator(selector).first
            if loc.count() == 0:
                continue
            loc.click(timeout=1500, force=True)
            _safe_print(f"[pscube-warm] clicked challenge widget: {selector}")
            return
        except Exception:
            continue
    # iframe 内クリック
    for frame in page.frames:
        try:
            url = frame.url or ""
            if "challenge" not in url and "turnstile" not in url:
                continue
            box = frame.locator("input[type='checkbox'], body").first
            box.click(timeout=1500, force=True)
            _safe_print("[pscube-warm] clicked inside challenge frame")
            return
        except Exception:
            continue


def wait_challenge(page: Any, *, label: str, timeout_sec: int = 180) -> None:
    deadline = time.monotonic() + timeout_sec
    prompted = False
    clicked = False
    while time.monotonic() < deadline:
        title = (page.title() or "").strip()
        body = ""
        try:
            body = page.inner_text("body", timeout=1000)
        except Exception:
            pass
        if is_hard_block_text(title) or is_hard_block_text(body):
            raise RuntimeError(
                f"listing_blocked_403: connection refused / access denied ({label})"
            )
        # 空タイトルは未ロード扱い（CDP直後の偽成功を防ぐ）
        if title and not is_challenge_title(title):
            if is_hard_block_text(body):
                raise RuntimeError(
                    f"listing_blocked_403: connection refused / access denied ({label})"
                )
            _safe_print(f"[ok] {label}: title={title[:60]}")
            return
        if not clicked:
            _try_click_cloudflare_widget(page)
            clicked = True
        if not prompted:
            _safe_print(
                "[pscube-warm] Cloudflare認証中です。"
                "開いたChromeでチェックボックス等があれば手動で完了してください。"
            )
            prompted = True
        shown = title[:40] if title else "(empty title)"
        _safe_print(f"[wait] {label}: {shown} ...")
        page.wait_for_timeout(3000)
    raise RuntimeError(f"Cloudflare/auth challenge timeout: {label}")


def fetch_json_via_page(page: Any, url: str, *, referer: str) -> dict | list:
    result = page.evaluate(
        """async ({ url, referer }) => {
            const response = await fetch(url, {
                headers: {
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json, text/javascript, */*; q=0.01',
                    'Referer': referer,
                },
                credentials: 'include',
            });
            const text = await response.text();
            return { status: response.status, text };
        }""",
        {"url": url, "referer": referer},
    )
    if result["status"] != 200:
        raise RuntimeError(
            f"fetch {url} -> HTTP {result['status']}: {str(result['text'])[:120]}"
        )
    return json.loads(result["text"])


def verify_pscube_access(page: Any, *, machine_index_url: str, referer: str) -> None:
    """突破後に index JSON が取れることまで確認する."""
    payload = fetch_json_via_page(page, machine_index_url, referer=referer)
    if not isinstance(payload, (dict, list)):
        raise RuntimeError("pscube index returned unexpected payload type")
    _safe_print("[ok] pscube index fetch verified")


def ensure_verified_pscube_page(
    page: Any,
    *,
    shop_url: str,
    pscube_uid: str,
    challenge_timeout_sec: int = 90,
) -> Any:
    """通っているように見えるタブでも XHR 403 なら root で再認証する."""
    urls = build_pscube_urls(pscube_uid)
    try:
        verify_pscube_access(
            page,
            machine_index_url=urls["machine_index"],
            referer=shop_url,
        )
        return page
    except Exception as first_exc:
        _safe_print(f"[pscube-warm] ready-tab verify failed; re-auth: {first_exc}")
    page.goto(shop_url, wait_until="domcontentloaded", timeout=120000)
    page.wait_for_timeout(1000)
    page.goto(urls["root"], wait_until="domcontentloaded", timeout=120000)
    wait_challenge(page, label="pscube root re-auth", timeout_sec=challenge_timeout_sec)
    verify_pscube_access(
        page,
        machine_index_url=urls["machine_index"],
        referer=shop_url,
    )
    return page

def cookie_jar_path(data_dir: Path) -> Path:
    return data_dir / "pscube_cf_cookies.json"


def save_cookie_jar(path: Path, cookies: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    slim = [
        {
            "name": c.get("name"),
            "value": c.get("value"),
            "domain": c.get("domain") or ".pscube.jp",
            "path": c.get("path") or "/",
        }
        for c in cookies
        if c.get("name") and c.get("value") is not None
    ]
    path.write_text(json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8")
    _safe_print(f"[pscube-warm] saved cookie jar ({len(slim)}) -> {path}")


def load_cookie_jar(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return raw if isinstance(raw, list) else []


def _inject_cookies(client: CurlCffiClient, cookies: list[dict]) -> None:
    for cookie in cookies:
        domain = cookie.get("domain") or ".pscube.jp"
        client._session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=domain,
            path=cookie.get("path") or "/",
        )
    _safe_print(f"[pscube-warm] injected {len(cookies)} cookies")


def apply_saved_cookies(client: CurlCffiClient, data_dir: Path) -> bool:
    cookies = load_cookie_jar(cookie_jar_path(data_dir))
    if not cookies:
        return False
    _inject_cookies(client, cookies)
    client.mark_warmed_up()
    return True


def _launch_context(
    playwright: Any,
    *,
    profile_dir: Path,
    headless: bool,
    cdp_url: str | None,
):
    if cdp_url:
        _safe_print(f"[pscube-warm] connect_over_cdp {cdp_url}")
        browser = playwright.chromium.connect_over_cdp(cdp_url)
        contexts = browser.contexts
        if contexts:
            return contexts[0], False  # don't close browser-owned context fully
        context = browser.new_context(locale="ja-JP")
        return context, False

    profile_dir.mkdir(parents=True, exist_ok=True)
    launch_kwargs = {
        "user_data_dir": str(profile_dir),
        "headless": headless,
        "locale": "ja-JP",
        "viewport": {"width": 1280, "height": 900},
        "args": ["--disable-blink-features=AutomationControlled"],
    }
    try:
        context = playwright.chromium.launch_persistent_context(
            channel="chrome",
            **launch_kwargs,
        )
    except Exception:
        context = playwright.chromium.launch_persistent_context(**launch_kwargs)
    return context, True


def warm_pscube_cookies(
    *,
    shop_url: str,
    pscube_uid: str,
    client: CurlCffiClient,
    profile_dir: Path,
    headless: bool = False,
    prefer_headed_on_challenge: bool = True,
    cdp_url: str | None = None,
    cookie_jar: Path | None = None,
    challenge_timeout_sec: int = 240,
) -> None:
    """Playwright で pscube root を開き、cookie を CurlCffiClient に注入する."""
    import os

    cdp_url = cdp_url or os.environ.get("PSCUBE_CDP_URL") or None
    urls = build_pscube_urls(pscube_uid)
    attempts: list[bool] = [headless]
    if prefer_headed_on_challenge and headless and not cdp_url:
        attempts.append(False)

    last_error: Exception | None = None
    cookies: list[dict] = []
    for attempt_headless in attempts:
        mode = "cdp" if cdp_url else ("headless" if attempt_headless else "headed")
        try:
            with sync_playwright() as playwright:
                context, should_close = _launch_context(
                    playwright,
                    profile_dir=profile_dir,
                    headless=attempt_headless,
                    cdp_url=cdp_url,
                )
                try:
                    page = pick_ready_pscube_page(context, pscube_uid)
                    if page is None:
                        page = context.pages[0] if context.pages else context.new_page()
                    timeout = challenge_timeout_sec
                    if cdp_url and timeout > 90:
                        timeout = 90
                    if page_is_ready(page):
                        _safe_print(
                            f"[pscube-warm:{mode}] reuse ready tab: "
                            f"{(page.title() or '')[:40]}"
                        )
                    else:
                        _safe_print(f"[pscube-warm:{mode}] {shop_url}")
                        page.goto(shop_url, wait_until="domcontentloaded", timeout=120000)
                        page.wait_for_timeout(1500)
                        _safe_print(f"[pscube-warm:{mode}] {urls['root']}")
                        page.goto(urls["root"], wait_until="domcontentloaded", timeout=120000)
                        wait_challenge(
                            page, label="pscube root", timeout_sec=timeout
                        )
                    page = ensure_verified_pscube_page(
                        page,
                        shop_url=shop_url,
                        pscube_uid=pscube_uid,
                        challenge_timeout_sec=timeout,
                    )
                    cookies = context.cookies()
                finally:
                    if should_close:
                        context.close()
            break
        except Exception as exc:
            last_error = exc
            _safe_print(f"[pscube-warm] retry after {exc}")
            time.sleep(2)
            if cdp_url:
                break
    else:
        raise RuntimeError(f"pscube cookie warm failed: {last_error}")
    if not cookies and last_error is not None:
        raise RuntimeError(f"pscube cookie warm failed: {last_error}")

    _inject_cookies(client, cookies)
    jar = cookie_jar or cookie_jar_path(profile_dir.parent)
    save_cookie_jar(jar, cookies)
    client.mark_warmed_up()


@dataclass(frozen=True)
class BrowserListingResult:
    models: list[MachineModel]
    records: list[MachineDailyRecord]
    source: str = "browser"


def fetch_listing_via_browser(
    config: AppConfig,
    shop: ShopConfig,
    *,
    day_offsets: tuple[int, ...],
    max_machines: int | None = None,
    headless: bool = False,
    profile_dir: Path | None = None,
    cdp_url: str | None = None,
    challenge_timeout_sec: int = 240,
) -> BrowserListingResult:
    """headed/headless Chrome で機種 index + 台別一覧 JSON を取得する."""
    import os

    if shop.ptown is None or not shop.ptown.pscube_uid:
        raise ValueError(f"shop/ptown/pscube_uid missing: {shop.key}")

    pt = shop.ptown
    urls = build_pscube_urls(pt.pscube_uid)
    profile = profile_dir or playwright_profile_dir()
    cdp_url = cdp_url or os.environ.get("PSCUBE_CDP_URL") or None

    # 無人日次向け: CDP なら長すぎる手動待ちを避け、通っているタブを優先する
    if cdp_url and challenge_timeout_sec > 90:
        challenge_timeout_sec = 90

    with sync_playwright() as playwright:
        context, should_close = _launch_context(
            playwright,
            profile_dir=profile,
            headless=headless,
            cdp_url=cdp_url,
        )
        page = pick_ready_pscube_page(context, pt.pscube_uid)
        if page is None:
            page = context.pages[0] if context.pages else context.new_page()
        try:
            if not page_is_ready(page):
                page.goto(pt.shop_url, wait_until="domcontentloaded", timeout=120000)
                page.wait_for_timeout(1500)
                page.goto(urls["root"], wait_until="domcontentloaded", timeout=120000)
                try:
                    wait_challenge(
                        page, label="pscube root", timeout_sec=challenge_timeout_sec
                    )
                except Exception as root_exc:
                    # root が空タイトルでも、同 context の別タブや index fetch で通ることがある
                    ready = pick_ready_pscube_page(context, pt.pscube_uid)
                    if ready is not None and page_is_ready(ready):
                        _safe_print(
                            f"[browser-listing] root blocked; reuse ready tab: "
                            f"{(ready.title() or '')[:40]}"
                        )
                        page = ready
                    else:
                        raise root_exc
            else:
                _safe_print(
                    f"[browser-listing] reuse ready tab: {(page.title() or '')[:40]}"
                )

            page = ensure_verified_pscube_page(
                page,
                shop_url=pt.shop_url,
                pscube_uid=pt.pscube_uid,
                challenge_timeout_sec=challenge_timeout_sec,
            )
            save_cookie_jar(cookie_jar_path(config.storage.data_dir), context.cookies())

            models_raw = fetch_json_via_page(
                page, urls["machine_index"], referer=pt.shop_url
            )
            models = parse_machine_index(models_raw)
            allowed = set(pt.allowed_bai)
            models = [m for m in models if m.bai in allowed]
            if max_machines is not None:
                models = models[:max_machines]
            _safe_print(f"[browser-listing] models={len(models)} days={day_offsets}")

            records: list[MachineDailyRecord] = []
            for index, model in enumerate(models, start=1):
                view_url, data_url = build_machine_page_urls(
                    pt.pscube_uid,
                    machine_name=model.machine_name,
                    bai=model.bai,
                )
                page.goto(view_url, wait_until="domcontentloaded", timeout=120000)
                if is_challenge_title(page.title()):
                    wait_challenge(
                        page, label=f"view {model.machine_name}", timeout_sec=120
                    )
                payload = fetch_json_via_page(page, data_url, referer=view_url)
                batch = parse_machine_daily(
                    payload,
                    shop_key=shop.key,
                    machine_name=model.machine_name,
                    bai=model.bai,
                    cd_kisyu=model.cd_kisyu,
                    day_offsets=day_offsets,
                )
                records.extend(batch)
                if index % 10 == 0 or index == len(models):
                    _safe_print(
                        f"[browser-listing] [{index}/{len(models)}] "
                        f"{model.machine_name} +{len(batch)}"
                    )
                page.wait_for_timeout(int(config.scraping.request_interval_sec * 1000))
        finally:
            if should_close:
                context.close()

    records.sort(key=lambda item: (item.business_date, item.cd_dai), reverse=True)
    return BrowserListingResult(models=models, records=records)


def is_listing_blocked_error(exc: BaseException) -> bool:
    msg = str(exc)
    if "listing_blocked_403" in msg:
        return True
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status in (403, 429):
        return True
    return any(
        token in msg
        for token in (
            "403",
            "429",
            "WarmupBlocked",
            "Cloudflare",
            "challenge timeout",
            "接続が拒否",
            "access denied",
        )
    )
