# -*- coding: utf-8 -*-
"""未登録の設定投入要因を日次で発想・スクリーニングする。

目的:
- 既存の重み項目だけに閉じず、日付・来店・新台proxy等から候補を作る
- 観測可能な候補は探索/ホールドアウトで方向再現を確認する
- 外部根拠や列が足りない候補は research backlog に残す

重要:
- ここで出すのは相関スクリーニングであり、因果・採用判定ではない
- 本番の重み、評価指標、機種スペックは変更しない
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import yaml

from slot_analyzer.config import CONFIG_DIR
from slot_analyzer.setting_dai_pred import load_enriched
from slot_analyzer.setting_improve import REPORT_DIR

FACTOR_IDEAS_PATH = CONFIG_DIR / "setting_factor_ideas.yaml"
FACTOR_CATALOG_LATEST = REPORT_DIR / "setting_factor_catalog_latest.yaml"

MIN_POSITIVE_ROWS = 10
MIN_POSITIVE_DAYS = 1
SCREEN_LIFT = 1.15
STRONG_MIN_DAYS = 2


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def _plain(value: Any) -> Any:
    """numpy/pandas scalarをYAML安全な標準型へ落とす。"""
    if value is None:
        return None
    if hasattr(value, "item"):
        try:
            return value.item()
        except (TypeError, ValueError):
            pass
    if isinstance(value, (pd.Timestamp, date)):
        return value.isoformat()
    return value


def load_factor_ideas(path: Path | None = None) -> list[dict[str, Any]]:
    p = path or FACTOR_IDEAS_PATH
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    return [
        dict(row)
        for row in (raw.get("ideas") or [])
        if isinstance(row, dict) and row.get("id")
    ]


def _valid_rows(df: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    if df.empty or "date" not in df.columns:
        return pd.DataFrame()
    out = df.copy()
    out["date"] = pd.to_datetime(out["date"], errors="coerce").dt.date
    out = out[(out["date"] >= start) & (out["date"] <= end)].copy()
    if "setting_score" in out.columns:
        out = out[pd.to_numeric(out["setting_score"], errors="coerce").notna()]
    if "confidence" in out.columns:
        confident = out["confidence"].astype(str).isin({"medium", "high"})
        if bool(confident.any()):
            out = out[confident].copy()
    if "high_setting_score" in out.columns:
        out["_factor_high"] = (
            pd.to_numeric(out["high_setting_score"], errors="coerce").fillna(0) > 0
        )
    elif "setting_score" in out.columns:
        out["_factor_high"] = (
            pd.to_numeric(out["setting_score"], errors="coerce") >= 70.0
        )
    else:
        return pd.DataFrame()
    return out


MaskBuilder = Callable[[pd.DataFrame], pd.Series]


def _binary_factor_specs(df: pd.DataFrame) -> list[dict[str, Any]]:
    """手元列から毎日展開する観測可能な要因群。"""
    specs: list[dict[str, Any]] = []
    dates = pd.to_datetime(df["date"], errors="coerce")

    def add(
        factor_id: str,
        title: str,
        family: str,
        builder: MaskBuilder,
        *,
        availability: str = "pre_open",
        caveat: str | None = None,
    ) -> None:
        specs.append(
            {
                "id": factor_id,
                "title": title,
                "family": family,
                "mask_builder": builder,
                "availability": availability,
                "caveat": caveat,
            }
        )

    # カレンダー文法: 曜日、日末尾、日付そのもの、ゾロ目、月初/月末。
    for weekday in sorted(str(v) for v in df.get("weekday", pd.Series(dtype=str)).dropna().unique()):
        add(
            f"weekday_{weekday}",
            f"曜日要因: {weekday}",
            "calendar",
            lambda x, v=weekday: x["weekday"].astype(str) == v,
        )
    for digit in range(10):
        add(
            f"day_digit_{digit}",
            f"日付末尾{digit}の日",
            "calendar_digit",
            lambda x, v=digit: pd.to_datetime(x["date"]).dt.day.mod(10) == v,
            caveat="複数候補探索。翌期間再現まで採用不可",
        )
    for dom in sorted(set(int(v) for v in dates.dt.day.dropna().unique())):
        add(
            f"day_of_month_{dom:02d}",
            f"毎月{dom}日",
            "calendar_dom",
            lambda x, v=dom: pd.to_datetime(x["date"]).dt.day == v,
            caveat="履歴月数が少ない間はデータ不足",
        )
    add(
        "calendar_zorome",
        "ゾロ目日（11日・22日）",
        "calendar_pattern",
        lambda x: pd.to_datetime(x["date"]).dt.day.isin([11, 22]),
    )
    add(
        "calendar_month_start",
        "月初1〜3日",
        "calendar_context",
        lambda x: pd.to_datetime(x["date"]).dt.day <= 3,
    )
    add(
        "calendar_month_end",
        "月末28日以降",
        "calendar_context",
        lambda x: pd.to_datetime(x["date"]).dt.day >= 28,
    )

    if "shop_is_event_day" in df.columns:
        add(
            "shop_config_event_day",
            "店舗設定済みの定例日",
            "hall_calendar",
            lambda x: pd.to_numeric(x["shop_is_event_day"], errors="coerce").fillna(0)
            > 0,
        )
    if "ptown_visit_day" in df.columns:
        add(
            "visit_announced_day",
            "来店・取材の告知日",
            "visit",
            lambda x: pd.to_numeric(x["ptown_visit_day"], errors="coerce").fillna(0)
            > 0,
        )
    if "ptown_event_type" in df.columns:
        event_types = sorted(
            str(v).strip()
            for v in df["ptown_event_type"].dropna().unique()
            if str(v).strip()
        )
        for event_type in event_types:
            add(
                f"visit_type_{_slug(event_type)}",
                f"来店種別: {event_type}",
                "visit_type",
                lambda x, v=event_type: x["ptown_event_type"].astype(str) == v,
            )
    if "birthday_match" in df.columns:
        add(
            "character_birthday",
            "キャラクター誕生日の対象機種",
            "machine_calendar",
            lambda x: pd.to_numeric(x["birthday_match"], errors="coerce").fillna(0)
            > 0,
            caveat="対象定義と件数が少ない場合は候補止め",
        )
    if "is_reset" in df.columns:
        add(
            "reset_day_auto",
            "リセ判定（自動・中信頼以上）",
            "reset_vs_carry",
            lambda x: pd.to_numeric(x["is_reset"], errors="coerce").fillna(0) > 0,
            caveat="導入日/fg_new/初見日など。機種ヒント単独は含まない",
        )
    if "reset_confidence" in df.columns:
        add(
            "reset_hint_low",
            "リセヒント（低信頼含む）",
            "reset_vs_carry",
            lambda x: x["reset_confidence"].astype(str).isin({"low", "medium", "high"}),
            caveat="店傾向の探索用。自動採用しない",
        )
    if "fg_new" in df.columns:
        add(
            "ptown_fg_new",
            "パチタウン新台フラグ",
            "reset_vs_carry",
            lambda x: pd.to_numeric(x["fg_new"], errors="coerce").fillna(0) > 0,
            caveat="店舗の新台表示。据え置き日のリセとは別概念のこともある",
        )
    if "days_since_first" in df.columns:
        add(
            "first_seen_1_3_days",
            "初観測から1〜3日（新台proxy）",
            "machine_lifecycle",
            lambda x: pd.to_numeric(x["days_since_first"], errors="coerce").between(
                0, 3
            ),
            caveat="実導入日ではなく初観測日",
        )
        add(
            "first_seen_4_7_days",
            "初観測から4〜7日（新台proxy）",
            "machine_lifecycle",
            lambda x: pd.to_numeric(x["days_since_first"], errors="coerce").between(
                4, 7
            ),
            caveat="実導入日ではなく初観測日",
        )
    return specs


def _phase_stats(frame: pd.DataFrame, mask: pd.Series) -> dict[str, Any]:
    valid_mask = mask.reindex(frame.index).fillna(False).astype(bool)
    selected = frame[valid_mask]
    base_rate = float(frame["_factor_high"].mean()) if len(frame) else None
    target_rate = float(selected["_factor_high"].mean()) if len(selected) else None
    lift = (
        target_rate / base_rate
        if target_rate is not None and base_rate is not None and base_rate > 0
        else None
    )
    return {
        "rows": int(len(frame)),
        "positive_rows": int(len(selected)),
        "positive_days": int(selected["date"].nunique()) if len(selected) else 0,
        "base_rate": None if base_rate is None else round(base_rate, 4),
        "target_rate": None if target_rate is None else round(target_rate, 4),
        "lift": None if lift is None else round(lift, 4),
    }


def _screen_one_shop(
    frame: pd.DataFrame,
    spec: dict[str, Any],
) -> dict[str, Any]:
    dates = sorted(frame["date"].dropna().unique())
    if len(dates) < 4:
        return {
            "status": "insufficient_data",
            "reason": f"有効日数不足 ({len(dates)}日)",
        }
    cut = max(2, len(dates) // 2)
    explore_dates = set(dates[:cut])
    holdout_dates = set(dates[cut:])
    explore = frame[frame["date"].isin(explore_dates)]
    holdout = frame[frame["date"].isin(holdout_dates)]
    builder = spec["mask_builder"]
    e = _phase_stats(explore, builder(explore))
    h = _phase_stats(holdout, builder(holdout))

    enough_e = (
        e["positive_rows"] >= MIN_POSITIVE_ROWS
        and e["positive_days"] >= MIN_POSITIVE_DAYS
    )
    enough_h = (
        h["positive_rows"] >= MIN_POSITIVE_ROWS
        and h["positive_days"] >= MIN_POSITIVE_DAYS
    )
    lift_e = e.get("lift")
    lift_h = h.get("lift")
    same_positive = (
        enough_e
        and enough_h
        and isinstance(lift_e, (int, float))
        and isinstance(lift_h, (int, float))
        and lift_e >= SCREEN_LIFT
        and lift_h >= SCREEN_LIFT
    )
    if same_positive:
        if (
            e["positive_days"] >= STRONG_MIN_DAYS
            and h["positive_days"] >= STRONG_MIN_DAYS
        ):
            status = "replicated_screen"
        else:
            status = "provisional_screen"
        reason = "探索・ホールドアウトで同方向"
    elif not enough_e or not enough_h:
        status = "insufficient_data"
        reason = "探索またはホールドアウトの対象件数不足"
    else:
        status = "no_replicated_signal"
        reason = "探索・ホールドアウトで再現せず"
    return {
        "status": status,
        "reason": reason,
        "explore_period": [
            _plain(min(explore_dates)),
            _plain(max(explore_dates)),
        ],
        "holdout_period": [
            _plain(min(holdout_dates)),
            _plain(max(holdout_dates)),
        ],
        "explore": e,
        "holdout": h,
    }


def _aggregate_factor(
    spec: dict[str, Any],
    per_shop: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    replicated = [
        shop for shop, row in per_shop.items() if row.get("status") == "replicated_screen"
    ]
    provisional = [
        shop
        for shop, row in per_shop.items()
        if row.get("status") == "provisional_screen"
    ]
    if len(replicated) >= 2:
        status = "cross_shop_candidate"
        priority = 18
    elif replicated:
        status = "shop_candidate"
        priority = 28
    elif provisional:
        status = "provisional_candidate"
        priority = 40
    elif per_shop and all(
        row.get("status") == "insufficient_data" for row in per_shop.values()
    ):
        status = "insufficient_data"
        priority = 75
    else:
        status = "no_replicated_signal"
        priority = 85
    return {
        "id": f"factor_screen_{spec['id']}",
        "factor_id": spec["id"],
        "title": spec["title"],
        "family": spec["family"],
        "kind": "factor_screen",
        "status": status,
        "priority": priority,
        "measurable_now": True,
        "runnable": False,
        "manual_only": True,
        "availability": spec.get("availability") or "pre_open",
        "caveat": spec.get("caveat"),
        "per_shop": per_shop,
        "supported_shops": replicated,
        "provisional_shops": provisional,
        "falsify": [
            "別期間でも同方向に再現すること",
            "曜日・来店・機種構成などの交絡で説明できないこと",
            "予測特徴へ実装後に既存holdout評価を通ること",
        ],
        "provenance": {
            "source": "daily_factor_grammar",
            "generated_at": _now(),
            "confidence": (
                "medium"
                if status in {"cross_shop_candidate", "shop_candidate"}
                else "low"
            ),
        },
    }


def _unmeasurable_idea_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idea in load_factor_ideas():
        rows.append(
            {
                "id": f"factor_idea_{idea['id']}",
                "factor_id": idea["id"],
                "title": idea.get("title") or idea["id"],
                "family": idea.get("family") or "unknown",
                "kind": "feature_spec",
                "status": "needs_data_or_source",
                "priority": 65,
                "measurable_now": bool(idea.get("measurable_now")),
                "runnable": False,
                "manual_only": True,
                "required_data": list(idea.get("required_data") or []),
                "source_requirement": idea.get("source_requirement"),
                "falsify": list(idea.get("falsify") or []),
                "note": idea.get("note"),
                "provenance": {
                    "source": "factor_idea_catalog",
                    "generated_at": _now(),
                    "confidence": "low",
                },
            }
        )
    return rows


def discover_setting_factors(
    *,
    shops: tuple[str, ...],
    start: date,
    end: date,
    write: bool = True,
) -> dict[str, Any]:
    """観測要因を展開して期間分割スクリーニングし、候補カタログを返す。"""
    frames: dict[str, pd.DataFrame] = {}
    all_columns: set[str] = set()
    for shop in shops:
        frame = _valid_rows(load_enriched(shop), start, end)
        if not frame.empty:
            frames[shop] = frame
            all_columns |= set(str(c) for c in frame.columns)

    # 店ごとに列カテゴリが異なるため、specは全frameからIDで統合する。
    specs_by_id: dict[str, dict[str, Any]] = {}
    for frame in frames.values():
        for spec in _binary_factor_specs(frame):
            specs_by_id.setdefault(str(spec["id"]), spec)

    screened: list[dict[str, Any]] = []
    for spec in specs_by_id.values():
        per_shop: dict[str, dict[str, Any]] = {}
        for shop, frame in frames.items():
            try:
                per_shop[shop] = _screen_one_shop(frame, spec)
            except (KeyError, TypeError, ValueError) as exc:
                per_shop[shop] = {
                    "status": "unavailable",
                    "reason": str(exc),
                }
        screened.append(_aggregate_factor(spec, per_shop))

    screened.sort(key=lambda row: (int(row["priority"]), str(row["id"])))
    ideas = _unmeasurable_idea_rows()
    interesting = [
        row
        for row in screened
        if row["status"]
        in {"cross_shop_candidate", "shop_candidate", "provisional_candidate"}
    ]
    payload = {
        "at": _now(),
        "period": [start.isoformat(), end.isoformat()],
        "shops": list(shops),
        "mode": "screening_only_no_production_mutation",
        "label_note": (
            "high_setting_score/setting_scoreによる一次スクリーニング。"
            "多重比較・機種構成・稼働差を未統制のため採用根拠にはしない"
        ),
        "observed_columns": sorted(all_columns),
        "summary": {
            "screened": len(screened),
            "interesting": len(interesting),
            "cross_shop_candidates": sum(
                row["status"] == "cross_shop_candidate" for row in screened
            ),
            "shop_candidates": sum(
                row["status"] == "shop_candidate" for row in screened
            ),
            "provisional_candidates": sum(
                row["status"] == "provisional_candidate" for row in screened
            ),
            "unmeasurable_ideas": len(ideas),
        },
        "interesting": interesting,
        "screened_factors": screened,
        "unmeasurable_ideas": ideas,
    }
    if write:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        dated = REPORT_DIR / f"setting_factor_catalog_{end.strftime('%Y%m%d')}.yaml"
        for path in (dated, FACTOR_CATALOG_LATEST):
            with path.open("w", encoding="utf-8") as handle:
                yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
        payload["paths"] = {
            "latest": str(FACTOR_CATALOG_LATEST),
            "dated": str(dated),
        }
    return payload


def factor_queue_candidates(
    catalog: dict[str, Any],
    *,
    max_screen_candidates: int = 8,
) -> list[dict[str, Any]]:
    """研究キューへ載せる要因候補。すべて非実行・非採用。"""
    rows: list[dict[str, Any]] = []
    for row in list(catalog.get("interesting") or [])[:max_screen_candidates]:
        rows.append(
            {
                **row,
                "source": "daily_factor_discovery",
                "runnable": False,
                "manual_only": True,
                "observe": row.get("factor_id"),
            }
        )
    # 外部情報が必要な発想も忘れない。ただし毎日の実行枠は使わない。
    for row in catalog.get("unmeasurable_ideas") or []:
        rows.append(
            {
                **row,
                "source": "factor_idea_catalog",
                "runnable": False,
                "manual_only": True,
                "observe": ",".join(row.get("required_data") or []),
            }
        )
    return rows


def _slug(text: str) -> str:
    chars: list[str] = []
    for char in str(text).lower():
        if char.isalnum():
            chars.append(char)
        elif char in {" ", "/", "-", "_", "・"}:
            chars.append("_")
    value = "".join(chars).strip("_")
    while "__" in value:
        value = value.replace("__", "_")
    return value[:50] or "unknown"
