#!/usr/bin/env python3
"""リセ Hist 傾向レポート CLI.

Examples:
  python scripts/run_reset_hist_trends.py
  python scripts/run_reset_hist_trends.py --days 14
  python scripts/run_reset_hist_trends.py --shop super_dome_shinhorikawa
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.reset_hist_trends import run_trend_report


def _parse_date(text: str) -> date:
    return date.fromisoformat(text)


def main() -> int:
    p = argparse.ArgumentParser(description="リセ Hist 傾向レポート（CZ/AT/REG × 恩恵メモ）")
    p.add_argument("--days", type=int, default=28, help="集計日数（end から遡る）")
    p.add_argument("--start", type=_parse_date, default=None)
    p.add_argument("--end", type=_parse_date, default=None)
    p.add_argument("--shop", action="append", default=None, help="店キー（複数可）")
    args = p.parse_args()

    end = args.end or (date.today() - timedelta(days=1))
    start = args.start or (end - timedelta(days=max(1, args.days - 1)))

    _, stamped, latest = run_trend_report(
        days=args.days,
        start=start,
        end=end,
        shop_keys=args.shop,
    )
    print(f"Wrote: {stamped}")
    print(f"Latest: {latest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
