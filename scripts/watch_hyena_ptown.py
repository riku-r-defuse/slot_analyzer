#!/usr/bin/env python3
"""5分おき: 一覧 → 候補機種の詳細 → ハイエナルール判定 → Discord."""
from __future__ import annotations

import argparse
import atexit
import os
import sys
import time
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

os.environ["SLOT_ANALYZER_BROWSER_ROLE"] = "hyena"
from slot_analyzer.browser_profiles import isolate_hyena_from_daily_cdp

isolate_hyena_from_daily_cdp()

_WATCH_LOCK_FH = None


def _acquire_single_instance_lock() -> bool:
    """同一マシンで watch を1本に制限（Chrome profile 競合防止）。"""
    global _WATCH_LOCK_FH
    lock_path = PROJECT_ROOT / "data" / "hyena" / "watch.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+", encoding="utf-8")
    try:
        if sys.platform == "win32":
            import msvcrt

            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                fh.close()
                return False
        else:
            import fcntl

            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                fh.close()
                return False
    except Exception:
        fh.close()
        return False

    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    _WATCH_LOCK_FH = fh

    def _release() -> None:
        global _WATCH_LOCK_FH
        if _WATCH_LOCK_FH is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                _WATCH_LOCK_FH.seek(0)
                msvcrt.locking(_WATCH_LOCK_FH.fileno(), msvcrt.LK_UNLCK, 1)
            _WATCH_LOCK_FH.close()
        except Exception:
            pass
        _WATCH_LOCK_FH = None

    atexit.register(_release)
    return True

from slot_analyzer.config import ShopConfig, load_config
from slot_analyzer.discord_notify import load_webhook_url, send_discord_message
from slot_analyzer.hyena_eval import (
    MachineContext,
    evaluate_high_ev_approaches,
    evaluate_machine,
    format_hyena_message,
    priority_rank,
)
from slot_analyzer.hyena_fetch import fetch_shop_details_for_machines
from slot_analyzer.hyena_incremental import (
    APPROACH_WINDOW_G,
    APPROACH_WINDOW_WIDE_G,
    HOT_POLL_TARGET_SECONDS,
    IDLE_EARLY_MINUTES,
    IDLE_INSTANT_MINUTES,
    IDLE_STRONG_MINUTES,
    format_approach_message,
    format_idle_message,
    idle_notify_cooldown_ok,
    load_list_snapshot,
    mark_idle_notified,
    save_list_snapshot,
)
from slot_analyzer.hyena_payout_display import (
    hit_display_sort_key,
    is_actionable_hyena_hit,
    DEFAULT_MIN_PAYOUT,
)
from slot_analyzer.hyena_now_board import save_now_board
from slot_analyzer.hyena_pending import register_hits_as_pending
from slot_analyzer.hyena_reset import detect_is_reset_for_notify, resolve_reset_for_notify
from slot_analyzer.hyena_rules import cooldown_minutes, load_hyena_rules
from slot_analyzer.hyena_state import (
    hit_notify_snapshot,
    load_notified_at,
    load_notified_keys,
    load_notified_snapshot,
    save_notified_keys,
    should_skip_notify,
    update_day_peak_diffs,
    update_day_trough_diffs,
)

IDLE_INSTANT_CHANNEL = "hyena_idle"
IDLE_EARLY_CHANNEL = "hyena_idle"
IDLE_STRONG_CHANNEL = "hyena_idle_long"
APPROACH_COOLDOWN_MINUTES = 20
IDLE_INSTANT_COOLDOWN_MINUTES = 8
IDLE_EARLY_COOLDOWN_MINUTES = 10
IDLE_STRONG_COOLDOWN_MINUTES = 10
# 即空席のあと早め通知を抑える
IDLE_EARLY_AFTER_INSTANT_SKIP_MINUTES = 20

DEFAULT_MACHINES = (
    "million_god_kiseki",
    "hokuto_tenseisyo2",
    "sao2_online2",
    "karakuri_circus2",
    "tokyo_ghoul",
    "gundam_unicorn_kakusei_drive",
    "kabaneri_kaimon",
    "sengoku_otome5",
    "shinuchi_yoshimune",
    "koukaku_shell",
    "kaguya_love_war",
    "tokyo_revengers",
    "monkey_turn_v",
    "enen_fireforce2",
    "biohazard_re3",
    "nangoku_sp",
    "okidoki_gold",
    "okidoki_duo",
    "monhan_rise",
    "bigdream",
    "takt_op_destiny",
    "azur_lane",
    "toaru_index2",
    "tondemo_skill",
    "street_fighter6",
    "sengoku_collection6",
    "yabachiba",
    "god_eater_resurrection",
    "monogatari",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ハイエナ候補を5分おきにDiscord通知")
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument(
        "--machine",
        default=None,
        help="単一機種キー（--machines より優先度低）",
    )
    parser.add_argument(
        "--machines",
        default=None,
        help=(
            "カンマ区切り機種キー "
            f"（省略時: {','.join(DEFAULT_MACHINES)}）"
        ),
    )
    parser.add_argument(
        "--channel",
        default=None,
        help="Discord チャンネル（省略時: hyena）",
    )
    parser.add_argument(
        "--all-shops",
        action="store_true",
        help="meta.shops_priority の P-town 対応店を順に監視",
    )
    parser.add_argument(
        "--shops",
        default=None,
        help="監視店をカンマ区切りで明示（--all-shops / --shop より優先）",
    )
    parser.add_argument(
        "--exclude-shops",
        default=None,
        help="除外する店キーをカンマ区切り（例: super_dome_shinhorikawa）",
    )
    parser.add_argument("--interval-minutes", type=float, default=0.5)
    parser.add_argument(
        "--min-payout",
        type=float,
        default=DEFAULT_MIN_PAYOUT,
        help=f"本通知の機械割しきい値（既定 {DEFAULT_MIN_PAYOUT:g}%。【S】のみ104%〜）",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="詳細取得並列数（F-1単店なら4推奨）",
    )
    parser.add_argument("--start", default=None, help="開始 HH:MM")
    parser.add_argument("--end", default="21:00", help="終了 HH:MM")
    parser.add_argument(
        "--headless",
        action="store_true",
        help="ヘッドレス（Cloudflareで失敗しやすい）",
    )
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="SQLiteキャッシュのみ（ブラウザ不使用）",
    )
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--test-discord", action="store_true")
    parser.add_argument(
        "--min-priority",
        choices=("high", "medium", "low"),
        default="medium",
        help="この優先度以上だけ通知",
    )
    parser.add_argument(
        "--no-persist",
        action="store_true",
        help="通知済みキーの日次永続化を無効化",
    )
    parser.add_argument(
        "--no-notify",
        action="store_true",
        help="Discord 通知を送らない（取得・判定のみ）",
    )
    parser.add_argument(
        "--no-save-sqlite",
        action="store_true",
        help="詳細取得結果を SQLite に保存しない",
    )
    parser.add_argument(
        "--full-detail",
        action="store_true",
        help="間引きせず全候補台の詳細を毎回取得",
    )
    parser.add_argument(
        "--no-idle-notify",
        action="store_true",
        help="停止台（空台候補）の Discord 通知を送らない",
    )
    parser.add_argument(
        "--no-approach-notify",
        action="store_true",
        help="稼働中の接近通知を送らない（既定は機械割108%以上のみ接近通知）",
    )
    return parser


def _today_at(hhmm: str) -> datetime:
    hour_s, minute_s = hhmm.strip().split(":")
    now = datetime.now()
    return now.replace(hour=int(hour_s), minute=int(minute_s), second=0, microsecond=0)


def _wait_until(target: datetime) -> None:
    while datetime.now() < target:
        remaining = (target - datetime.now()).total_seconds()
        time.sleep(min(60.0, remaining))


def _shop_has_machine_data(shop: ShopConfig) -> bool:
    return shop.machine_data_backend in {"ptown", "papimo"}


def _shops_from_articles_notes(filename: str) -> list[str]:
    articles_path = PROJECT_ROOT / "config" / "hyena" / filename
    if not articles_path.exists():
        return []
    import yaml

    articles_cfg = yaml.safe_load(articles_path.read_text(encoding="utf-8")) or {}
    return list((articles_cfg.get("notes") or {}).get("shops_with_data") or [])


def _priority_shops(config, *, machine_key: str | None = None) -> list[str]:
    cfg = load_hyena_rules()
    keys = list((cfg.get("meta") or {}).get("shops_priority") or [])
    if machine_key == "sao2_online2":
        keys = list(dict.fromkeys([*_shops_from_articles_notes("articles_sao2.yaml"), *keys]))
    if machine_key == "karakuri_circus2":
        # 新堀川は未設置。アミューズ／オメガ／キング優先
        keys = list(
            dict.fromkeys([*_shops_from_articles_notes("articles_karakuri.yaml"), *keys])
        )
    eligible: list[str] = []
    for key in keys:
        shop = config.shops.get(key)
        if shop is None:
            continue
        if not _shop_has_machine_data(shop):
            continue
        eligible.append(key)
    return eligible


def _evaluate_shop(
    shop: ShopConfig,
    details: dict[str, object],
    *,
    machine_key: str,
    min_payout: float = DEFAULT_MIN_PAYOUT,
) -> tuple[list, list]:
    hits = []
    approaches = []
    biz: date | None = None
    if details:
        first = next(iter(details.values()))
        biz = first.business_date  # type: ignore[attr-defined]
    peaks: dict[str, int] = {}
    troughs: dict[str, int] = {}
    if biz is not None:
        observed = {
            str(dai): getattr(record, "diff_coins", None)
            for dai, record in details.items()
        }
        peaks = update_day_peak_diffs(shop.key, biz, observed)
        troughs = update_day_trough_diffs(shop.key, biz, observed)
    for dai, record in details.items():
        record_biz: date = record.business_date  # type: ignore[attr-defined]
        peak = peaks.get(str(dai))
        if peak is None and getattr(record, "diff_coins", None) is not None:
            peak = int(record.diff_coins)  # type: ignore[arg-type]
        trough = troughs.get(str(dai))
        if trough is None and getattr(record, "diff_coins", None) is not None:
            trough = int(record.diff_coins)  # type: ignore[arg-type]
        _reset_verdict, is_reset_notify = resolve_reset_for_notify(
            shop.key,
            dai,
            record_biz,
            total_g=getattr(record, "total_g", None),
            fg_new=getattr(record, "fg_new", None),
            cd_kisyu=getattr(record, "cd_kisyu", None),
            machine_name=getattr(record, "machine_name", None),
            days_since_first=getattr(record, "days_since_first", None),
            install_date=getattr(record, "install_date", None),
            first_hit_game=getattr(record, "first_hit_game_proxy", None),
            first_cz_hit_game=getattr(record, "first_cz_hit_game_proxy", None),
            first_at_hit_game=getattr(record, "first_at_hit_game_proxy", None),
            first_reg_hit_game=getattr(record, "first_reg_hit_game_proxy", None),
        )
        ctx = MachineContext(
            cd_dai=dai,
            machine_name=record.machine_name,  # type: ignore[attr-defined]
            final_game=record.final_game,  # type: ignore[attr-defined]
            total_g=getattr(record, "total_g", None),
            diff_coins=record.diff_coins,  # type: ignore[attr-defined]
            day_peak_diff_coins=peak,
            day_trough_diff_coins=trough,
            fg_new=getattr(record, "fg_new", None),
            is_reset=is_reset_notify,
            cd_kisyu=getattr(record, "cd_kisyu", None),
            prev_at_payout_proxy=getattr(record, "prev_at_payout_proxy", None),
            prev_at_zone_g_proxy=getattr(record, "prev_at_zone_g_proxy", None),
            prev_at_ren_proxy=getattr(record, "prev_at_ren_proxy", None),
            prev_prev_at_payout_proxy=getattr(record, "prev_prev_at_payout_proxy", None),
            prev_prev_at_zone_g_proxy=getattr(record, "prev_prev_at_zone_g_proxy", None),
            prev_prev_prev_at_payout_proxy=getattr(record, "prev_prev_prev_at_payout_proxy", None),
            prev_prev_prev_at_zone_g_proxy=getattr(record, "prev_prev_prev_at_zone_g_proxy", None),
            reg_through_count=getattr(record, "reg_through_count", None),
            last_nmk_status=getattr(record, "last_nmk_status", None),
            prev_at_kakenuke_flag=getattr(record, "prev_at_kakenuke_flag", None),
            upper_entry_count_proxy=getattr(record, "upper_entry_count_proxy", None),
            kokuen_absorb_count=getattr(record, "kokuen_absorb_count", None),
            is_shortened_proxy=getattr(record, "is_shortened_proxy", None),
            final_upper_payout_proxy=getattr(record, "final_upper_payout_proxy", None),
            cycle_1_reached_proxy=getattr(record, "cycle_1_reached_proxy", None),
            cycle_2_reached_proxy=getattr(record, "cycle_2_reached_proxy", None),
            kaguya_reg_through=getattr(record, "kaguya_reg_through", None),
            kaguya_cz_through=getattr(record, "kaguya_cz_through", None),
            kaguya_total_through=getattr(record, "kaguya_total_through", None),
        )
        hits.extend(evaluate_machine(ctx, machine_key=machine_key))
        approaches.extend(
            evaluate_high_ev_approaches(
                ctx,
                machine_key=machine_key,
                base_window=APPROACH_WINDOW_G,
                wide_window=APPROACH_WINDOW_WIDE_G,
                min_payout=min_payout,
            )
        )
    return hits, approaches


def _best_approach_by_dai(hits) -> dict[str, object]:
    best: dict[str, object] = {}
    for h in hits:
        dai = str(h.cd_dai)
        prev = best.get(dai)
        if prev is None or priority_rank(h.priority) < priority_rank(prev.priority):  # type: ignore[attr-defined]
            best[dai] = h
    return best


def _filter_by_priority(hits, min_priority: str):
    max_rank = priority_rank(min_priority)
    return [h for h in hits if priority_rank(h.priority) <= max_rank]


def _best_hyena_by_dai(
    hits,
    *,
    include_visual: bool = False,
    actionable_only: bool = True,
    min_payout: float = DEFAULT_MIN_PAYOUT,
) -> dict[str, object]:
    """台番ごとに最優先のハイエナ hit を1件.

    idle向けは include_visual=False（要目視だらけでチャンネルが埋まるため）。
    運用Bでは actionable_only=True（108%+。例外は【S】104%〜のみ）。
    """
    best: dict[str, object] = {}
    for h in hits:
        if not include_visual and getattr(h, "status", "") == "visual":
            continue
        if actionable_only and not is_actionable_hyena_hit(h, min_payout=min_payout):
            continue
        dai = str(h.cd_dai)
        prev = best.get(dai)
        if prev is None or priority_rank(h.priority) < priority_rank(prev.priority):  # type: ignore[attr-defined]
            best[dai] = h
    return best


def _recent_instant_notified(
    snapshot: dict,
    dai: str,
    *,
    now: datetime,
    within_minutes: int = IDLE_EARLY_AFTER_INSTANT_SKIP_MINUTES,
) -> bool:
    prev = (snapshot.get("dais") or {}).get(dai)
    if not isinstance(prev, dict):
        return False
    raw = prev.get("last_idle_instant_notify_at")
    if not raw:
        return False
    try:
        stamp = datetime.fromisoformat(str(raw))
    except ValueError:
        return False
    return (now - stamp).total_seconds() < within_minutes * 60


def _notify_idle_tier(
    shop: ShopConfig,
    *,
    biz: date | None,
    candidates,
    notify: bool,
    tier: str,
    channel: str,
    stable_minutes: int,
    cooldown_minutes: int,
    hyena_by_dai: dict[str, object] | None = None,
) -> None:
    if not notify or not candidates or biz is None:
        return
    try:
        load_webhook_url(channel)
    except ValueError:
        print(
            f"[{shop.key}] idle-{tier} candidates={len(candidates)} "
            f"(webhook {channel} 未設定のためスキップ)",
            flush=True,
        )
        return

    snapshot = load_list_snapshot(shop.key, biz)
    now = datetime.now()
    hyena_by_dai = hyena_by_dai or {}
    # ハイエナ可の空きだけ通知（空きのみは切る）
    hyena_candidates = [c for c in candidates if str(c.cd_dai) in hyena_by_dai]
    if not hyena_candidates:
        print(
            f"[{shop.key}] idle-{tier} skip (hyena-capable empty=0 / "
            f"idle={len(candidates)})",
            flush=True,
        )
        return

    due = []
    for c in hyena_candidates:
        if tier == "early" and _recent_instant_notified(snapshot, c.cd_dai, now=now):
            continue
        if idle_notify_cooldown_ok(
            snapshot,
            c.cd_dai,
            now=now,
            tier=tier,
            cooldown_minutes=cooldown_minutes,
        ):
            due.append(c)
    if not due:
        print(f"[{shop.key}] idle-{tier} cooldown skip", flush=True)
        return

    message = format_idle_message(
        shop.name,
        due,
        business_date=str(biz),
        stable_minutes=stable_minutes,
        tier=tier,
        hyena_by_dai=hyena_by_dai,
    )
    send_discord_message(message, channel=channel)
    dais = mark_idle_notified(
        snapshot.get("dais") or {},
        [c.cd_dai for c in due],
        now=now,
        tier=tier,
    )
    latest = load_list_snapshot(shop.key, biz)
    merged = dict(latest.get("dais") or {})
    if tier == "instant":
        stamp_keys = ("last_idle_instant_notify_at",)
    elif tier == "strong":
        stamp_keys = ("last_idle_strong_notify_at",)
    else:
        stamp_keys = ("last_idle_early_notify_at", "last_idle_notify_at")
    for dai, entry in dais.items():
        if dai not in merged:
            continue
        merged[dai] = dict(merged[dai])
        for key in stamp_keys:
            if entry.get(key):
                merged[dai][key] = entry[key]
    save_list_snapshot(shop.key, biz, dais=merged)
    print(
        f"[{shop.key}] idle-{tier} Discord notified "
        f"(hyena={len(due)}) -> {channel}",
        flush=True,
    )


def _notify_idle_candidates(
    shop: ShopConfig,
    *,
    biz: date | None,
    instant,
    early,
    strong,
    notify: bool,
    hyena_by_dai: dict[str, object] | None = None,
) -> None:
    _notify_idle_tier(
        shop,
        biz=biz,
        candidates=instant,
        notify=notify,
        tier="instant",
        channel=IDLE_INSTANT_CHANNEL,
        stable_minutes=IDLE_INSTANT_MINUTES,
        cooldown_minutes=IDLE_INSTANT_COOLDOWN_MINUTES,
        hyena_by_dai=hyena_by_dai,
    )
    _notify_idle_tier(
        shop,
        biz=biz,
        candidates=early,
        notify=notify,
        tier="early",
        channel=IDLE_EARLY_CHANNEL,
        stable_minutes=IDLE_EARLY_MINUTES,
        cooldown_minutes=IDLE_EARLY_COOLDOWN_MINUTES,
        hyena_by_dai=hyena_by_dai,
    )
    _notify_idle_tier(
        shop,
        biz=biz,
        candidates=strong,
        notify=notify,
        tier="strong",
        channel=IDLE_STRONG_CHANNEL,
        stable_minutes=IDLE_STRONG_MINUTES,
        cooldown_minutes=IDLE_STRONG_COOLDOWN_MINUTES,
        hyena_by_dai=hyena_by_dai,
    )


def _poll_shop_batch(
    config,
    shop: ShopConfig,
    *,
    machine_keys: list[str],
    discord_channel: str,
    headless: bool,
    workers: int,
    cache_only: bool,
    save_sqlite: bool,
    min_priority: str,
    notified_keys: set[str],
    persist: bool,
    notify: bool,
    incremental: bool = True,
    idle_notify: bool = True,
    approach_notify: bool = True,
    min_payout: float = DEFAULT_MIN_PAYOUT,
) -> tuple[int, int, date | None, bool]:
    result = fetch_shop_details_for_machines(
        config,
        shop,
        machine_keys,
        headless=headless,
        workers=workers,
        cache_only=cache_only,
        save_sqlite=save_sqlite and not cache_only,
        incremental=incremental and not cache_only,
    )
    details = result.details
    print(
        f"[{shop.key}] detail total={len(details)} "
        f"live={result.live_fetched} cache={result.cache_reused}",
        flush=True,
    )

    hits = []
    approaches = []
    for machine_key in machine_keys:
        shop_hits, shop_approaches = _evaluate_shop(
            shop,
            details,
            machine_key=machine_key,
            min_payout=min_payout,
        )
        hits.extend(_filter_by_priority(shop_hits, min_priority))
        approaches.extend(_filter_by_priority(shop_approaches, min_priority))

    biz: date | None = result.business_date
    if biz is None and details:
        first = next(iter(details.values()))
        biz = first.business_date  # type: ignore[attr-defined]

    idle_dais = {
        str(c.cd_dai)
        for c in [
            *result.idle_instant,
            *result.idle_early,
            *result.idle_strong,
        ]
    }

    cooldown = cooldown_minutes()
    notified_at = load_notified_at(shop.key, biz) if (persist and biz) else {}
    notified_snapshot = load_notified_snapshot(shop.key, biz) if (persist and biz) else {}
    now = datetime.now()
    new_hits = []
    for h in hits:
        key = f"{h.cd_dai}:{h.rule_id}"
        snap = hit_notify_snapshot(h.final_game, h.diff_coins)
        if should_skip_notify(
            key,
            snapshot=snap,
            notified_keys=notified_keys,
            notified_at=notified_at,
            notified_snapshot=notified_snapshot,
            cooldown_minutes=cooldown,
            now=now,
        ):
            continue
        new_hits.append(h)
    # 本チャンネルは「厚い条件OK × 空き」だけ（運用A: 108%+ / S・Aは104%〜）
    seat_hits = [
        h
        for h in new_hits
        if str(h.cd_dai) in idle_dais
        and getattr(h, "status", "") != "visual"
        and is_actionable_hyena_hit(h, min_payout=min_payout)
    ]
    seat_hits.sort(key=hit_display_sort_key)
    thin_skipped = sum(
        1
        for h in new_hits
        if str(h.cd_dai) in idle_dais
        and getattr(h, "status", "") != "visual"
        and not is_actionable_hyena_hit(h, min_payout=min_payout)
    )
    occupied_new = len(new_hits) - len(seat_hits) - thin_skipped
    print(
        f"[{shop.key}] hits={len(hits)} new={len(new_hits)} "
        f"seat={len(seat_hits)} thin_skip={thin_skipped} "
        f"occupied_skip={occupied_new}",
        flush=True,
    )

    if seat_hits and notify:
        message = format_hyena_message(
            shop.name,
            seat_hits,
            business_date=str(biz) if biz else None,
            idle_dais=idle_dais,
        )
        send_discord_message(message, channel=discord_channel)
        print(f"[{shop.key}] Discord notified (seat={len(seat_hits)})", flush=True)
        if biz is not None and details:
            for machine_key in dict.fromkeys(h.machine_key for h in seat_hits):
                n = register_hits_as_pending(
                    shop.key,
                    biz,
                    machine_key=machine_key,
                    details=details,
                )
                if n:
                    print(
                        f"[{shop.key}] pending manual check ({machine_key}): {n} machines",
                        flush=True,
                    )
    elif seat_hits:
        print(f"[{shop.key}] skipped Discord ({len(seat_hits)} seat hits)", flush=True)
    elif new_hits:
        print(
            f"[{shop.key}] main skip (occupied/visual only; wait idle/approach)",
            flush=True,
        )

    # 稼働中でも状態を記録（再通知抑制）。空いたら idle チャンネルが拾う
    if new_hits:
        for h in new_hits:
            key = f"{h.cd_dai}:{h.rule_id}"
            notified_keys.add(key)
            notified_at[key] = now
            notified_snapshot[key] = hit_notify_snapshot(h.final_game, h.diff_coins)
        if persist and biz is not None:
            save_notified_keys(
                shop.key,
                biz,
                notified_keys,
                notified_at=notified_at,
                notified_snapshot=notified_snapshot,
            )

    # 接近: 機械割108%以上 × 稼働中のみ（空き台は座れる通知に任せる）
    approach_due = []
    if notify and approach_notify and approaches:
        for h in _best_approach_by_dai(approaches).values():
            if str(h.cd_dai) in idle_dais:
                continue
            key = f"{h.cd_dai}:{h.rule_id}:approach"
            snap = hit_notify_snapshot(h.final_game, h.diff_coins)
            if should_skip_notify(
                key,
                snapshot=snap,
                notified_keys=notified_keys,
                notified_at=notified_at,
                notified_snapshot=notified_snapshot,
                cooldown_minutes=APPROACH_COOLDOWN_MINUTES,
                now=now,
            ):
                continue
            approach_due.append(h)
        approach_due.sort(key=hit_display_sort_key)
        if approach_due:
            msg = format_approach_message(
                shop.name,
                approach_due,
                business_date=str(biz) if biz else None,
                window_g=APPROACH_WINDOW_WIDE_G,
            )
            send_discord_message(msg, channel=discord_channel)
            for h in approach_due:
                key = f"{h.cd_dai}:{h.rule_id}:approach"
                notified_keys.add(key)
                notified_at[key] = now
                notified_snapshot[key] = hit_notify_snapshot(h.final_game, h.diff_coins)
            if persist and biz is not None:
                save_notified_keys(
                    shop.key,
                    biz,
                    notified_keys,
                    notified_at=notified_at,
                    notified_snapshot=notified_snapshot,
                )
            print(
                f"[{shop.key}] approach Discord notified ({len(approach_due)})",
                flush=True,
            )
    elif approaches and not approach_notify:
        print(
            f"[{shop.key}] approach candidates={len(approaches)} (notify off)",
            flush=True,
        )

    # スマホ /now 用の現在候補ボード（毎周期上書き）
    try:
        save_now_board(
            shop.key,
            biz,
            hits=hits,
            idle_instant=result.idle_instant,
            idle_early=result.idle_early,
            idle_strong=result.idle_strong,
            min_payout=min_payout,
        )
    except Exception as exc:
        print(f"[{shop.key}] now_board save failed: {exc}", flush=True)

    hyena_by_dai = _best_hyena_by_dai(
        hits,
        include_visual=False,
        actionable_only=True,
        min_payout=min_payout,
    )
    if idle_notify:
        _notify_idle_candidates(
            shop,
            biz=biz,
            instant=result.idle_instant,
            early=result.idle_early,
            strong=result.idle_strong,
            notify=notify,
            hyena_by_dai=hyena_by_dai,
        )
    elif result.idle_candidates:
        print(
            f"[{shop.key}] idle candidates="
            f"instant={len(result.idle_instant)} "
            f"early={len(result.idle_early)} strong={len(result.idle_strong)} "
            f"(notify off)",
            flush=True,
        )

    # 熱い台: 接近あり / 厚い空き / 厚いヒット → 次周期を短縮
    hot = False
    if approach_due:
        hot = True
    if any(str(c.cd_dai) in hyena_by_dai for c in result.idle_instant):
        hot = True
    if any(is_actionable_hyena_hit(h, min_payout=min_payout) for h in hits):
        hot = True

    return len(hits), len(seat_hits), biz, hot


def _poll_shop(
    config,
    shop: ShopConfig,
    *,
    machine_key: str,
    discord_channel: str,
    headless: bool,
    workers: int,
    cache_only: bool,
    save_sqlite: bool,
    min_priority: str,
    notified_keys: set[str],
    persist: bool,
    notify: bool,
    incremental: bool = True,
    idle_notify: bool = True,
    approach_notify: bool = True,
) -> tuple[int, int, date | None, bool]:
    """単一機種（テスト・後方互換）."""
    return _poll_shop_batch(
        config,
        shop,
        machine_keys=[machine_key],
        discord_channel=discord_channel,
        headless=headless,
        workers=workers,
        cache_only=cache_only,
        save_sqlite=save_sqlite,
        min_priority=min_priority,
        notified_keys=notified_keys,
        persist=persist,
        notify=notify,
        incremental=incremental,
        idle_notify=idle_notify,
        approach_notify=approach_notify,
    )


def _default_discord_channel(_machine_key: str = "") -> str:
    return "hyena"


def _parse_machine_keys(args: argparse.Namespace) -> list[str]:
    raw = args.machines or args.machine
    if raw:
        keys = [k.strip() for k in str(raw).split(",") if k.strip()]
    else:
        keys = list(DEFAULT_MACHINES)
    # keep order, drop dupes
    return list(dict.fromkeys(keys))


def _channel_for_machine(_machine_key: str, override: str | None) -> str:
    return override or _default_discord_channel()


def _parse_csv_keys(raw: str | None) -> list[str]:
    if not raw:
        return []
    return list(dict.fromkeys(k.strip() for k in str(raw).split(",") if k.strip()))


def _resolve_shop_keys(
    config,
    args: argparse.Namespace,
    machine_keys: list[str],
) -> list[str]:
    exclude = set(_parse_csv_keys(args.exclude_shops))
    if args.shops:
        shop_keys = _parse_csv_keys(args.shops)
    elif args.all_shops:
        shop_keys = []
        for mk in machine_keys:
            for key in _priority_shops(config, machine_key=mk):
                if key not in shop_keys:
                    shop_keys.append(key)
    else:
        shop_keys = [args.shop]

    filtered = [k for k in shop_keys if k not in exclude]
    return filtered


def main() -> int:
    args = build_parser().parse_args()
    machine_keys = _parse_machine_keys(args)
    if not machine_keys:
        print("No machines specified", file=sys.stderr)
        return 1

    if args.test_discord:
        channels = {
            _channel_for_machine(mk, args.channel) for mk in machine_keys
        }
        for channel in sorted(channels):
            label = ",".join(machine_keys)
            send_discord_message(
                f"slot_analyzer ハイエナ通知テスト OK ({label})",
                channel=channel,
            )
            print(f"Discord test sent ({channel})", flush=True)
        return 0

    if not args.cache_only and not _acquire_single_instance_lock():
        print(
            "Another hyena watch is already running (data/hyena/watch.lock). Exit.",
            file=sys.stderr,
            flush=True,
        )
        return 2

    config = load_config()
    shop_keys = _resolve_shop_keys(config, args, machine_keys)
    if not shop_keys:
        print("No eligible shops for hyena watch (after excludes)", file=sys.stderr)
        return 1

    shops: list[ShopConfig] = []
    for key in shop_keys:
        shop = config.shops.get(key)
        if shop is None:
            print(f"Unknown shop: {key}", file=sys.stderr)
            return 1
        if not _shop_has_machine_data(shop):
            print(f"Shop {key} has no machine data backend", file=sys.stderr)
            return 1
        shops.append(shop)

    start_at = _today_at(args.start) if args.start else datetime.now()
    end_at = _today_at(args.end)
    now = datetime.now()
    if args.start and end_at <= start_at:
        end_at += timedelta(days=1)
    # 終了時刻を過ぎて起動したら翌営業枠へ
    if args.start and now >= end_at:
        start_at += timedelta(days=1)
        end_at += timedelta(days=1)

    persist = not args.no_persist
    save_sqlite = not args.no_save_sqlite
    notify = not args.no_notify
    notified_by_shop: dict[str, set[str]] = {}
    for shop in shops:
        notified_by_shop[shop.key] = (
            load_notified_keys(shop.key, date.today()) if persist else set()
        )

    shop_label = ",".join(s.key for s in shops)
    channel_hint = args.channel or "per-machine"
    incremental = not args.full_detail
    idle_notify = not args.no_idle_notify
    approach_notify = not args.no_approach_notify
    print(
        f"hyena watch machines={','.join(machine_keys)} channel={channel_hint} "
        f"shops={shop_label} interval={args.interval_minutes}m "
        f"min_payout={args.min_payout:g}% "
        f"headless={args.headless} cache_only={args.cache_only} "
        f"incremental={incremental} idle_notify={idle_notify} "
        f"approach_notify={approach_notify} "
        f"window={start_at:%Y-%m-%d %H:%M}..{end_at:%Y-%m-%d %H:%M}",
        flush=True,
    )

    # --once は即時1回（既定の営業時間待ちに入らない）
    if args.start and not args.once:
        print(f"[schedule] waiting until {start_at:%Y-%m-%d %H:%M}", flush=True)
        _wait_until(start_at)

    while True:
        now = datetime.now()
        if not args.once and now >= end_at:
            # 日跨ぎ前に設定予測の夜採点を一度走らせる
            try:
                from slot_analyzer.setting_pred_auto import maybe_run_from_watch

                maybe_run_from_watch(now=now.replace(hour=22, minute=0))
            except Exception as exc:  # noqa: BLE001
                print(f"[setting_pred] evening hook failed: {exc}", flush=True)
            if args.start:
                start_at += timedelta(days=1)
                end_at += timedelta(days=1)
                # 日次の通知済みキーを更新
                for shop in shops:
                    if persist:
                        notified_by_shop[shop.key] = load_notified_keys(
                            shop.key, start_at.date()
                        )
                    else:
                        notified_by_shop[shop.key] = set()
                print(
                    f"[schedule] day ended → next window "
                    f"{start_at:%Y-%m-%d %H:%M}..{end_at:%Y-%m-%d %H:%M}",
                    flush=True,
                )
                _wait_until(start_at)
                continue
            print(f"[done] reached end {end_at:%H:%M}", flush=True)
            break

        # 設定予測: 朝の下書き / 22時以降の自動採点（1日1回・Discord morning）
        if not args.once:
            try:
                from slot_analyzer.setting_pred_auto import maybe_run_from_watch

                maybe_run_from_watch(now=now)
            except Exception as exc:  # noqa: BLE001
                print(f"[setting_pred] hook failed: {exc}", flush=True)

        print(f"\n=== hyena poll {now:%H:%M:%S} ===", flush=True)
        poll_started = datetime.now()
        any_hot = False
        try:
            for shop in shops:
                channel = args.channel or _default_discord_channel("")
                print(
                    f"[{shop.key}] batch machines={len(machine_keys)} -> {channel}",
                    flush=True,
                )
                _hits, _seat, _biz, shop_hot = _poll_shop_batch(
                    config,
                    shop,
                    machine_keys=machine_keys,
                    discord_channel=channel,
                    headless=args.headless,
                    workers=args.workers,
                    cache_only=args.cache_only,
                    save_sqlite=save_sqlite,
                    min_priority=args.min_priority,
                    notified_keys=notified_by_shop[shop.key],
                    persist=persist,
                    notify=notify,
                    incremental=incremental,
                    idle_notify=idle_notify,
                    approach_notify=approach_notify,
                    min_payout=float(args.min_payout),
                )
                any_hot = any_hot or bool(shop_hot)
        except Exception as exc:  # noqa: BLE001
            print(f"poll failed: {exc}", flush=True)
            traceback.print_exc()

        if args.once:
            break

        # 取得完了後に休憩。熱い台があるときは短縮周期
        elapsed = (datetime.now() - poll_started).total_seconds()
        if any_hot:
            target = float(HOT_POLL_TARGET_SECONDS)
            mode = "hot"
            min_rest = 5.0
        else:
            target = max(15.0, float(args.interval_minutes) * 60.0)
            mode = "normal"
            min_rest = 10.0
        rest = max(min_rest, target - elapsed)
        next_due = datetime.now() + timedelta(seconds=rest)
        print(
            f"[wait] mode={mode} fetch={elapsed:.0f}s → rest={rest:.0f}s "
            f"(target={target:.0f}s)",
            flush=True,
        )
        while datetime.now() < next_due and datetime.now() < end_at:
            time.sleep(min(10.0, (next_due - datetime.now()).total_seconds()))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
