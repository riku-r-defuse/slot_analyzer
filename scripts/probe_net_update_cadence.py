#!/usr/bin/env python3
"""Poll same-day machine list data and measure how often published numbers change.

Supports P-town (P's Cube) and PAPIMO backends.
This measures *network publish cadence*, not hall-to-net lag.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import ShopConfig, load_config
from slot_analyzer.scrapers.papimo import PapimoScraper
from slot_analyzer.scrapers.ptown import PtownScraper


@dataclass(frozen=True)
class MachineSnap:
    cd_dai: str
    machine_name: str
    toku_count: int | None
    toku_ratio: float | None
    estimated_total_g: int | None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="当日一覧を短周期取得して、ネット公開の更新間隔を測る",
    )
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--interval-minutes", type=float, default=5.0)
    parser.add_argument(
        "--start",
        default=None,
        help="開始時刻 HH:MM（未指定なら即開始）",
    )
    parser.add_argument(
        "--end",
        default="16:00",
        help="終了時刻 HH:MM（当日）",
    )
    parser.add_argument(
        "--max-models",
        type=int,
        default=None,
        help="機種数上限（動作確認用）",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="1回だけ取得して終了",
    )
    return parser


def _parse_hhmm(value: str) -> tuple[int, int]:
    hour_s, minute_s = value.strip().split(":")
    return int(hour_s), int(minute_s)


def _today_at(hhmm: str) -> datetime:
    hour, minute = _parse_hhmm(hhmm)
    now = datetime.now()
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _wait_until(target: datetime) -> None:
    while True:
        now = datetime.now()
        remaining = (target - now).total_seconds()
        if remaining <= 0:
            return
        sleep_for = min(60.0, remaining)
        print(
            f"[wait] {now.strftime('%H:%M:%S')} -> start {target.strftime('%H:%M:%S')} "
            f"({remaining / 60:.1f} min left)",
            flush=True,
        )
        time.sleep(sleep_for)


def _fingerprint(machines: dict[str, MachineSnap]) -> str:
    parts = [
        f"{dai}:{m.toku_count}:{m.toku_ratio}:{m.estimated_total_g}"
        for dai, m in sorted(machines.items())
    ]
    return "|".join(parts)


def _snapshot_records(records) -> tuple[date | None, dict[str, MachineSnap]]:
    """Keep only the newest business date.

    fetch_machine_daily_records may return D0..D7 even when we ask for D0,
    and iterating oldest-last would otherwise make the probe watch a stale day.
    """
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
) -> list[dict]:
    changed: list[dict] = []
    for dai, cur in after.items():
        prev = before.get(dai)
        if prev is None:
            changed.append(
                {
                    "cd_dai": dai,
                    "machine_name": cur.machine_name,
                    "kind": "new",
                    "before": None,
                    "after": asdict(cur),
                }
            )
            continue
        if (
            prev.toku_count != cur.toku_count
            or prev.toku_ratio != cur.toku_ratio
            or prev.estimated_total_g != cur.estimated_total_g
        ):
            changed.append(
                {
                    "cd_dai": dai,
                    "machine_name": cur.machine_name,
                    "kind": "changed",
                    "before": asdict(prev),
                    "after": asdict(cur),
                }
            )
    return changed


def _create_scraper(config, shop: ShopConfig):
    backend = shop.machine_data_backend
    if backend == "ptown":
        return PtownScraper(config, shop)
    if backend == "papimo":
        return PapimoScraper(config, shop)
    raise ValueError(f"Shop {shop.key} has no supported machine data backend")


def _fetch_poll_records(scraper, *, max_models: int | None) -> tuple[list, list]:
    models = scraper.fetch_machine_models()
    if max_models is not None:
        models = models[:max_models]
    records = scraper.fetch_machine_daily_records(
        models=models,
        day_offsets=(0,),
    )
    return models, records


def _write_report(
    report_path: Path,
    *,
    shop: str,
    backend: str | None,
    business_date: date | None,
    polls: list[dict],
    change_events: list[dict],
    interval_minutes: float,
) -> None:
    intervals_sec = [
        event["seconds_since_previous_change"]
        for event in change_events
        if event.get("seconds_since_previous_change") is not None
    ]
    lines = [
        f"# Net update cadence probe — {shop}",
        "",
        f"- generated_at: `{datetime.now().isoformat(timespec='seconds')}`",
        f"- backend: `{backend}`",
        f"- business_date: `{business_date}`",
        f"- poll_interval_minutes: `{interval_minutes}`",
        f"- polls: `{len(polls)}`",
        f"- change_events: `{len(change_events)}`",
        "",
    ]
    if intervals_sec:
        lines.extend(
            [
                "## Observed gaps between *any* published change",
                "",
                f"- min: `{min(intervals_sec) / 60:.1f}` min",
                f"- median: `{statistics.median(intervals_sec) / 60:.1f}` min",
                f"- mean: `{statistics.mean(intervals_sec) / 60:.1f}` min",
                f"- max: `{max(intervals_sec) / 60:.1f}` min",
                "",
                "Note: resolution is limited by the poll interval. "
                "No-change periods may mean quiet hall activity, not only slow publish.",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "## Observed gaps",
                "",
                "No value changes detected during this run "
                "(hall closed, frozen day, or numbers did not move).",
                "",
            ]
        )

    lines.append("## Change events")
    lines.append("")
    if not change_events:
        lines.append("(none)")
    else:
        for event in change_events:
            gap = event.get("seconds_since_previous_change")
            gap_txt = f"{gap / 60:.1f} min since previous" if gap is not None else "first"
            lines.append(
                f"- `{event['polled_at']}` changed_machines=`{event['changed_count']}` ({gap_txt})"
            )
            for item in event["changed"][:8]:
                before = item.get("before") or {}
                after = item.get("after") or {}
                lines.append(
                    "  - "
                    f"{item['cd_dai']} {item['machine_name']}: "
                    f"toku {before.get('toku_count')}->{after.get('toku_count')}, "
                    f"estG {before.get('estimated_total_g')}->{after.get('estimated_total_g')}"
                )
            if event["changed_count"] > 8:
                lines.append(f"  - ... +{event['changed_count'] - 8} more")
    lines.append("")
    lines.append("## Polls")
    lines.append("")
    for poll in polls:
        lines.append(
            f"- `{poll['polled_at']}` machines=`{poll['machine_count']}` "
            f"changed=`{poll['changed_count']}` elapsed=`{poll['elapsed_sec']:.1f}s` "
            f"biz=`{poll['business_date']}`"
        )
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop: {args.shop}", file=sys.stderr)
        return 1
    backend = shop.machine_data_backend
    if backend is None:
        print(f"Shop {args.shop} has no machine data backend", file=sys.stderr)
        return 1

    start_at = _today_at(args.start) if args.start else datetime.now()
    end_at = _today_at(args.end)
    if end_at <= start_at and args.start:
        end_at += timedelta(days=1)

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_dir = PROJECT_ROOT / "data" / "probes" / f"cadence_{args.shop}_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    events_path = out_dir / "events.jsonl"
    report_path = out_dir / "report.md"

    print(f"shop={args.shop}", flush=True)
    print(f"backend={backend}", flush=True)
    print(f"out_dir={out_dir}", flush=True)
    print(f"interval={args.interval_minutes} min", flush=True)
    print(f"window={start_at.isoformat(timespec='seconds')} -> {end_at.isoformat(timespec='seconds')}", flush=True)

    if args.start:
        _wait_until(start_at)

    scraper = _create_scraper(config, shop)
    polls: list[dict] = []
    change_events: list[dict] = []
    prev_machines: dict[str, MachineSnap] | None = None
    prev_fp: str | None = None
    prev_business_date: date | None = None
    last_change_at: datetime | None = None
    business_date: date | None = None
    poll_index = 0

    while True:
        now = datetime.now()
        if not args.once and now >= end_at:
            print(f"[done] reached end {end_at.strftime('%H:%M')}", flush=True)
            break

        poll_index += 1
        t0 = time.perf_counter()
        print(f"\n=== poll#{poll_index} {now.strftime('%H:%M:%S')} ===", flush=True)
        try:
            last_error: Exception | None = None
            models = []
            records = []
            for attempt in range(1, 4):
                try:
                    # Recreate scraper on retry to refresh warmup/session.
                    if attempt > 1:
                        scraper = _create_scraper(config, shop)
                        time.sleep(5 * attempt)
                    models, records = _fetch_poll_records(
                        scraper,
                        max_models=args.max_models,
                    )
                    last_error = None
                    break
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    print(f"attempt {attempt}/3 failed: {exc}", flush=True)
            if last_error is not None:
                raise last_error

            business_date, machines = _snapshot_records(records)
            day_rolled = (
                prev_business_date is not None
                and business_date is not None
                and business_date != prev_business_date
            )
            if day_rolled:
                print(
                    f"business_date rolled {prev_business_date} -> {business_date}; "
                    "resetting baseline",
                    flush=True,
                )
                prev_machines = None
                prev_fp = None
                last_change_at = None

            fp = _fingerprint(machines)
            changed = (
                _diff_machines(prev_machines, machines) if prev_machines is not None else []
            )
            elapsed = time.perf_counter() - t0
            polled_at = datetime.now()
            poll_row = {
                "poll_index": poll_index,
                "polled_at": polled_at.isoformat(timespec="seconds"),
                "business_date": str(business_date) if business_date else None,
                "machine_count": len(machines),
                "model_count": len(models),
                "changed_count": len(changed),
                "elapsed_sec": round(elapsed, 2),
                "fingerprint_changed": bool(prev_fp is not None and fp != prev_fp),
                "day_rolled": bool(day_rolled),
            }
            polls.append(poll_row)
            print(
                f"biz={business_date} machines={len(machines)} "
                f"changed={len(changed)} elapsed={elapsed:.1f}s",
                flush=True,
            )

            event_row = None
            if prev_fp is not None and fp != prev_fp:
                gap = None
                if last_change_at is not None:
                    gap = (polled_at - last_change_at).total_seconds()
                event_row = {
                    "type": "change",
                    "polled_at": polled_at.isoformat(timespec="seconds"),
                    "business_date": str(business_date) if business_date else None,
                    "changed_count": len(changed),
                    "seconds_since_previous_change": gap,
                    "changed": changed,
                }
                change_events.append(event_row)
                last_change_at = polled_at
                print(f"CHANGE detected: {len(changed)} machines", flush=True)
            elif prev_fp is None:
                print("baseline snapshot stored", flush=True)

            with events_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"type": "poll", **poll_row}, ensure_ascii=False) + "\n")
                if event_row is not None:
                    fh.write(json.dumps(event_row, ensure_ascii=False) + "\n")

            snapshot_path = out_dir / f"snapshot_{polled_at.strftime('%H%M%S')}.json"
            snapshot_path.write_text(
                json.dumps(
                    {
                        "polled_at": polled_at.isoformat(timespec="seconds"),
                        "business_date": str(business_date) if business_date else None,
                        "machines": {k: asdict(v) for k, v in machines.items()},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            prev_machines = machines
            prev_fp = fp
            prev_business_date = business_date
            _write_report(
                report_path,
                shop=args.shop,
                backend=backend,
                business_date=business_date,
                polls=polls,
                change_events=change_events,
                interval_minutes=args.interval_minutes,
            )
        except Exception as exc:  # noqa: BLE001 - keep probing through transient errors
            print(f"poll failed: {exc}", flush=True)
            with events_path.open("a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "type": "error",
                            "polled_at": datetime.now().isoformat(timespec="seconds"),
                            "error": str(exc),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        if args.once:
            break

        # Sleep until next interval boundary from poll start.
        next_due = now + timedelta(minutes=args.interval_minutes)
        while True:
            remaining = (next_due - datetime.now()).total_seconds()
            if remaining <= 0:
                break
            if datetime.now() >= end_at:
                break
            time.sleep(min(30.0, remaining))

    _write_report(
        report_path,
        shop=args.shop,
        backend=backend,
        business_date=business_date,
        polls=polls,
        change_events=change_events,
        interval_minutes=args.interval_minutes,
    )
    print(f"\nReport: {report_path}", flush=True)
    print(f"Events: {events_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
