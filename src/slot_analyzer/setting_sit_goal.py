"""座る日の○率（目標50%）の実験測定。

本体は play_shop（新堀川）。他店は別本体として数字だけ出す。混ぜない。
重みは触らない。凍結済み本命は書き換えない。
座る側を増やす提案は出さない。数字が無ければゲートを通さない。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.setting_improve import PRIMARY_SETTING_SHOP, REPORT_DIR
from slot_analyzer.setting_sit import (
    HARD_DROP,
    MIN_PATTERN_JUDGED,
    MIN_SHOP_JUDGED,
    PATTERNS,
    pick_patterns,
    write_sit_rules,
)

GOAL_PRECISION = 0.50
GOAL_REPORT_MD = REPORT_DIR / "setting_sit_goal_latest.md"
GOAL_REPORT_YAML = REPORT_DIR / "setting_sit_goal_latest.yaml"
# 1台制限の実験。一律に閾値を緩めない。足りない店だけ、精度が上がるときだけ。
TOP1_MIN_DAYS = 8


def _now_stamp() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def _prec(hits: int, judged: int) -> float | None:
    if judged <= 0:
        return None
    return hits / judged


def _sit_window(row: dict[str, Any]) -> dict[str, Any]:
    days = list(row.get("days") or [])
    sit_days = 0
    sit_day_hits = 0
    hits = 0
    judged = 0
    skipped = 0
    missing = 0
    by_pattern: dict[str, list[int]] = {}
    for day in days:
        kind = str(day.get("kind") or "")
        if kind == "skipped":
            skipped += 1
            continue
        marks = [m for m in (day.get("marks") or []) if m.get("hit") is not None]
        if kind == "missing" and not marks:
            missing += 1
            continue
        if not marks:
            if not (day.get("marks") or []):
                missing += 1
            continue
        sit_days += 1
        d_hits = sum(1 for m in marks if m.get("hit") is True)
        d_judged = len(marks)
        hits += d_hits
        judged += d_judged
        if d_hits > 0:
            sit_day_hits += 1
        for m in marks:
            for pid in pick_patterns(
                m.get("reasons") or [],
                m.get("features") or {},
                m.get("note"),
            ):
                pair = by_pattern.setdefault(pid, [0, 0])
                pair[1] += 1
                if m.get("hit") is True:
                    pair[0] += 1
    pick_prec = _prec(hits, judged)
    day_prec = _prec(sit_day_hits, sit_days)
    return {
        "sit_days": sit_days,
        "sit_day_hits": sit_day_hits,
        "sit_day_hit_rate": day_prec,
        "hits": hits,
        "judged": judged,
        "pick_precision": pick_prec,
        "skipped_days": skipped,
        "missing_days": missing,
        "by_pattern": {
            pid: {
                "hits": h,
                "judged": j,
                "precision": _prec(h, j),
            }
            for pid, (h, j) in sorted(by_pattern.items())
        },
        "goal_precision": GOAL_PRECISION,
        "goal_met": bool(pick_prec is not None and pick_prec >= GOAL_PRECISION),
        "status": (
            "no_data"
            if judged <= 0
            else ("met" if pick_prec is not None and pick_prec >= GOAL_PRECISION else "below")
        ),
    }


def _counterfactual_drop(
    days: list[dict[str, Any]],
    drop_id: str,
) -> dict[str, Any]:
    hits = 0
    judged = 0
    removed = 0
    for day in days:
        if str(day.get("kind") or "") == "skipped":
            continue
        for m in day.get("marks") or []:
            if m.get("hit") is None:
                continue
            pats = pick_patterns(
                m.get("reasons") or [],
                m.get("features") or {},
                m.get("note"),
            )
            if drop_id in pats:
                removed += 1
                continue
            judged += 1
            if m.get("hit") is True:
                hits += 1
    return {
        "id": drop_id,
        "hits": hits,
        "judged": judged,
        "precision": _prec(hits, judged),
        "removed": removed,
    }


def _counterfactual_top1(days: list[dict[str, Any]]) -> dict[str, Any]:
    hits = 0
    judged = 0
    sit_days = 0
    removed = 0
    for day in days:
        if str(day.get("kind") or "") == "skipped":
            continue
        marks = [m for m in (day.get("marks") or []) if m.get("hit") is not None]
        if not marks:
            continue
        sit_days += 1
        kept = marks[:1]
        removed += max(0, len(marks) - 1)
        judged += len(kept)
        hits += sum(1 for m in kept if m.get("hit") is True)
    return {
        "id": "top1",
        "plain": "当たりが薄いので1台だけ座る",
        "hits": hits,
        "judged": judged,
        "precision": _prec(hits, judged),
        "removed": removed,
        "sit_days": sit_days,
    }


def _drop_gate(
    *,
    current: dict[str, Any],
    trial: dict[str, Any],
    spec_plain: str,
) -> dict[str, Any]:
    """厳しくする方向だけ。精度が上がり、残件が足りるときだけ通す。"""
    cur_p = current.get("pick_precision")
    new_p = trial.get("precision")
    cur_j = int(current.get("judged") or 0)
    new_j = int(trial.get("judged") or 0)
    removed = int(trial.get("removed") or 0)
    reasons: list[str] = []
    ok = True
    if cur_j < MIN_SHOP_JUDGED:
        ok = False
        reasons.append("店の採点が足りない")
    if removed <= 0:
        ok = False
        reasons.append("落とす台がない")
    if new_j < MIN_PATTERN_JUDGED:
        ok = False
        reasons.append("残件が足りない")
    if cur_p is None or new_p is None:
        ok = False
        reasons.append("精度の数字がない")
    elif new_p < cur_p:
        ok = False
        reasons.append("精度が下がる")
    elif new_j > cur_j:
        ok = False
        reasons.append("座る台が増える")
    row = {
        **trial,
        "plain": spec_plain,
        "gate": "pass" if ok else "reject",
        "reasons": reasons,
    }
    return row


def evaluate_shop(shop_key: str, row: dict[str, Any]) -> dict[str, Any]:
    win = _sit_window(row)
    days = list(row.get("days") or [])
    trials: list[dict[str, Any]] = []
    for pid, spec in PATTERNS.items():
        if pid == "island_and_history":
            continue
        trial = _counterfactual_drop(days, pid)
        trials.append(_drop_gate(current=win, trial=trial, spec_plain=spec["plain"]))
    top1 = _counterfactual_top1(days)
    top1_gate = _drop_gate(
        current=win,
        trial=top1,
        spec_plain=str(top1.get("plain") or "1台だけ座る"),
    )
    if int(win.get("sit_days") or 0) < TOP1_MIN_DAYS:
        top1_gate["gate"] = "reject"
        top1_gate.setdefault("reasons", []).append("座る日数が足りない")
    if win.get("goal_met"):
        top1_gate["gate"] = "reject"
        top1_gate.setdefault("reasons", []).append("すでに目標50%に達している")
    passed = [t for t in trials if t.get("gate") == "pass"]
    max_picks = 1 if top1_gate.get("gate") == "pass" else None
    return {
        "shop_key": shop_key,
        "name": row.get("short_name") or row.get("name") or shop_key,
        "play_shop": shop_key == PRIMARY_SETTING_SHOP,
        **win,
        "trials": trials,
        "top1": top1_gate,
        "passed_drops": passed,
        "max_picks": max_picks,
        "hard_drops": [
            {"id": pid, "plain": plain, "source": "hard"}
            for pid, plain in HARD_DROP.items()
        ],
    }


def evaluate_sit_goal(board: dict[str, Any]) -> dict[str, Any]:
    per = board.get("per_shop") or {}
    shops: dict[str, Any] = {}
    for shop_key in board.get("shops") or per.keys():
        shops[shop_key] = evaluate_shop(shop_key, per.get(shop_key) or {})
    play = shops.get(PRIMARY_SETTING_SHOP) or {}
    return {
        "at": _now_stamp(),
        "as_of": board.get("as_of"),
        "yesterday": board.get("yesterday"),
        "goal": "座る日の朝本命○率を最低50%。店は混ぜない。",
        "play_shop": PRIMARY_SETTING_SHOP,
        "play": play,
        "shops": shops,
        "note": "他店の数字は新堀川の座りに使わない。重みは変えない。",
    }


def apply_goal_to_sit_rules(
    rules: dict[str, Any],
    goal: dict[str, Any],
) -> dict[str, Any]:
    """ゲート通過分だけ、落とす側に足す。緩めない。店は独立。"""
    out = dict(rules)
    shops = dict(out.get("shops") or {})
    goal_shops = goal.get("shops") or {}
    for shop_key, g in goal_shops.items():
        row = dict(shops.get(shop_key) or {})
        drops = list(row.get("drop") or [])
        have = {str(d.get("id")) for d in drops if d.get("id")}
        for d in g.get("passed_drops") or []:
            pid = str(d.get("id") or "")
            if not pid or pid in have:
                continue
            drops.append(
                {
                    "id": pid,
                    "plain": d.get("plain"),
                    "hits": d.get("hits"),
                    "judged": d.get("judged"),
                    "precision": (
                        round(d["precision"], 3)
                        if isinstance(d.get("precision"), float)
                        else d.get("precision")
                    ),
                    "source": "sit_goal",
                }
            )
            have.add(pid)
        plains = list(row.get("plain") or [])
        for d in drops:
            plain = str(d.get("plain") or "")
            if plain and plain not in plains:
                plains.append(plain)
        max_picks = row.get("max_picks")
        if g.get("max_picks") == 1:
            max_picks = 1
            thin = str((g.get("top1") or {}).get("plain") or "1台だけ座る")
            if thin not in plains:
                plains.append(thin)
        row["drop"] = drops
        row["plain"] = plains
        row["max_picks"] = max_picks
        shops[shop_key] = row
    out["shops"] = shops
    out["sit_goal_at"] = goal.get("at")
    return out


def format_sit_goal_md(goal: dict[str, Any]) -> str:
    play = goal.get("play") or {}
    lines = [
        "# 座る日○率（目標50%）",
        str(goal.get("goal") or ""),
        f"判定日: {goal.get('yesterday')} / 作成 {goal.get('at')}",
        "",
        "## 本体（新堀川）",
    ]
    status = str(play.get("status") or "no_data")
    if status == "no_data":
        lines.extend(
            [
                "- 採点なし。数字は作らない。sit_rules の追加採用はしない。",
                "- 来店本命・潰れ本命は座らない（ハード）。告知日は種別で見る。",
                "",
            ]
        )
    else:
        prec = play.get("pick_precision")
        prec_s = f"{prec:.0%}" if isinstance(prec, float) else "—"
        day_p = play.get("sit_day_hit_rate")
        day_s = f"{day_p:.0%}" if isinstance(day_p, float) else "—"
        met = "達した" if play.get("goal_met") else "未達"
        lines.extend(
            [
                f"- 座る日の本命○率: {play.get('hits')}/{play.get('judged')}（{prec_s}）目標50% {met}",
                f"- 座る日: {play.get('sit_days')}日（当たり日{play.get('sit_day_hits')} / 日○率{day_s}）",
                f"- 見送り: {play.get('skipped_days')}日 / 記録なし: {play.get('missing_days')}日",
                "",
            ]
        )
        pats = play.get("by_pattern") or {}
        if pats:
            lines.append("種別（新堀川のみ）")
            for pid, row in pats.items():
                p = row.get("precision")
                ps = f"{p:.0%}" if isinstance(p, float) else "—"
                lines.append(f"- {pid}: {row.get('hits')}/{row.get('judged')}（{ps}）")
            lines.append("")
        passed = play.get("passed_drops") or []
        if passed:
            lines.append("ゲート通過（落とす側だけ）")
            for d in passed:
                p = d.get("precision")
                ps = f"{p:.0%}" if isinstance(p, float) else "—"
                lines.append(
                    f"- {d.get('id')}: 残 {d.get('hits')}/{d.get('judged')}（{ps}）"
                )
            lines.append("")
        else:
            lines.append("- 追加で落とすゲートは通過していない。")
            lines.append("")
        top1 = play.get("top1") or {}
        if top1:
            p = top1.get("precision")
            ps = f"{p:.0%}" if isinstance(p, float) else "—"
            lines.append(
                f"- 1台制限の実験: {top1.get('gate')} "
                f"{top1.get('hits')}/{top1.get('judged')}（{ps}）"
            )
            for r in top1.get("reasons") or []:
                lines.append(f"  - {r}")
            lines.append("")
    lines.extend(
        [
            "## 他店（別本体。新堀川の座りには使わない）",
        ]
    )
    for shop_key, row in (goal.get("shops") or {}).items():
        if shop_key == PRIMARY_SETTING_SHOP:
            continue
        prec = row.get("pick_precision")
        prec_s = f"{prec:.0%}" if isinstance(prec, float) else "採点なし"
        lines.append(
            f"- {row.get('name') or shop_key}: {row.get('hits')}/{row.get('judged')} "
            f"（{prec_s}） status={row.get('status')}"
        )
    if len((goal.get("shops") or {})) <= 1:
        lines.append("- なし")
    lines.extend(
        [
            "",
            "※重みの自動採用はしない。凍結済み本命は書き換えない。",
        ]
    )
    return "\n".join(lines) + "\n"


def write_sit_goal(goal: dict[str, Any]) -> dict[str, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    GOAL_REPORT_MD.write_text(format_sit_goal_md(goal), encoding="utf-8")
    GOAL_REPORT_YAML.write_text(
        yaml.safe_dump(goal, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return {"md": GOAL_REPORT_MD, "yaml": GOAL_REPORT_YAML}


def run_sit_goal(
    board: dict[str, Any],
    *,
    sit_rules: dict[str, Any] | None = None,
    persist_rules: bool = True,
) -> dict[str, Any]:
    goal = evaluate_sit_goal(board)
    write_sit_goal(goal)
    rules = sit_rules if sit_rules is not None else dict(board.get("sit_rules") or {})
    merged = apply_goal_to_sit_rules(rules, goal)
    if persist_rules and merged:
        write_sit_rules(merged)
    goal["sit_rules"] = merged
    goal["paths"] = {
        "md": str(GOAL_REPORT_MD),
        "yaml": str(GOAL_REPORT_YAML),
    }
    return goal
