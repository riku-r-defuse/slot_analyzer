"""ウォッチャーの「今の候補」をボットから読める形で保存・整形する.

watch_hyena_ptown が毎周期書き出し、Discord ボットの /now が読む。
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from slot_analyzer.config import PROJECT_ROOT
from slot_analyzer.hyena_payout_display import is_actionable_hyena_hit

STATE_DIR = PROJECT_ROOT / "data" / "hyena" / "state"
# これより古いボードは「情報が古い」注記を付ける
STALE_MINUTES = 5.0

_IDLE_JP = {"instant": "空きたて", "early": "空き3分〜", "strong": "空き10分〜"}


def _board_path(shop_key: str) -> Path:
    return STATE_DIR / f"now_board_{shop_key}.json"


def save_now_board(
    shop_key: str,
    business_date: date | None,
    *,
    hits: list[Any],
    idle_instant: list[Any],
    idle_early: list[Any],
    idle_strong: list[Any],
    min_payout: float,
) -> Path:
    """厚い候補（自動判定のみ）と空き状態を1ファイルに保存する."""
    idle_tier: dict[str, str] = {}
    for tier, views in (
        ("instant", idle_instant),
        ("early", idle_early),
        ("strong", idle_strong),
    ):
        for v in views:
            idle_tier[str(v.cd_dai)] = tier

    # 台ごとに機械割最大のルール1本へ絞る
    best_by_dai: dict[str, Any] = {}
    for h in hits:
        if getattr(h, "status", "") == "visual":
            continue
        if not is_actionable_hyena_hit(h, min_payout=min_payout):
            continue
        dai = str(h.cd_dai)
        cur = best_by_dai.get(dai)
        p = float(getattr(h, "payout_pct", None) or 0)
        if cur is None or p > float(cur.get("payout_pct") or 0):
            best_by_dai[dai] = {
                "cd_dai": dai,
                "machine_name": str(getattr(h, "machine_name", "") or ""),
                "machine_key": str(getattr(h, "machine_key", "") or ""),
                "rule_id": str(h.rule_id),
                "label": str(getattr(h, "label", "") or ""),
                "payout_pct": getattr(h, "payout_pct", None),
                "priority": str(getattr(h, "priority", "") or ""),
                "final_game": getattr(h, "final_game", None),
                "diff_coins": getattr(h, "diff_coins", None),
                "idle": idle_tier.get(dai),
            }

    payload = {
        "shop_key": shop_key,
        "business_date": business_date.isoformat() if business_date else None,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "hits": sorted(
            best_by_dai.values(),
            key=lambda e: -(float(e.get("payout_pct") or 0)),
        ),
    }
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    path = _board_path(shop_key)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return path


def load_now_board(shop_key: str) -> dict[str, Any] | None:
    path = _board_path(shop_key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def board_age_minutes(board: dict[str, Any], *, now: datetime | None = None) -> float | None:
    raw = board.get("updated_at")
    if not raw:
        return None
    try:
        updated = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    now = now or datetime.now()
    return (now - updated).total_seconds() / 60.0


def format_now_board_message(
    shop_name: str,
    board: dict[str, Any] | None,
    *,
    now: datetime | None = None,
    max_rows: int = 8,
) -> str:
    """スマホ即読み用の現在候補メッセージ."""
    if board is None:
        return (
            f"**{shop_name}** 今の候補: データなし\n"
            "監視（HyenaWatch）が動いていない可能性。"
        )
    age = board_age_minutes(board, now=now)
    age_part = f"{age:.0f}分前" if age is not None else "?"
    lines = [f"**{shop_name}** 今の候補（更新 {age_part}）"]
    if age is not None and age > STALE_MINUTES:
        lines.append("※情報が古い。監視が止まっているかも")
    hits = list(board.get("hits") or [])
    idle_hits = [h for h in hits if h.get("idle")]
    busy_hits = [h for h in hits if not h.get("idle")]

    def _row(h: dict[str, Any]) -> str:
        payout = h.get("payout_pct")
        p_part = f"{payout:.0f}%" if isinstance(payout, (int, float)) else "?"
        fg = h.get("final_game")
        g_part = f" 現在G {fg}" if fg is not None else ""
        idle = h.get("idle")
        idle_part = f"（{_IDLE_JP.get(idle, idle)}）" if idle else ""
        name = str(h.get("machine_name") or "")[:14]
        label = str(h.get("label") or h.get("rule_id") or "")[:38]
        return f"- 台{h.get('cd_dai')} {name} {p_part}{g_part}{idle_part}\n  {label}"

    if idle_hits:
        lines.append("")
        lines.append("__空き×厚い（座れる候補）__")
        for h in idle_hits[:max_rows]:
            lines.append(_row(h))
    if busy_hits:
        lines.append("")
        lines.append("__稼働中（空き待ち）__")
        for h in busy_hits[:max_rows]:
            lines.append(_row(h))
    if not hits:
        lines.append("")
        lines.append("厚い候補なし（108%+ / S104+の台が現状ない）")
    return "\n".join(lines)
