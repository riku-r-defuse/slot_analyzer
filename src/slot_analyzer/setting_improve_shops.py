"""設置研究対象店の自動昇格。

base（常時）+ candidates（データが溜まったら setting_improve へ昇格）。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.config import CONFIG_DIR, PROJECT_ROOT

ROLLOUT_PATH = CONFIG_DIR / "shop_rollout.yaml"
PROMOTE_LOG = PROJECT_ROOT / "data" / "reports" / "setting_improve_promotions.yaml"

_DEFAULT_AUTO = {
    "min_enriched_days": 14,
    "lookback_days": 7,
    "min_usable_days": 5,
    "allow_label_provisional": True,
    "deny_label_fail": True,
}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _load_rollout_raw(path: Path | None = None) -> dict[str, Any]:
    p = path or ROLLOUT_PATH
    if not p.exists():
        return {}
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return raw if isinstance(raw, dict) else {}


def load_improve_rollout(path: Path | None = None) -> dict[str, Any]:
    raw = _load_rollout_raw(path)
    auto = dict(_DEFAULT_AUTO)
    auto_raw = raw.get("setting_improve_auto") or {}
    if isinstance(auto_raw, dict):
        auto.update(auto_raw)
    return {
        "base": [str(x) for x in (raw.get("setting_improve") or [])],
        "candidates": [str(x) for x in (raw.get("setting_improve_candidates") or [])],
        "auto": auto,
        "path": path or ROLLOUT_PATH,
    }


def enriched_day_count(shop_key: str) -> int:
    from slot_analyzer.setting_dai_pred import load_enriched

    df = load_enriched(shop_key)
    if df is None or df.empty or "date" not in df.columns:
        return 0
    return int(df["date"].dropna().nunique())


def shop_ready_for_improve(
    shop_key: str,
    *,
    as_of: date | None = None,
    auto: dict[str, Any] | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """候補店が研究ループに入れてよいか。"""
    cfg = {**_DEFAULT_AUTO, **(auto or {})}
    as_of = as_of or (date.today() - timedelta(days=1))
    n_days = enriched_day_count(shop_key)
    min_days = int(cfg.get("min_enriched_days") or 14)
    detail: dict[str, Any] = {"shop_key": shop_key, "enriched_days": n_days}
    if n_days < min_days:
        return False, f"データ日数不足 ({n_days}/{min_days}日)", detail

    from slot_analyzer.setting_research import assert_label_health

    lookback = int(cfg.get("lookback_days") or 7)
    gate = assert_label_health(
        shops=(shop_key,),
        as_of=as_of,
        lookback_days=lookback,
    )
    status = str(gate.get("status") or "fail")
    per = (gate.get("per_shop") or {}).get(shop_key) or {}
    usable = int(per.get("usable_days") or 0)
    min_usable = int(cfg.get("min_usable_days") or 5)
    detail.update(
        {
            "label_status": status,
            "usable_days": usable,
            "checked_days": per.get("checked_days"),
        }
    )
    if bool(cfg.get("deny_label_fail", True)) and status == "fail":
        return False, f"ラベルゲート FAIL（usable={usable}）", detail
    if status == "provisional" and not bool(cfg.get("allow_label_provisional", True)):
        return False, "ラベル暫定は未許可", detail
    if usable < min_usable:
        return False, f"計測可能日が不足 ({usable}/{min_usable}日)", detail
    return True, f"ready (days={n_days}, label={status}, usable={usable})", detail


def _save_rollout_lists(
    *,
    base: list[str],
    candidates: list[str],
    path: Path,
) -> None:
    raw = _load_rollout_raw(path)
    raw["setting_improve"] = list(base)
    raw["setting_improve_candidates"] = list(candidates)
    if "setting_improve_auto" not in raw:
        raw["setting_improve_auto"] = dict(_DEFAULT_AUTO)
    header = (
        "# 日次台データ取得の対象店舗キュー。\n"
        "# setting_improve = 設置研究の本線。\n"
        "# setting_improve_candidates = データが溜まったら自動で setting_improve へ昇格。\n"
        "# setting_improve_auto = 昇格条件。\n\n"
    )
    body = yaml.safe_dump(raw, allow_unicode=True, sort_keys=False)
    path.write_text(header + body, encoding="utf-8")


def _append_promote_log(entries: list[dict[str, Any]]) -> None:
    if not entries:
        return
    PROMOTE_LOG.parent.mkdir(parents=True, exist_ok=True)
    prev: list[Any] = []
    if PROMOTE_LOG.exists():
        loaded = yaml.safe_load(PROMOTE_LOG.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            prev = loaded
    prev.extend(entries)
    PROMOTE_LOG.write_text(
        yaml.safe_dump(prev[-50:], allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def resolve_setting_improve_shops(
    *,
    as_of: date | None = None,
    persist: bool = True,
    notify: bool = False,
    path: Path | None = None,
) -> dict[str, Any]:
    """研究対象店を解決。条件を満たした候補は本線へ昇格（永続化）。"""
    rollout = load_improve_rollout(path)
    base = list(rollout["base"])
    candidates = list(rollout["candidates"])
    auto = rollout["auto"]
    as_of = as_of or (date.today() - timedelta(days=1))

    if not base:
        base = [
            "super_dome_shinhorikawa",
            "entertainment_omega_teramachi",
        ]

    pending: list[dict[str, Any]] = []
    newly: list[str] = []
    still_candidates: list[str] = []
    for shop in candidates:
        if shop in base:
            continue
        ok, reason, detail = shop_ready_for_improve(shop, as_of=as_of, auto=auto)
        row = {"shop_key": shop, "ready": ok, "reason": reason, **detail}
        if ok:
            base.append(shop)
            newly.append(shop)
            pending.append(row)
        else:
            still_candidates.append(shop)
            pending.append(row)

    seen: set[str] = set()
    shops: list[str] = []
    for s in base:
        if s not in seen:
            seen.add(s)
            shops.append(s)

    if persist and newly:
        _save_rollout_lists(
            base=shops,
            candidates=still_candidates,
            path=rollout["path"],
        )
        _append_promote_log(
            [
                {
                    "at": _now(),
                    "shop_key": s,
                    "as_of": as_of.isoformat(),
                    "action": "promoted_to_setting_improve",
                }
                for s in newly
            ]
        )
        if notify:
            try:
                from slot_analyzer.daily_fetch_report import shop_label
                from slot_analyzer.discord_notify import send_discord_message

                names = " / ".join(shop_label(s) for s in newly)
                send_discord_message(
                    f"【設置研究】対象店を自動追加しました\n・{names}\n"
                    f"条件: データ{int(auto.get('min_enriched_days') or 14)}日以上＋ラベルがFAILでない\n"
                    "これ以降の日次研究に入ります",
                    channel="setting",
                    username="setting_research",
                )
            except Exception:  # noqa: BLE001
                pass

    return {
        "shops": tuple(shops),
        "newly_promoted": newly,
        "candidates_left": still_candidates,
        "pending": pending,
        "as_of": as_of.isoformat(),
        "persisted": bool(persist and newly),
    }
