"""朝本命の当たり外れから、次の朝の座る／座らないを決める。

重みの自動採用ではない。出した本命を変えるだけ。
店ごとに独立。他店の理由でその店の座りを変えない。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.setting_improve import REPORT_DIR, _reason_tags

SIT_RULES_PATH = REPORT_DIR / "setting_sit_rules.yaml"

MIN_SHOP_JUDGED = 8
MIN_PATTERN_JUDGED = 5
MIN_ZERO_HIT_JUDGED = 3
DROP_GAP = 0.08
THIN_SHOP_MAX_PICKS = 1
THIN_SHOP_PRECISION = 0.28
THIN_SHOP_MIN_JUDGED = 12

# 数字がなくても落とす（絶対）。告知日まるごとの drop にはしない。
HARD_DROP: dict[str, str] = {
    "visit_pick": "来店本命は座らない",
    "collapsed_pick": "潰れ本命は座らない",
}

# 古い yaml の「告知日まるごと」は使わない
RETIRED_DROP_IDS = frozenset({"event_day"})

# 理由の組み合わせ → 座りルール（データ駆動。ハード落とす分は除く）
PATTERNS: dict[str, dict[str, str]] = {
    "island_only": {
        "plain": "島厚だけでは座らない",
        "sit": "島と台歴が重なったら座る",
    },
    "machine_only": {
        "plain": "機種の厚さだけでは座らない",
        "sit": "構造が重なったら座る",
    },
    "syuzai_pick": {
        "plain": "取材告知の本命は座らない",
        "sit": "取材以外の厚い台に座る",
    },
    "award_pick": {
        "plain": "アワード告知の本命は座らない",
        "sit": "アワード以外の厚い台に座る",
    },
    "calendar_event": {
        "plain": "定例イベント日の本命は座らない",
        "sit": "定例日以外の厚い台に座る",
    },
    "island_and_history": {
        "plain": "島と台歴が重なったら座る",
        "sit": "島と台歴が重なったら座る",
    },
}


def _as_features(features: dict[str, Any] | None) -> dict[str, Any]:
    return features if isinstance(features, dict) else {}


def _event_type(
    tags: set[str],
    features: dict[str, Any] | None = None,
    reasons: list[str] | tuple[str, ...] | None = None,
) -> str | None:
    feats = _as_features(features)
    raw = str(feats.get("ptown_event_type") or "").strip().lower()
    if raw in {"visitor", "syuzai", "award", "other"}:
        return raw
    joined = " ".join(str(r) for r in (reasons or []))
    if "来店" in tags or "来店" in joined:
        return "visitor"
    if "取材" in tags or "取材" in joined:
        return "syuzai"
    if "アワード" in tags or "アワード" in joined:
        return "award"
    if (
        "イベント" in tags
        or "告知" in joined
        or feats.get("calendar_event_day")
        or feats.get("event_day")
    ):
        return "calendar"
    return None


def _is_collapsed(
    reasons: list[str] | tuple[str, ...] | None,
    features: dict[str, Any] | None = None,
    note: str | None = None,
) -> bool:
    feats = _as_features(features)
    if feats.get("collapsed") is True:
        return True
    blob = " ".join(
        [
            str(note or ""),
            " ".join(str(r) for r in (reasons or [])),
            str(feats.get("setting_score_reason") or ""),
            str(feats.get("label_signal") or ""),
        ]
    )
    return "潰れ" in blob


def pick_patterns(
    reasons: list[str] | tuple[str, ...] | None,
    features: dict[str, Any] | None = None,
    note: str | None = None,
) -> set[str]:
    tags = set(_reason_tags(reasons or []))
    out: set[str] = set()
    if "島厚" in tags and "台歴厚" not in tags:
        out.add("island_only")
    if "島厚" in tags and "台歴厚" in tags:
        out.add("island_and_history")
    if "機種厚" in tags and "島厚" not in tags and "台歴厚" not in tags:
        out.add("machine_only")
    et = _event_type(tags, features, reasons)
    if et == "visitor":
        out.add("visit_pick")
    elif et == "syuzai":
        out.add("syuzai_pick")
    elif et == "award":
        out.add("award_pick")
    elif et == "calendar":
        out.add("calendar_event")
    elif et == "other":
        out.add("calendar_event")
    if _is_collapsed(reasons, features, note):
        out.add("collapsed_pick")
    return out


def pick_patterns_from_obj(p: Any) -> set[str]:
    reasons = getattr(p, "reasons", None)
    features = getattr(p, "features", None)
    note = getattr(p, "note", None)
    if reasons is None and isinstance(p, dict):
        reasons = p.get("reasons") or []
        features = p.get("features") or p.get("feats") or {}
        note = p.get("note")
    return pick_patterns(reasons, features, note)


def _now_stamp() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def _hard_drop_rows() -> list[dict[str, Any]]:
    return [
        {"id": pid, "plain": plain, "source": "hard"}
        for pid, plain in HARD_DROP.items()
    ]


def derive_sit_rules(board: dict[str, Any]) -> dict[str, Any]:
    """店ごとの直近朝本命から、落とす組み合わせ・優先する組み合わせを決める。"""
    shops_out: dict[str, Any] = {}
    for shop_key in board.get("shops") or (board.get("per_shop") or {}).keys():
        row = (board.get("per_shop") or {}).get(shop_key) or {}
        win = row.get("window") or {}
        shop_hits = int(win.get("hits") or 0)
        shop_judged = int(win.get("judged") or 0)
        overall = (shop_hits / shop_judged) if shop_judged else None
        counts: dict[str, list[int]] = {pid: [0, 0] for pid in PATTERNS}
        for day in row.get("days") or []:
            for m in day.get("marks") or []:
                if m.get("hit") is None:
                    continue
                hit = bool(m.get("hit"))
                for pid in pick_patterns(
                    m.get("reasons") or [],
                    m.get("features") or {},
                    m.get("note"),
                ):
                    if pid not in counts:
                        continue
                    counts[pid][1] += 1
                    if hit:
                        counts[pid][0] += 1
        drop: list[dict[str, Any]] = list(_hard_drop_rows())
        prefer: list[dict[str, Any]] = []
        max_picks: int | None = None
        if shop_judged >= MIN_SHOP_JUDGED and overall is not None:
            for pid, spec in PATTERNS.items():
                hits, judged = counts[pid]
                need = MIN_PATTERN_JUDGED
                if hits == 0:
                    need = MIN_ZERO_HIT_JUDGED
                if judged < need:
                    continue
                prec = hits / judged
                gap = overall - prec
                if pid != "island_and_history" and gap >= DROP_GAP:
                    drop.append(
                        {
                            "id": pid,
                            "plain": spec["plain"],
                            "hits": hits,
                            "judged": judged,
                            "precision": round(prec, 3),
                            "shop_hits": shop_hits,
                            "shop_judged": shop_judged,
                            "shop_precision": round(overall, 3),
                            "source": "scoreboard",
                        }
                    )
                if pid == "island_and_history" and prec >= overall + 0.05:
                    prefer.append(
                        {
                            "id": pid,
                            "plain": spec["sit"],
                            "hits": hits,
                            "judged": judged,
                            "precision": round(prec, 3),
                        }
                    )
            if shop_judged >= THIN_SHOP_MIN_JUDGED and overall < THIN_SHOP_PRECISION:
                max_picks = THIN_SHOP_MAX_PICKS
        hard_ids = set(HARD_DROP)
        data_drops = [d for d in drop if d.get("id") not in hard_ids]
        plains = [HARD_DROP[pid] for pid in HARD_DROP]
        plains.extend(str(d["plain"]) for d in data_drops if d.get("plain"))
        if max_picks == 1:
            plains.append(f"当たりが薄いので1台だけ座る（{shop_hits}/{shop_judged}）")
        if prefer and not data_drops:
            plains.extend(str(p["plain"]) for p in prefer if p.get("plain"))
        if shop_judged < MIN_SHOP_JUDGED:
            plains.append("採点が足りない。無理に座らない")
        elif not data_drops and not max_picks:
            plains.append("いまの出し方のまま（落とす根拠が足りない）")
        shops_out[shop_key] = {
            "name": row.get("short_name") or row.get("name") or shop_key,
            "plain": plains,
            "drop": drop,
            "prefer": prefer,
            "max_picks": max_picks,
            "shop_hits": shop_hits,
            "shop_judged": shop_judged,
        }
    return {
        "at": _now_stamp(),
        "as_of": board.get("as_of"),
        "yesterday": board.get("yesterday"),
        "goal": "昨日の理由で明日座る／座らないを変える。座る日の○率は最低50%",
        "shops": shops_out,
    }


def write_sit_rules(rules: dict[str, Any], path: Path | None = None) -> Path:
    dest = path or SIT_RULES_PATH
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        yaml.safe_dump(rules, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return dest


def load_sit_rules(path: Path | None = None) -> dict[str, Any]:
    src = path or SIT_RULES_PATH
    if not src.exists():
        return {}
    raw = yaml.safe_load(src.read_text(encoding="utf-8")) or {}
    return raw if isinstance(raw, dict) else {}


def shop_sit_rules(rules: dict[str, Any], shop_key: str) -> dict[str, Any]:
    shops = rules.get("shops") or {}
    row = shops.get(shop_key) or {}
    return row if isinstance(row, dict) else {}


def apply_sit_rules(
    picks: list[Any],
    shop_key: str,
    rules: dict[str, Any] | None = None,
) -> tuple[list[Any], list[tuple[Any, dict[str, Any]]], list[str]]:
    """本命候補から、その店で座らない組み合わせを落とす。"""
    rules = rules if rules is not None else load_sit_rules()
    shop = shop_sit_rules(rules, shop_key)
    drops = [
        d
        for d in (shop.get("drop") or [])
        if str(d.get("id") or "") not in RETIRED_DROP_IDS
    ]
    drop_by_id = {str(d.get("id")): d for d in drops if d.get("id")}
    for pid, plain in HARD_DROP.items():
        drop_by_id.setdefault(pid, {"id": pid, "plain": plain, "source": "hard"})
    prefers = {str(p.get("id")) for p in (shop.get("prefer") or []) if p.get("id")}
    plains = [str(x) for x in (shop.get("plain") or []) if x]
    for pid, plain in HARD_DROP.items():
        if plain not in plains:
            plains.insert(0, plain)
    max_picks = shop.get("max_picks")
    kept: list[Any] = []
    dropped: list[tuple[Any, dict[str, Any]]] = []
    for p in picks:
        pats = pick_patterns_from_obj(p)
        hit = next((drop_by_id[pid] for pid in pats if pid in drop_by_id), None)
        if hit is not None:
            dropped.append((p, hit))
        else:
            kept.append(p)
    if prefers:
        def _pref_key(p: Any) -> int:
            return 0 if prefers & pick_patterns_from_obj(p) else 1

        kept.sort(key=_pref_key)
    if isinstance(max_picks, int) and max_picks > 0 and len(kept) > max_picks:
        thin_rule = {
            "id": "thin_shop",
            "plain": next(
                (x for x in plains if "1台" in x),
                "1台だけ座る",
            ),
        }
        for extra in kept[max_picks:]:
            dropped.append((extra, thin_rule))
        kept = kept[:max_picks]
    return kept, dropped, plains
