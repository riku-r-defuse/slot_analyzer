#!/usr/bin/env python3
"""Watch same-day P-town list data and notify Discord when values change."""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import ShopConfig, load_config
from slot_analyzer.discord_notify import send_discord_message
from slot_analyzer.scrapers.ptown import PtownScraper


@dataclass(frozen=True)
class MachineSnap:
    cd_dai: str
    machine_name: str
    toku_count: int | None
    toku_ratio: float | None
    estimated_total_g: int | None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="当日ぱちタウン一覧の変化をDiscord通知")
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--interval-minutes", type=float, default=5.0)
    parser.add_argument("--start", default=None, help="開始 HH:MM（未指定なら即開始）")
    parser.add_argument("--end", default="21:00", help="終了 HH:MM")
    parser.add_argument(
        "--min-changed",
        type=int,
        default=5,
        help="この台数以上変化したときだけ通知",
    )
    parser.add_argument("--once", action="store_true", help="1回だけ取得（通知テスト用）")
    parser.add_argument("--test-discord", action="store_true", help="Discord接続テストのみ")
    return parser


def _today_at(hhmm: str) -> datetime:
    hour_s, minute_s = hhmm.strip().split(":")
    now = datetime.now()
    return now.replace(hour=int(hour_s), minute=int(minute_s), second=0, microsecond=0)


def _wait_until(target: datetime) -> None:
    while datetime.now() < target:
        remaining = (target - datetime.now()).total_seconds()
        time.sleep(min(60.0, remaining))


def _snapshot_records(records) -> tuple[date | None, dict[str, MachineSnap]]:
    if not records:
        return None, {}
    latest = max(row.business_date for row in records)
    by_dai: dict[str, MachineSnap] = {}
    for row in records:
        if row.business_date != latest:
            continue
        by_dai[str(row.cd_dai)] = MachineSnap(
            cd_dai=str(row.cd_dai),
            machine_name=row.machine_name,
            toku_count=row.toku_count,
            toku_ratio=row.toku_ratio,
            estimated_total_g=row.estimated_total_g,
        )
    return latest, by_dai


def _diff_machines(
    before: dict[str, MachineSnap],
    after: dict[str, MachineSnap],
) -> list[tuple[MachineSnap, MachineSnap]]:
    changed: list[tuple[MachineSnap, MachineSnap]] = []
    for dai, cur in after.items():
        prev = before.get(dai)
        if prev is None:
            continue
        if (
            prev.toku_count != cur.toku_count
            or prev.toku_ratio != cur.toku_ratio
            or prev.estimated_total_g != cur.estimated_total_g
        ):
            changed.append((prev, cur))
    return changed


def _toku_delta(prev: MachineSnap, cur: MachineSnap) -> int:
    p = prev.toku_count or 0
    c = cur.toku_count or 0
    return c - p


def _format_notification(
    shop: ShopConfig,
    business_date: date | None,
    changed: list[tuple[MachineSnap, MachineSnap]],
) -> str:
    lines = [
        f"**{shop.name}** ネット更新を検知",
        f"日付: `{business_date}` / 時刻: `{datetime.now().strftime('%H:%M')}`",
        f"変化台数: **{len(changed)}**",
        "",
        "主な変化:",
    ]
    ranked = sorted(changed, key=lambda pair: _toku_delta(pair[0], pair[1]), reverse=True)
    for prev, cur in ranked[:10]:
        dt = _toku_delta(prev, cur)
        lines.append(
            f"- 台{cur.cd_dai} {cur.machine_name}: "
            f"初当たり {prev.toku_count}->{cur.toku_count} ({dt:+d}), "
            f"推定G {prev.estimated_total_g}->{cur.estimated_total_g}"
        )
    if len(changed) > 10:
        lines.append(f"- …他 {len(changed) - 10} 台")
    lines.append("")
    lines.append("※空台ではなく、ネット上の数字が動いた通知です")
    return "\n".join(lines)


def _fetch_snapshot(config, shop: ShopConfig) -> tuple[date | None, dict[str, MachineSnap]]:
    scraper = PtownScraper(config, shop)
    for attempt in range(1, 4):
        try:
            if attempt > 1:
                scraper = PtownScraper(config, shop)
                time.sleep(5 * attempt)
            models = scraper.fetch_machine_models()
            records = scraper.fetch_machine_daily_records(models=models, day_offsets=(0,))
            return _snapshot_records(records)
        except Exception as exc:  # noqa: BLE001
            if attempt == 3:
                raise
            print(f"fetch attempt {attempt} failed: {exc}", flush=True)
    return None, {}


def main() -> int:
    args = build_parser().parse_args()
    if args.test_discord:
        send_discord_message("slot_analyzer Discord通知テスト OK (live)", channel="live")
        print("Discord test sent", flush=True)
        return 0

    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop: {args.shop}", file=sys.stderr)
        return 1
    if shop.ptown is None or not shop.ptown.has_machine_data:
        print(f"Shop {args.shop} has no P-town machine data", file=sys.stderr)
        return 1

    start_at = _today_at(args.start) if args.start else datetime.now()
    end_at = _today_at(args.end)
    if args.start and end_at <= start_at:
        end_at += timedelta(days=1)

    print(f"shop={shop.name} interval={args.interval_minutes}m", flush=True)
    print(f"window={start_at:%H:%M} -> {end_at:%H:%M}", flush=True)

    if args.start:
        _wait_until(start_at)

    prev_machines: dict[str, MachineSnap] | None = None
    prev_business_date: date | None = None
    poll_index = 0

    while True:
        now = datetime.now()
        if not args.once and now >= end_at:
            print(f"[done] reached end {end_at:%H:%M}", flush=True)
            break

        poll_index += 1
        print(f"\n=== poll#{poll_index} {now:%H:%M:%S} ===", flush=True)
        try:
            business_date, machines = _fetch_snapshot(config, shop)
            day_rolled = (
                prev_business_date is not None
                and business_date is not None
                and business_date != prev_business_date
            )
            if day_rolled:
                print(f"day rolled -> {business_date}, reset baseline", flush=True)
                prev_machines = None

            if prev_machines is not None:
                changed_pairs = _diff_machines(prev_machines, machines)
                print(
                    f"biz={business_date} machines={len(machines)} "
                    f"changed={len(changed_pairs)}",
                    flush=True,
                )
                if len(changed_pairs) >= args.min_changed:
                    message = _format_notification(shop, business_date, changed_pairs)
                    send_discord_message(message, channel="live")
                    print("Discord notified", flush=True)
            else:
                print(f"baseline biz={business_date} machines={len(machines)}", flush=True)

            prev_machines = machines
            prev_business_date = business_date
        except Exception as exc:  # noqa: BLE001
            print(f"poll failed: {exc}", flush=True)

        if args.once:
            break

        next_due = now + timedelta(minutes=args.interval_minutes)
        while datetime.now() < next_due and datetime.now() < end_at:
            time.sleep(min(30.0, (next_due - datetime.now()).total_seconds()))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
