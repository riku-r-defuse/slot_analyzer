"""朝出した台の答え合わせ（目標の得点板）。

その店で、その朝出した本命が翌日当たったか。
当たった理由・外れた理由を毎日残し、次の座りを良くする。
研究用のやり直し精度ではない。
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.config import load_config
from slot_analyzer.setting_dai_pred import pred_path, published_spec
from slot_analyzer.setting_improve import REPORT_DIR, _reason_tags, pick_outcome_why
from slot_analyzer.setting_sit import derive_sit_rules, write_sit_rules

SCOREBOARD_LATEST_MD = REPORT_DIR / "setting_scoreboard_latest.md"
SCOREBOARD_LATEST_TXT = REPORT_DIR / "setting_scoreboard_discord.txt"
SCOREBOARD_LATEST_YAML = REPORT_DIR / "setting_scoreboard_latest.yaml"

LOOKBACK_DAYS = 14

_SHOP_SHORT = {
    "super_dome_shinhorikawa": "新堀川",
    "entertainment_omega_teramachi": "オメガ",
    "big_dipper_kyoto_ekimae": "ディッパー",
    "kyoto_ekimae_lucky": "ラッキー",
}


def _load_pred(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return raw if isinstance(raw, dict) else {}


def _shop_name(shop_key: str, *, short: bool = False) -> str:
    if short and shop_key in _SHOP_SHORT:
        return _SHOP_SHORT[shop_key]
    shops = load_config().shops
    shop = shops.get(shop_key)
    return shop.name if shop is not None else shop_key


def _grade_published(
    shop: dict[str, Any],
    spec: dict[str, Any],
) -> dict[str, Any]:
    ver = shop.get("published_verification") or shop.get("verification") or {}
    results = {str(r.get("dai")).zfill(4): r for r in (ver.get("results") or [])}
    if spec["kind"] == "skipped":
        return {
            "kind": "skipped",
            "hits": 0,
            "judged": 0,
            "precision": None,
            "marks": [],
        }
    marks: list[dict[str, Any]] = []
    hits = 0
    judged = 0
    for dai in spec["dais"]:
        res = results.get(dai) or {}
        pick = {}
        pub_block = shop.get("published") if isinstance(shop.get("published"), dict) else {}
        for p in pub_block.get("picks") or []:
            if str(p.get("dai")).zfill(4) == dai:
                pick = p
                break
        if not pick:
            pick = next(
                (p for p in (shop.get("picks") or []) if str(p.get("dai")).zfill(4) == dai),
                {},
            )
        hit = res.get("hit")
        if hit is True:
            hits += 1
        if hit is not None:
            judged += 1
        mark = "○" if hit is True else ("?" if hit is None else "×")
        why = pick_outcome_why(pick, res)
        marks.append(
            {
                "dai": dai,
                "machine": pick.get("machine"),
                "hit": hit,
                "mark": mark,
                "note": res.get("note"),
                "why": why,
                "reasons": list(pick.get("reasons") or []),
                "reason_tags": _reason_tags(pick.get("reasons") or []),
                "setting_score": res.get("setting_score"),
            }
        )
    prec = (hits / judged) if judged else None
    return {
        "kind": spec["kind"],
        "hits": hits,
        "judged": judged,
        "precision": prec,
        "marks": marks,
    }


def _window_lessons(days: list[dict[str, Any]]) -> list[str]:
    hit_tags: Counter[str] = Counter()
    miss_tags: Counter[str] = Counter()
    for day in days:
        for m in day.get("marks") or []:
            tags = [str(t) for t in (m.get("reason_tags") or []) if t]
            if m.get("hit") is True:
                hit_tags.update(tags)
            elif m.get("hit") is False:
                miss_tags.update(tags)
    lessons: list[str] = []
    if miss_tags:
        tag, n = miss_tags.most_common(1)[0]
        lessons.append(f"外れに多い: {tag}（{n}）")
    if hit_tags:
        tag, n = hit_tags.most_common(1)[0]
        lessons.append(f"当たりに多い: {tag}（{n}）")
    return lessons


def _attach_yesterday_context(
    shop_key: str,
    business_date: date,
    y_grade: dict[str, Any],
) -> dict[str, Any]:
    """昨日の店の厚さ・取りこぼし（外れを次の座りに使う）。"""
    if y_grade.get("kind") in {"missing", "skipped"}:
        return y_grade
    try:
        from slot_analyzer.setting_rca import diagnose_day_difficulty

        diff = diagnose_day_difficulty(shop_key, business_date)
        y_grade["day_label"] = diff.get("label")
        y_grade["day_note"] = diff.get("note")
    except Exception:
        pass
    judged = int(y_grade.get("judged") or 0)
    hits = int(y_grade.get("hits") or 0)
    if judged <= 0 or hits >= judged:
        return y_grade
    try:
        from slot_analyzer.setting_improve import _actual_highs

        picked = {str(m.get("dai")).zfill(4) for m in y_grade.get("marks") or []}
        leftovers = [
            h
            for h in _actual_highs(shop_key, business_date, limit=5)
            if h.get("dai") not in picked
        ][:2]
        y_grade["leftovers"] = leftovers
    except Exception:
        pass
    return y_grade


def build_scoreboard(
    *,
    as_of: date | None = None,
    shops: tuple[str, ...] | None = None,
    lookback_days: int = LOOKBACK_DAYS,
) -> dict[str, Any]:
    """as_of の前日を「昨日」として採点。直近 lookback 日を店ごとに集計。"""
    as_of = as_of or date.today()
    yesterday = as_of - timedelta(days=1)
    if shops is None:
        from slot_analyzer.setting_improve_shops import resolve_setting_improve_shops

        shops = tuple(
            resolve_setting_improve_shops(persist=False, notify=False).get("shops")
            or ("super_dome_shinhorikawa",)
        )
    start = yesterday - timedelta(days=max(1, lookback_days) - 1)
    per_shop: dict[str, Any] = {}
    for shop_key in shops:
        days: list[dict[str, Any]] = []
        hits = 0
        judged = 0
        skipped = 0
        d = start
        while d <= yesterday:
            payload = _load_pred(pred_path(d))
            shop = (payload.get("shops") or {}).get(shop_key) or {}
            if not shop:
                d += timedelta(days=1)
                continue
            spec = published_spec(shop)
            grade = _grade_published(shop, spec)
            if spec["kind"] == "skipped":
                skipped += 1
            hits += int(grade["hits"])
            judged += int(grade["judged"])
            days.append(
                {
                    "date": d.isoformat(),
                    **grade,
                }
            )
            d += timedelta(days=1)
        y_payload = _load_pred(pred_path(yesterday))
        y_shop = (y_payload.get("shops") or {}).get(shop_key) or {}
        y_spec = published_spec(y_shop) if y_shop else {"kind": "missing", "dais": []}
        y_grade = _grade_published(y_shop, y_spec) if y_shop else {
            "kind": "missing",
            "hits": 0,
            "judged": 0,
            "precision": None,
            "marks": [],
        }
        y_grade = _attach_yesterday_context(shop_key, yesterday, y_grade)
        lessons = _window_lessons(days)
        sit_days = 0
        sit_day_hits = 0
        for day in days:
            if str(day.get("kind") or "") == "skipped":
                continue
            d_judged = int(day.get("judged") or 0)
            if d_judged <= 0:
                continue
            sit_days += 1
            if int(day.get("hits") or 0) > 0:
                sit_day_hits += 1
        per_shop[shop_key] = {
            "name": _shop_name(shop_key),
            "short_name": _shop_name(shop_key, short=True),
            "yesterday": {"date": yesterday.isoformat(), **y_grade},
            "window": {
                "start": start.isoformat(),
                "end": yesterday.isoformat(),
                "hits": hits,
                "judged": judged,
                "precision": (hits / judged) if judged else None,
                "skipped_days": skipped,
                "sit_days": sit_days,
                "sit_day_hits": sit_day_hits,
                "sit_day_hit_rate": (sit_day_hits / sit_days) if sit_days else None,
                "goal_precision": 0.50,
                "goal_met": bool(judged and (hits / judged) >= 0.50),
                "lessons": lessons,
            },
            "days": days,
        }
    board = {
        "at": datetime.now().replace(microsecond=0).isoformat(timespec="seconds"),
        "as_of": as_of.isoformat(),
        "yesterday": yesterday.isoformat(),
        "goal": "朝本命の翌日命中。当たった/外れた理由で次の座りを変える。",
        "shops": list(shops),
        "per_shop": per_shop,
    }
    sit_rules = derive_sit_rules(board)
    from slot_analyzer.setting_sit_goal import run_sit_goal

    goal = run_sit_goal(board, sit_rules=sit_rules, persist_rules=False)
    sit_rules = goal.get("sit_rules") or sit_rules
    board["sit_rules"] = sit_rules
    board["sit_goal"] = goal
    for shop_key, sit in (sit_rules.get("shops") or {}).items():
        if shop_key in per_shop:
            per_shop[shop_key]["sit"] = sit
    return board


def format_scoreboard_discord(board: dict[str, Any]) -> str:
    ymd = str(board.get("yesterday") or "")
    try:
        y = date.fromisoformat(ymd)
        head = f"【台出し成績】{y.month}/{y.day}判定"
    except ValueError:
        head = "【台出し成績】"
    lines = [head, "", "昨日"]
    per = board.get("per_shop") or {}
    think_lines: list[str] = []
    for shop_key in board.get("shops") or per.keys():
        row = per.get(shop_key) or {}
        name = row.get("short_name") or row.get("name") or shop_key
        yest = row.get("yesterday") or {}
        kind = str(yest.get("kind") or "missing")
        if kind == "skipped":
            lines.append(f"{name} 本命なし（見送り）")
            continue
        if kind == "missing" and not yest.get("marks"):
            lines.append(f"{name} 朝の記録なし")
            continue
        hits, judged = yest.get("hits"), yest.get("judged")
        extra = "（代用）" if kind == "inferred" else ""
        lines.append(f"{name} {hits}/{judged}{extra}")
        for m in yest.get("marks") or []:
            machine = m.get("machine") or ""
            why = str(m.get("why") or "").strip()
            base = f"{m.get('mark')} #{m.get('dai')} {machine}".rstrip()
            lines.append(f"{base} {why}".rstrip() if why else base)
        bits: list[str] = []
        if yest.get("day_note"):
            bits.append(str(yest["day_note"]))
        for h in yest.get("leftovers") or []:
            bits.append(f"取りこぼし #{h.get('dai')} {h.get('machine') or ''}".rstrip())
        if bits:
            think_lines.append(f"{name}: " + " / ".join(bits[:3]))
    if think_lines:
        lines.extend(["", "なぜ"])
        lines.extend(think_lines)
    lines.extend(["", "直近14日（朝本命のみ）"])
    for shop_key in board.get("shops") or per.keys():
        row = per.get(shop_key) or {}
        name = row.get("short_name") or row.get("name") or shop_key
        win = row.get("window") or {}
        judged = int(win.get("judged") or 0)
        if judged <= 0:
            lines.append(f"{name} 採点なし")
            continue
        prec = win.get("precision")
        prec_s = f" {prec:.0%}" if isinstance(prec, float) else ""
        goal_s = ""
        if judged > 0:
            goal_s = " 目標50%達した" if win.get("goal_met") else " 目標50%未達"
        lesson = " / ".join(win.get("lessons") or [])
        line = f"{name} {win.get('hits')}/{judged}{prec_s}{goal_s}"
        if lesson:
            line = f"{line} {lesson}"
        lines.append(line)
    lines.extend(["", "明日の座り"])
    for shop_key in board.get("shops") or per.keys():
        row = per.get(shop_key) or {}
        name = row.get("short_name") or row.get("name") or shop_key
        sit = row.get("sit") or {}
        plains = [str(x) for x in (sit.get("plain") or []) if x]
        if not plains:
            plains = ["いまの出し方のまま"]
        lines.append(f"{name} " + " / ".join(plains[:3]))
    lines.extend(
        [
            "",
            "※当たった/外れた理由で明日の座りを変える。研究のやり直し精度ではない。",
        ]
    )
    return "\n".join(lines) + "\n"


def format_scoreboard_md(board: dict[str, Any]) -> str:
    lines = [
        "# 台出し成績（目標）",
        str(board.get("goal") or ""),
        f"判定日: {board.get('yesterday')} / 作成 {board.get('at')}",
        "",
        "## 昨日",
    ]
    per = board.get("per_shop") or {}
    for shop_key in board.get("shops") or per.keys():
        row = per.get(shop_key) or {}
        yest = row.get("yesterday") or {}
        lines.append(f"### {row.get('name') or shop_key}")
        kind = str(yest.get("kind") or "")
        if kind == "skipped":
            lines.append("- 本命なし（見送り）")
        elif kind == "missing" and not yest.get("marks"):
            lines.append("- 朝の記録なし")
        else:
            extra = "（本命記録なし、信頼highで代用）" if kind == "inferred" else ""
            lines.append(f"- {yest.get('hits')}/{yest.get('judged')}{extra}")
            for m in yest.get("marks") or []:
                note = f" {m.get('note')}" if m.get("note") else ""
                why = f" — {m.get('why')}" if m.get("why") else ""
                lines.append(
                    f"- {m.get('mark')} #{m.get('dai')} {m.get('machine') or ''}{note}{why}"
                )
            if yest.get("day_note"):
                lines.append(f"- 店の日: {yest.get('day_note')}")
            for h in yest.get("leftovers") or []:
                lines.append(
                    f"- 取りこぼし #{h.get('dai')} {h.get('machine') or ''} "
                    f"点{h.get('setting_score')}"
                )
        lines.append("")
    lines.append("## 直近14日")
    for shop_key in board.get("shops") or per.keys():
        row = per.get(shop_key) or {}
        win = row.get("window") or {}
        prec = win.get("precision")
        prec_s = f" ({prec:.0%})" if isinstance(prec, float) else ""
        goal_s = ""
        judged_n = int(win.get("judged") or 0)
        if judged_n > 0:
            goal_s = " / 座る日○率目標50% " + (
                "達した" if win.get("goal_met") else "未達"
            )
        body = "本体" if shop_key == "super_dome_shinhorikawa" else "別本体"
        lines.append(
            f"- [{body}] {row.get('name') or shop_key}: {win.get('hits')}/{win.get('judged')}"
            f"{prec_s}{goal_s} / 座る日{win.get('sit_days')} / 見送り日{win.get('skipped_days')}"
        )
        for lesson in win.get("lessons") or []:
            lines.append(f"  - {lesson}")
        sit = row.get("sit") or {}
        plains = [str(x) for x in (sit.get("plain") or []) if x]
        if plains:
            lines.append(f"  - 明日の座り: " + " / ".join(plains))
    return "\n".join(lines) + "\n"


def write_scoreboard(board: dict[str, Any]) -> dict[str, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    md = format_scoreboard_md(board)
    txt = format_scoreboard_discord(board)
    SCOREBOARD_LATEST_MD.write_text(md, encoding="utf-8")
    SCOREBOARD_LATEST_TXT.write_text(txt, encoding="utf-8")
    SCOREBOARD_LATEST_YAML.write_text(
        yaml.safe_dump(board, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    if board.get("sit_rules"):
        write_sit_rules(board["sit_rules"])
    paths: dict[str, Path] = {
        "md": SCOREBOARD_LATEST_MD,
        "discord": SCOREBOARD_LATEST_TXT,
        "yaml": SCOREBOARD_LATEST_YAML,
    }
    sit_goal = board.get("sit_goal") or {}
    for k, v in (sit_goal.get("paths") or {}).items():
        paths[f"sit_goal_{k}"] = Path(v)
    return paths


def notify_scoreboard(text: str) -> bool:
    from slot_analyzer.discord_notify import try_send_discord_message

    return bool(
        try_send_discord_message(text, channel="morning", username="setting_score")
    )


def grade_and_report(
    *,
    as_of: date | None = None,
    shops: tuple[str, ...] | None = None,
    notify: bool = False,
    force: bool = True,
) -> dict[str, Any]:
    from slot_analyzer.setting_dai_pred import verify_day

    as_of = as_of or date.today()
    yesterday = as_of - timedelta(days=1)
    if shops is None:
        from slot_analyzer.setting_improve_shops import resolve_setting_improve_shops

        shops = tuple(
            resolve_setting_improve_shops(persist=False, notify=False).get("shops")
            or ("super_dome_shinhorikawa",)
        )
    verify_day(yesterday, force=force, shop_keys=shops)
    board = build_scoreboard(as_of=as_of, shops=shops)
    paths = write_scoreboard(board)
    board["paths"] = {k: str(v) for k, v in paths.items()}
    board["discord_plain"] = format_scoreboard_discord(board)
    if notify:
        board["discord_notified"] = notify_scoreboard(board["discord_plain"])
    return board
