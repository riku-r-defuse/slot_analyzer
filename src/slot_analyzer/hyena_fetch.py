"""ハイエナ監視向け: ゴッド台一覧→詳細取得→SQLite保存."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from slot_analyzer.config import AppConfig, ShopConfig
from slot_analyzer.hyena_cache import load_cached_details, load_cached_god_by_kisyu
from slot_analyzer.hyena_incremental import (
    DETAIL_LIVE_CAP,
    DaiListView,
    apply_detail_live_cap,
    load_list_snapshot,
    plan_detail_fetches,
    preserve_idle_notify_stamps,
    save_list_snapshot,
    update_snapshot_after_poll,
)
from slot_analyzer.hyena_rules import load_hyena_rules
from slot_analyzer.parsers.ptown_detail_parser import MachineDetailRecord
from slot_analyzer.parsers.ptown_parser import MachineDailyRecord, MachineModel
from slot_analyzer.scrapers.papimo import PapimoScraper
from slot_analyzer.scrapers.ptown import PtownScraper
from slot_analyzer.scrapers.ptown_detail import PtownDetailScraper
from slot_analyzer.storage.sqlite_store import SqliteStore

LIST_SKIP_BELOW_G = 60
_PAPIMO_WARMED: set[str] = set()


@dataclass
class ShopDetailsResult:
    """一覧+詳細取得の結果（ライブ間引き情報付き）."""

    details: dict[str, MachineDetailRecord] = field(default_factory=dict)
    business_date: date | None = None
    live_fetched: int = 0
    cache_reused: int = 0
    idle_candidates: list[DaiListView] = field(default_factory=list)
    idle_instant: list[DaiListView] = field(default_factory=list)
    idle_early: list[DaiListView] = field(default_factory=list)
    idle_strong: list[DaiListView] = field(default_factory=list)
    fetch_reasons: dict[str, str] = field(default_factory=dict)


def _warm_papimo_cookies(store_code: str, client) -> None:
    """PAPIMO WAF向けに Playwright profile の Cookie を注入."""
    if store_code in _PAPIMO_WARMED:
        return
    from slot_analyzer.browser_profiles import playwright_profile_dir
    from playwright.sync_api import sync_playwright

    profile = playwright_profile_dir()
    url = f"https://papimo.jp/h/{store_code}/hit/top/"
    print(f"[papimo warm] {url}", flush=True)
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(profile),
            channel="chrome",
            headless=False,
            locale="ja-JP",
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        try:
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=180_000)
            page.wait_for_timeout(3000)
            cookies = context.cookies("https://papimo.jp")
        finally:
            context.close()
    for cookie in cookies:
        client._session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=cookie.get("domain") or ".papimo.jp",
            path=cookie.get("path") or "/",
        )
    _PAPIMO_WARMED.add(store_code)
    print(f"[papimo warm] injected {len(cookies)} cookies", flush=True)


def _normalize_machine_text(text: str) -> str:
    """半角カナなどを揃えて名前マッチする（F-1の LﾓﾝｷｰﾀｰﾝV 等対策）."""
    import unicodedata

    return unicodedata.normalize("NFKC", text or "")


def _is_target_machine(name: str, patterns: list[str]) -> bool:
    norm = _normalize_machine_text(name)
    return any(_normalize_machine_text(p) in norm for p in patterns if p)


def _collect_patterns(machine_key: str | None = None) -> list[str]:
    cfg = load_hyena_rules()
    machines: dict = cfg.get("machines") or {}
    if machine_key:
        machine_cfg = machines.get(machine_key) or {}
        return sorted(machine_cfg.get("match_name_any") or [])
    patterns: set[str] = set()
    for machine_cfg in machines.values():
        patterns.update(machine_cfg.get("match_name_any") or [])
    return sorted(patterns)


def machine_cd_kisyu(machine_key: str) -> str | None:
    cfg = load_hyena_rules()
    machine_cfg = (cfg.get("machines") or {}).get(machine_key) or {}
    cd = machine_cfg.get("cd_kisyu")
    return str(cd) if cd else None


def machine_cd_kisyu_list(machine_key: str) -> list[str]:
    cfg = load_hyena_rules()
    machine_cfg = (cfg.get("machines") or {}).get(machine_key) or {}
    codes: list[str] = []
    for raw in machine_cfg.get("cd_kisyu_any") or []:
        text = str(raw).strip()
        if text and text not in codes:
            codes.append(text)
    primary = machine_cfg.get("cd_kisyu")
    if primary:
        text = str(primary).strip()
        if text and text not in codes:
            codes.insert(0, text)
    return codes


def resolve_machine_key(
    *,
    cd_kisyu: str | None = None,
    machine_name: str | None = None,
) -> str | None:
    """cd_kisyu / 機種名から hyena machine_key を逆引き."""
    cfg = load_hyena_rules()
    name = machine_name or ""
    code = str(cd_kisyu).strip() if cd_kisyu else ""
    for mk, machine_cfg in (cfg.get("machines") or {}).items():
        codes = set(str(c) for c in (machine_cfg.get("cd_kisyu_any") or []))
        primary = machine_cfg.get("cd_kisyu")
        if primary:
            codes.add(str(primary))
        if code and code in codes:
            return mk
        patterns = machine_cfg.get("match_name_any") or []
        if name and any(p in name for p in patterns):
            return mk
    return None


def god_cd_kisyu() -> str | None:
    return machine_cd_kisyu("million_god_kiseki")


def latest_detail_by_dai(
    records: list[MachineDetailRecord],
    *,
    prefer_date: date | None = None,
) -> dict[str, MachineDetailRecord]:
    """台番ごとに評価用レコードを1件選ぶ（prefer_date があればその日を優先）."""
    by_dai: dict[str, list[MachineDetailRecord]] = {}
    for row in records:
        by_dai.setdefault(str(row.cd_dai), []).append(row)

    latest: dict[str, MachineDetailRecord] = {}
    for dai, rows in by_dai.items():
        if prefer_date is not None:
            exact = [r for r in rows if r.business_date == prefer_date]
            if exact:
                latest[dai] = exact[0]
                continue
        latest[dai] = max(rows, key=lambda r: r.business_date)
    return latest


def _should_fetch_detail(estimated_total_g: int | None) -> bool:
    if estimated_total_g is None:
        return True
    return estimated_total_g >= LIST_SKIP_BELOW_G


def _matches_target_row(
    row: MachineDailyRecord,
    *,
    patterns: list[str],
    cd_kisyu: str | None = None,
    cd_kisyu_list: list[str] | None = None,
) -> bool:
    codes = [str(c) for c in (cd_kisyu_list or []) if c]
    if cd_kisyu and str(cd_kisyu) not in codes:
        codes.append(str(cd_kisyu))
    if codes and str(row.cd_kisyu) in codes:
        return True
    return _is_target_machine(row.machine_name, patterns)


def _model_matches_machine_key(model: MachineModel, machine_key: str) -> bool:
    patterns = _collect_patterns(machine_key)
    codes = machine_cd_kisyu_list(machine_key)
    model_id = str(model.cd_kisyu)
    if codes and model_id in codes:
        return True
    return _is_target_machine(model.machine_name, patterns)


def filter_models_for_machines(
    models: list[MachineModel],
    machine_keys: list[str],
) -> list[MachineModel]:
    """監視機種だけ残す（cd_kisyu または名前パターン）。一覧高速化用."""
    keys = list(dict.fromkeys(machine_keys))
    if not keys:
        return []
    out: list[MachineModel] = []
    seen: set[str] = set()
    for model in models:
        model_id = str(model.cd_kisyu)
        if model_id in seen:
            continue
        if any(_model_matches_machine_key(model, mk) for mk in keys):
            out.append(model)
            seen.add(model_id)
    return out


def _collect_target_dai(
    records: list[MachineDailyRecord],
    *,
    machine_key: str,
    latest_date: date,
) -> tuple[list[str], int]:
    return _collect_target_dai_multi(
        records,
        machine_keys=[machine_key],
        latest_date=latest_date,
    )


def _match_machine_key_for_row(
    row: MachineDailyRecord,
    machine_keys: list[str],
) -> str | None:
    for machine_key in machine_keys:
        patterns = _collect_patterns(machine_key)
        codes = machine_cd_kisyu_list(machine_key)
        if _matches_target_row(row, patterns=patterns, cd_kisyu_list=codes):
            return machine_key
    return None


def _collect_target_views_multi(
    records: list[MachineDailyRecord],
    *,
    machine_keys: list[str],
    latest_date: date,
) -> tuple[list[DaiListView], int]:
    views: list[DaiListView] = []
    seen: set[str] = set()
    skipped_low_g = 0
    for row in records:
        if row.business_date != latest_date:
            continue
        machine_key = _match_machine_key_for_row(row, machine_keys)
        if machine_key is None:
            continue
        if not _should_fetch_detail(row.estimated_total_g):
            skipped_low_g += 1
            continue
        dai = str(row.cd_dai)
        if dai in seen:
            continue
        seen.add(dai)
        views.append(
            DaiListView(
                cd_dai=dai,
                machine_name=row.machine_name,
                estimated_total_g=row.estimated_total_g,
                machine_key=machine_key,
            )
        )
    return views, skipped_low_g


def _collect_target_dai_multi(
    records: list[MachineDailyRecord],
    *,
    machine_keys: list[str],
    latest_date: date,
) -> tuple[list[str], int]:
    views, skipped_low_g = _collect_target_views_multi(
        records,
        machine_keys=machine_keys,
        latest_date=latest_date,
    )
    return [v.cd_dai for v in views], skipped_low_g


def _merge_cached_for_dais(
    details: dict[str, MachineDetailRecord],
    *,
    shop_key: str,
    dais: list[str],
    latest_date: date,
    cached: dict[str, MachineDetailRecord] | None = None,
) -> int:
    """不足台をキャッシュで埋める。追加件数を返す."""
    missing = [d for d in dais if d not in details]
    if not missing:
        return 0
    pool = cached if cached is not None else load_cached_details(shop_key, missing, latest_date)
    added = 0
    for dai in missing:
        rec = pool.get(dai)
        if rec is not None:
            details[dai] = rec
            added += 1
    return added


def _apply_incremental_plan(
    *,
    shop_key: str,
    views: list[DaiListView],
    latest_date: date,
    incremental: bool,
    detail_live_cap: int = DETAIL_LIVE_CAP,
) -> tuple[
    list[str],
    list[str],
    list[DaiListView],
    list[DaiListView],
    list[DaiListView],
    list[DaiListView],
    dict[str, str],
    dict[str, MachineDetailRecord],
    int,
]:
    """ライブ / 再利用 / instant / early / strong / 全idle / 理由 / キャッシュ / 延期数."""
    target_dai = [v.cd_dai for v in views]
    cached = load_cached_details(shop_key, target_dai, latest_date) if target_dai else {}
    if not incremental:
        live_dai = list(target_dai)
        reasons = {d: "full" for d in target_dai}
        live_dai, reuse_dai, reasons, deferred = apply_detail_live_cap(
            live_dai,
            [],
            reasons,
            cached_dai=set(cached),
            cap=detail_live_cap,
        )
        return live_dai, reuse_dai, [], [], [], [], reasons, cached, deferred

    snapshot = load_list_snapshot(shop_key, latest_date)
    cached_final = {
        dai: (cached[dai].final_game if dai in cached else None) for dai in target_dai
    }
    plan = plan_detail_fetches(
        views,
        snapshot=snapshot,
        cached_final_game=cached_final,
    )
    live_dai: list[str] = []
    reuse_dai: list[str] = []
    reasons = dict(plan.reasons)
    for dai in plan.live_dai:
        live_dai.append(dai)
    for dai in plan.reuse_dai:
        if dai in cached:
            reuse_dai.append(dai)
        else:
            live_dai.append(dai)
            reasons[dai] = "no_cache"

    live_dai, reuse_dai, reasons, deferred = apply_detail_live_cap(
        live_dai,
        reuse_dai,
        reasons,
        cached_dai=set(cached),
        cap=detail_live_cap,
    )
    return (
        live_dai,
        reuse_dai,
        list(plan.idle_instant),
        list(plan.idle_early),
        list(plan.idle_strong),
        list(plan.idle_candidates),
        reasons,
        cached,
        deferred,
    )


def _persist_list_snapshot(
    *,
    shop_key: str,
    latest_date: date,
    views: list[DaiListView],
    live_dai: list[str],
    incremental: bool,
) -> None:
    if not incremental or not views:
        return
    snapshot = load_list_snapshot(shop_key, latest_date)
    dais = update_snapshot_after_poll(
        snapshot,
        views,
        fetched_live=set(live_dai),
    )
    prev = snapshot.get("dais") or {}
    for dai, entry in dais.items():
        old = prev.get(dai) if isinstance(prev.get(dai), dict) else {}
        preserve_idle_notify_stamps(old, entry)
    save_list_snapshot(shop_key, latest_date, dais=dais)


def _fetch_ptown_details(
    config: AppConfig,
    shop: ShopConfig,
    *,
    machine_key: str,
    headless: bool,
    workers: int,
    save_sqlite: bool,
) -> dict[str, MachineDetailRecord]:
    list_scraper = PtownScraper(config, shop)
    models = list_scraper.fetch_machine_models()
    target_models = filter_models_for_machines(models, [machine_key])
    print(
        f"list models: {len(target_models)}/{len(models)} matched [{machine_key}]",
        flush=True,
    )
    records = list_scraper.fetch_machine_daily_records(
        models=target_models, day_offsets=(0,)
    )
    if not records:
        return {}

    latest_date = max(r.business_date for r in records)
    target_dai, skipped_low_g = _collect_target_dai(
        records,
        machine_key=machine_key,
        latest_date=latest_date,
    )
    if skipped_low_g:
        print(f"skipped low-G list rows: {skipped_low_g}", flush=True)
    if not target_dai:
        return {}

    print(f"fetching detail for {len(target_dai)} machines [{machine_key}]", flush=True)
    detail_scraper = PtownDetailScraper(
        config,
        shop,
        headless=headless,
        workers=workers,
    )
    detail_records = detail_scraper.fetch_detail_records(table_numbers=target_dai)

    if detail_records and save_sqlite:
        store = SqliteStore(config.storage.sqlite_path)
        saved = store.save_detail_records(detail_records)
        proxy_days = sum(1 for r in detail_records if r.prev_at_payout_proxy)
        print(
            f"sqlite: saved {saved} day-rows (hist proxy on {proxy_days} rows)",
            flush=True,
        )

    details = latest_detail_by_dai(detail_records, prefer_date=latest_date)
    if len(details) < len(target_dai):
        missing = [d for d in target_dai if d not in details]
        cached = load_cached_details(shop.key, missing, latest_date)
        if cached:
            print(
                f"sqlite fallback: +{len(cached)} machines (live missed {len(missing)})",
                flush=True,
            )
            details.update(cached)
    return details


def _fetch_papimo_details(
    config: AppConfig,
    shop: ShopConfig,
    *,
    machine_key: str,
    save_sqlite: bool,
) -> dict[str, MachineDetailRecord]:
    scraper = PapimoScraper(config, shop)
    if shop.papimo is not None:
        _warm_papimo_cookies(shop.papimo.store_code, scraper._client)
    models = scraper.fetch_machine_models()
    target_models = filter_models_for_machines(models, [machine_key])
    if not target_models:
        return {}

    records = scraper.fetch_machine_daily_records(models=target_models, day_offsets=(0,))
    if not records:
        return {}

    latest_date = max(r.business_date for r in records)
    target_dai, skipped_low_g = _collect_target_dai(
        records,
        machine_key=machine_key,
        latest_date=latest_date,
    )
    if skipped_low_g:
        print(f"skipped low-G list rows: {skipped_low_g}", flush=True)
    if not target_dai:
        return {}

    print(
        f"[papimo] fetching detail for {len(target_dai)} machines [{machine_key}]",
        flush=True,
    )
    detail_records = scraper.fetch_detail_records(table_numbers=target_dai, day_offsets=(0,))

    if detail_records and save_sqlite:
        store = SqliteStore(config.storage.sqlite_path)
        saved = store.save_detail_records(detail_records)
        print(f"sqlite: saved {saved} day-rows (papimo)", flush=True)

    details = latest_detail_by_dai(detail_records, prefer_date=latest_date)
    if len(details) < len(target_dai):
        missing = [d for d in target_dai if d not in details]
        cached = load_cached_details(shop.key, missing, latest_date)
        if cached:
            print(
                f"sqlite fallback: +{len(cached)} machines (live missed {len(missing)})",
                flush=True,
            )
            details.update(cached)
    return details


def fetch_god_machine_details(
    config: AppConfig,
    shop: ShopConfig,
    *,
    machine_key: str = "million_god_kiseki",
    headless: bool = False,
    workers: int = 1,
    cache_only: bool = False,
    save_sqlite: bool = True,
) -> dict[str, MachineDetailRecord]:
    if cache_only:
        codes = machine_cd_kisyu_list(machine_key)
        if not codes:
            return {}
        preferred = date.today()
        cached, resolved = load_cached_god_by_kisyu(shop.key, codes, preferred)
        if resolved != preferred:
            print(
                f"cache-only: SQLite date {resolved} "
                f"(no complete rows for {preferred})",
                flush=True,
            )
        proxy_count = sum(1 for r in cached.values() if r.prev_at_payout_proxy)
        print(
            f"cache-only [{machine_key}]: loaded {len(cached)} machines from SQLite "
            f"(hist proxy on {proxy_count})",
            flush=True,
        )
        if not proxy_count and cached:
            print(
                "cache-only: hist proxy missing - run headed detail fetch once",
                flush=True,
            )
        return cached

    backend = shop.machine_data_backend
    if backend == "papimo":
        return _fetch_papimo_details(
            config,
            shop,
            machine_key=machine_key,
            save_sqlite=save_sqlite,
        )
    if backend != "ptown":
        print(f"unsupported backend for hyena fetch: {backend}", flush=True)
        return {}

    return _fetch_ptown_details(
        config,
        shop,
        machine_key=machine_key,
        headless=headless,
        workers=workers,
        save_sqlite=save_sqlite,
    )


def fetch_shop_details_for_machines(
    config: AppConfig,
    shop: ShopConfig,
    machine_keys: list[str],
    *,
    headless: bool = False,
    workers: int = 1,
    cache_only: bool = False,
    save_sqlite: bool = True,
    incremental: bool = True,
) -> ShopDetailsResult:
    """店1回の一覧+詳細取得で、複数機種分の詳細をまとめて返す."""
    keys = list(dict.fromkeys(machine_keys))
    if not keys:
        return ShopDetailsResult()

    if cache_only:
        merged: dict[str, MachineDetailRecord] = {}
        preferred = date.today()
        resolved: date | None = None
        for machine_key in keys:
            codes = machine_cd_kisyu_list(machine_key)
            if not codes:
                continue
            cached, biz = load_cached_god_by_kisyu(shop.key, codes, preferred)
            if biz and (resolved is None or biz > resolved):
                resolved = biz
            merged.update(cached)
        if resolved and resolved != preferred:
            print(
                f"cache-only: SQLite date {resolved} "
                f"(no complete rows for {preferred})",
                flush=True,
            )
        print(
            f"cache-only [batch {len(keys)} machines]: loaded {len(merged)} from SQLite",
            flush=True,
        )
        return ShopDetailsResult(
            details=merged,
            business_date=resolved or (next(iter(merged.values())).business_date if merged else None),
            live_fetched=0,
            cache_reused=len(merged),
        )

    backend = shop.machine_data_backend
    if backend == "papimo":
        return _fetch_papimo_details_multi(
            config,
            shop,
            machine_keys=keys,
            save_sqlite=save_sqlite,
            incremental=incremental,
        )
    if backend != "ptown":
        print(f"unsupported backend for hyena fetch: {backend}", flush=True)
        return ShopDetailsResult()

    return _fetch_ptown_details_multi(
        config,
        shop,
        machine_keys=keys,
        headless=headless,
        workers=workers,
        save_sqlite=save_sqlite,
        incremental=incremental,
    )


def _fetch_ptown_details_multi(
    config: AppConfig,
    shop: ShopConfig,
    *,
    machine_keys: list[str],
    headless: bool,
    workers: int,
    save_sqlite: bool,
    incremental: bool = True,
) -> ShopDetailsResult:
    list_scraper = PtownScraper(config, shop)
    models = list_scraper.fetch_machine_models()
    target_models = filter_models_for_machines(models, machine_keys)
    print(
        f"list models: {len(target_models)}/{len(models)} matched "
        f"[batch {len(machine_keys)} types]",
        flush=True,
    )
    if not target_models:
        return ShopDetailsResult()
    records = list_scraper.fetch_machine_daily_records(
        models=target_models, day_offsets=(0,)
    )
    if not records:
        return ShopDetailsResult()

    latest_date = max(r.business_date for r in records)
    views, skipped_low_g = _collect_target_views_multi(
        records,
        machine_keys=machine_keys,
        latest_date=latest_date,
    )
    if skipped_low_g:
        print(f"skipped low-G list rows: {skipped_low_g}", flush=True)
    if not views:
        return ShopDetailsResult(business_date=latest_date)

    live_dai, reuse_dai, idle_instant, idle_early, idle_strong, idle, reasons, cached, deferred = (
        _apply_incremental_plan(
            shop_key=shop.key,
            views=views,
            latest_date=latest_date,
            incremental=incremental,
        )
    )
    defer_part = f" deferred={deferred}" if deferred else ""
    print(
        f"fetching detail live={len(live_dai)} cache={len(reuse_dai)}"
        f"{defer_part} (targets={len(views)} cap={DETAIL_LIVE_CAP}) "
        f"[batch {len(machine_keys)} types]",
        flush=True,
    )

    detail_records: list[MachineDetailRecord] = []
    if live_dai:
        detail_scraper = PtownDetailScraper(
            config,
            shop,
            headless=headless,
            workers=workers,
        )
        detail_records = detail_scraper.fetch_detail_records(table_numbers=live_dai)

        if detail_records and save_sqlite:
            store = SqliteStore(config.storage.sqlite_path)
            saved = store.save_detail_records(detail_records)
            proxy_days = sum(1 for r in detail_records if r.prev_at_payout_proxy)
            print(
                f"sqlite: saved {saved} day-rows (hist proxy on {proxy_days} rows)",
                flush=True,
            )

    details = latest_detail_by_dai(detail_records, prefer_date=latest_date)
    reused = 0
    for dai in reuse_dai:
        if dai not in details and dai in cached:
            details[dai] = cached[dai]
            reused += 1
    missed_live = _merge_cached_for_dais(
        details,
        shop_key=shop.key,
        dais=live_dai,
        latest_date=latest_date,
        cached=cached,
    )
    if missed_live:
        print(
            f"sqlite fallback: +{missed_live} machines (live miss)",
            flush=True,
        )

    _persist_list_snapshot(
        shop_key=shop.key,
        latest_date=latest_date,
        views=views,
        live_dai=live_dai,
        incremental=incremental,
    )
    return ShopDetailsResult(
        details=details,
        business_date=latest_date,
        live_fetched=len(live_dai),
        cache_reused=reused,
        idle_candidates=idle,
        idle_instant=idle_instant,
        idle_early=idle_early,
        idle_strong=idle_strong,
        fetch_reasons=reasons,
    )


def _fetch_papimo_details_multi(
    config: AppConfig,
    shop: ShopConfig,
    *,
    machine_keys: list[str],
    save_sqlite: bool,
    incremental: bool = True,
) -> ShopDetailsResult:
    scraper = PapimoScraper(config, shop)
    if shop.papimo is not None:
        _warm_papimo_cookies(shop.papimo.store_code, scraper._client)
    models = scraper.fetch_machine_models()
    target_models = filter_models_for_machines(models, machine_keys)
    print(
        f"[papimo] list models: {len(target_models)}/{len(models)} matched "
        f"[batch {len(machine_keys)} types]",
        flush=True,
    )
    if not target_models:
        return ShopDetailsResult()

    records = scraper.fetch_machine_daily_records(models=target_models, day_offsets=(0,))
    if not records:
        return ShopDetailsResult()

    latest_date = max(r.business_date for r in records)
    views, skipped_low_g = _collect_target_views_multi(
        records,
        machine_keys=machine_keys,
        latest_date=latest_date,
    )
    if skipped_low_g:
        print(f"skipped low-G list rows: {skipped_low_g}", flush=True)
    if not views:
        return ShopDetailsResult(business_date=latest_date)

    live_dai, reuse_dai, idle_instant, idle_early, idle_strong, idle, reasons, cached, deferred = (
        _apply_incremental_plan(
            shop_key=shop.key,
            views=views,
            latest_date=latest_date,
            incremental=incremental,
        )
    )
    defer_part = f" deferred={deferred}" if deferred else ""
    print(
        f"[papimo] fetching detail live={len(live_dai)} cache={len(reuse_dai)}"
        f"{defer_part} (targets={len(views)} cap={DETAIL_LIVE_CAP}) "
        f"[batch {len(machine_keys)} types]",
        flush=True,
    )

    detail_records: list[MachineDetailRecord] = []
    if live_dai:
        detail_records = scraper.fetch_detail_records(
            table_numbers=live_dai, day_offsets=(0,)
        )
        if detail_records and save_sqlite:
            store = SqliteStore(config.storage.sqlite_path)
            saved = store.save_detail_records(detail_records)
            print(f"sqlite: saved {saved} day-rows (papimo)", flush=True)

    details = latest_detail_by_dai(detail_records, prefer_date=latest_date)
    reused = 0
    for dai in reuse_dai:
        if dai not in details and dai in cached:
            details[dai] = cached[dai]
            reused += 1
    missed_live = _merge_cached_for_dais(
        details,
        shop_key=shop.key,
        dais=live_dai,
        latest_date=latest_date,
        cached=cached,
    )
    if missed_live:
        print(
            f"sqlite fallback: +{missed_live} machines (live miss)",
            flush=True,
        )

    _persist_list_snapshot(
        shop_key=shop.key,
        latest_date=latest_date,
        views=views,
        live_dai=live_dai,
        incremental=incremental,
    )
    return ShopDetailsResult(
        details=details,
        business_date=latest_date,
        live_fetched=len(live_dai),
        cache_reused=reused,
        idle_candidates=idle,
        idle_instant=idle_instant,
        idle_early=idle_early,
        idle_strong=idle_strong,
        fetch_reasons=reasons,
    )