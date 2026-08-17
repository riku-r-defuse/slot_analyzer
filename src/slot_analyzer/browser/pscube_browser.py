from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Callable
from pathlib import Path

from playwright.async_api import BrowserContext as AsyncBrowserContext
from playwright.async_api import Page as AsyncPage
from playwright.async_api import async_playwright
from playwright.sync_api import BrowserContext, Playwright, sync_playwright

from slot_analyzer.config import ScrapingConfig
from slot_analyzer.pscube_client import build_pscube_urls


def _console_print(message: str) -> None:
    """Print safely on Windows cp932 consoles (Playwright errors may contain U+FFFD)."""
    try:
        print(message, flush=True)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(message.encode(enc, errors="replace").decode(enc, errors="replace"), flush=True)


def build_v06_url(pscube_uid: str, cd_dai: str) -> str:
    return (
        "https://www.pscube.jp/dedamajyoho-P-townDMMpachi/"
        f"{pscube_uid}/cgi-bin/nc-v06-001.php?cd_dai={cd_dai}"
    )


def _launch_kwargs(profile_dir: Path, headless: bool) -> dict:
    return {
        "user_data_dir": str(profile_dir),
        "headless": headless,
        "locale": "ja-JP",
        "viewport": {"width": 1280, "height": 900},
        "args": ["--disable-blink-features=AutomationControlled"],
    }


async def _launch_persistent_context(
    playwright,
    profile_dir: Path,
    headless: bool,
) -> AsyncBrowserContext:
    launch_kwargs = _launch_kwargs(profile_dir, headless)
    try:
        return await playwright.chromium.launch_persistent_context(
            channel="chrome",
            **launch_kwargs,
        )
    except Exception:
        return await playwright.chromium.launch_persistent_context(**launch_kwargs)


async def _fetch_m06_on_page(
    page: AsyncPage,
    *,
    pscube_uid: str,
    referer: str,
    cd_dai: str,
    interval_sec: float,
    last_request_at: dict[str, float | None],
    attempts: int = 3,
) -> dict:
    last_error: Exception | None = None
    for attempt in range(max(1, attempts)):
        last_at = last_request_at.get("value")
        if last_at is not None:
            remaining = interval_sec - (time.monotonic() - last_at)
            if remaining > 0:
                await asyncio.sleep(remaining)

        captured: dict = {}
        url = build_v06_url(pscube_uid, cd_dai)

        async def on_response(response) -> None:
            if "nc-m06-001.php" not in response.url or response.status != 200:
                return
            content_type = response.headers.get("content-type", "")
            if "json" not in content_type:
                return
            try:
                captured["payload"] = await response.json()
            except Exception:
                pass

        page.on("response", on_response)
        try:
            await page.goto(
                url, referer=referer, wait_until="domcontentloaded", timeout=120000
            )
            try:
                await page.wait_for_function(
                    "() => document.querySelector('#tblDAbv2 .inner')?.innerText?.trim().length > 0",
                    timeout=45000,
                )
            except Exception:
                await page.wait_for_timeout(5000)
            await page.wait_for_timeout(1500)
        except Exception as exc:
            last_error = exc
            page.remove_listener("response", on_response)
            await asyncio.sleep(1.5 * (attempt + 1))
            continue
        page.remove_listener("response", on_response)

        payload = captured.get("payload")
        last_request_at["value"] = time.monotonic()
        if payload:
            return payload
        last_error = RuntimeError(f"m06 payload not captured for cd_dai={cd_dai}")
        await asyncio.sleep(1.5 * (attempt + 1))

    if last_error is not None:
        raise last_error
    raise RuntimeError(f"m06 payload not captured for cd_dai={cd_dai}")


class PscubeBrowser:
    """P's Cube 台詳細ページ用 Playwright クライアント。"""

    def __init__(
        self,
        *,
        pscube_uid: str,
        referer: str,
        profile_dir: Path,
        config: ScrapingConfig,
        headless: bool = False,
    ) -> None:
        self._pscube_uid = pscube_uid
        self._referer = referer
        self._profile_dir = profile_dir
        self._config = config
        self._headless = headless
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._last_request_at: float | None = None

    def __enter__(self) -> PscubeBrowser:
        self._profile_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        launch_kwargs = _launch_kwargs(self._profile_dir, self._headless)
        last_error: Exception | None = None
        try:
            for attempt in range(4):
                # 共有プロファイルは channel=chrome 専用。
                # Playwright Chromium フォールバックは「別セッションで開いている」競合を起こしやすい。
                self._clear_profile_locks()
                try:
                    self._context = self._playwright.chromium.launch_persistent_context(
                        channel="chrome",
                        **launch_kwargs,
                    )
                    break
                except Exception as exc:
                    last_error = exc
                    _console_print(
                        f"Chrome launch failed (attempt {attempt + 1}/4): {exc}"
                    )
                    self._unlock_profile()
                    time.sleep(3 * (attempt + 1))
            else:
                if last_error is not None:
                    raise last_error
                raise RuntimeError("failed to launch Playwright context")
            self._warmup_context()
            return self
        except Exception:
            # __enter__ 失敗時は __exit__ が走らないので、ドライバを必ず止める。
            # 止めないと次の sync_playwright().start() が asyncio loop 判定で死ぬことがある。
            self._force_close()
            raise

    def _force_close(self) -> None:
        if self._context is not None:
            try:
                self._context.close()
            except Exception:
                pass
            self._context = None
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    def _clear_profile_locks(self) -> None:
        """Remove Chromium singleton lock files that block relaunch."""
        for name in ("lockfile", "SingletonLock", "SingletonCookie", "SingletonSocket"):
            path = self._profile_dir / name
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                pass

    def _unlock_profile(self) -> None:
        """Best-effort unlock when persistent context fails (TargetClosed / lock)."""
        self._clear_profile_locks()
        unlock = Path(__file__).resolve().parents[3] / "scripts" / "unlock_playwright_profile.py"
        if not unlock.exists():
            return
        try:
            import subprocess
            import sys

            subprocess.run(
                [sys.executable, str(unlock), "--profile", str(self._profile_dir)],
                check=False,
            )
        except Exception:
            pass

    def _warmup_context(self) -> None:
        assert self._context is not None
        page = self._context.pages[0] if self._context.pages else self._context.new_page()
        pscube_root = build_pscube_urls(self._pscube_uid)["root"]
        for url in (self._referer, pscube_root):
            page.goto(url, wait_until="domcontentloaded", timeout=120000)
            page.wait_for_timeout(3000)

    def __exit__(self, exc_type, exc, tb) -> None:
        self._force_close()

    def fetch_m06_payload(self, cd_dai: str) -> dict:
        self._wait()
        assert self._context is not None
        page = self._context.pages[0] if self._context.pages else self._context.new_page()
        captured: dict = {}
        url = build_v06_url(self._pscube_uid, cd_dai)

        def on_response(response) -> None:
            if "nc-m06-001.php" not in response.url or response.status != 200:
                return
            content_type = response.headers.get("content-type", "")
            if "json" not in content_type:
                return
            try:
                captured["payload"] = response.json()
            except Exception:
                pass

        page.on("response", on_response)
        page.goto(url, referer=self._referer, wait_until="domcontentloaded", timeout=120000)
        try:
            page.wait_for_function(
                "() => document.querySelector('#tblDAbv2 .inner')?.innerText?.trim().length > 0",
                timeout=45000,
            )
        except Exception:
            page.wait_for_timeout(5000)
        page.wait_for_timeout(1500)
        page.remove_listener("response", on_response)

        payload = captured.get("payload")
        if not payload:
            raise RuntimeError(f"m06 payload not captured for cd_dai={cd_dai}")
        self._last_request_at = time.monotonic()
        return payload

    def fetch_m06_payloads_parallel(
        self,
        table_numbers: list[str],
        *,
        workers: int = 3,
        on_payload: Callable[[str, dict], None] | None = None,
    ) -> list[tuple[str, dict]]:
        # 専用スレッドで asyncio.run し、メインスレッドに running loop を残さない。
        import concurrent.futures

        def _runner() -> list[tuple[str, dict]]:
            return asyncio.run(
                self._fetch_m06_payloads_parallel_async(
                    table_numbers,
                    workers=workers,
                    on_payload=on_payload,
                )
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(_runner).result()

    async def _fetch_m06_payloads_parallel_async(
        self,
        table_numbers: list[str],
        *,
        workers: int,
        on_payload: Callable[[str, dict], None] | None,
    ) -> list[tuple[str, dict]]:
        self._profile_dir.mkdir(parents=True, exist_ok=True)
        worker_count = max(1, workers)
        results: list[tuple[str, dict]] = []
        results_lock = asyncio.Lock()
        progress_lock = asyncio.Lock()
        completed = 0
        total = len(table_numbers)
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        for cd_dai in table_numbers:
            queue.put_nowait(cd_dai)
        for _ in range(worker_count):
            queue.put_nowait(None)

        async with async_playwright() as playwright:
            context = await _launch_persistent_context(
                playwright,
                self._profile_dir,
                self._headless,
            )
            warmup_page = context.pages[0] if context.pages else await context.new_page()
            pscube_root = build_pscube_urls(self._pscube_uid)["root"]
            for url in (self._referer, pscube_root):
                await warmup_page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=120000,
                )
                await warmup_page.wait_for_timeout(3000)
            pages = [await context.new_page() for _ in range(worker_count)]
            page_last_request = [{"value": None} for _ in range(worker_count)]
            failed_dais: list[str] = []

            async def worker(page_index: int, page: AsyncPage) -> None:
                nonlocal completed
                while True:
                    cd_dai = await queue.get()
                    if cd_dai is None:
                        queue.task_done()
                        return
                    try:
                        payload = await _fetch_m06_on_page(
                            page,
                            pscube_uid=self._pscube_uid,
                            referer=self._referer,
                            cd_dai=cd_dai,
                            interval_sec=self._config.request_interval_sec,
                            last_request_at=page_last_request[page_index],
                        )
                        async with results_lock:
                            results.append((cd_dai, payload))
                        if on_payload is not None:
                            on_payload(cd_dai, payload)
                        async with progress_lock:
                            completed += 1
                            _console_print(f"[{completed}/{total}] dai={cd_dai} fetched")
                    except Exception as exc:
                        async with results_lock:
                            failed_dais.append(cd_dai)
                        async with progress_lock:
                            completed += 1
                            _console_print(
                                f"[{completed}/{total}] dai={cd_dai} ERROR: {exc}"
                            )
                    finally:
                        queue.task_done()

            try:
                await asyncio.gather(
                    *(worker(index, page) for index, page in enumerate(pages))
                )
                # 失敗台の再キュー（1周だけ）
                if failed_dais:
                    _console_print(
                        f"requeue failed dai: {len(failed_dais)} "
                        f"({', '.join(failed_dais[:8])}{'...' if len(failed_dais) > 8 else ''})"
                    )
                    retry_list = list(failed_dais)
                    failed_dais.clear()
                    queue2: asyncio.Queue[str | None] = asyncio.Queue()
                    for cd_dai in retry_list:
                        queue2.put_nowait(cd_dai)
                    for _ in range(worker_count):
                        queue2.put_nowait(None)

                    async def retry_worker(page_index: int, page: AsyncPage) -> None:
                        while True:
                            cd_dai = await queue2.get()
                            if cd_dai is None:
                                queue2.task_done()
                                return
                            try:
                                payload = await _fetch_m06_on_page(
                                    page,
                                    pscube_uid=self._pscube_uid,
                                    referer=self._referer,
                                    cd_dai=cd_dai,
                                    interval_sec=self._config.request_interval_sec,
                                    last_request_at=page_last_request[page_index],
                                )
                                async with results_lock:
                                    results.append((cd_dai, payload))
                                if on_payload is not None:
                                    on_payload(cd_dai, payload)
                                _console_print(f"[retry] dai={cd_dai} fetched")
                            except Exception as exc:
                                async with results_lock:
                                    failed_dais.append(cd_dai)
                                _console_print(f"[retry] dai={cd_dai} ERROR: {exc}")
                            finally:
                                queue2.task_done()

                    await asyncio.gather(
                        *(
                            retry_worker(index, page)
                            for index, page in enumerate(pages)
                        )
                    )
                    if failed_dais:
                        _console_print(
                            f"still failed after retry: {len(failed_dais)}"
                        )
            finally:
                await context.close()

        return results

    def _wait(self) -> None:
        if self._last_request_at is None:
            return
        elapsed = time.monotonic() - self._last_request_at
        remaining = self._config.request_interval_sec - elapsed
        if remaining > 0:
            time.sleep(remaining)
