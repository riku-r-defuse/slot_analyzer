# -*- coding: utf-8 -*-
"""RCAからバンク外の重み組み合わせ仮説を自動発明する。

既存 HYPOTHESIS_BANK は単機能の上げ下げ中心。
ここは「過大特徴を弱め＋過小特徴を強め」など、未登録の組み合わせを作る。
"""
from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.setting_dai_pred import ScoreWeights
from slot_analyzer.setting_improve import REPORT_DIR

INVENTIONS_PATH = REPORT_DIR / "setting_hypothesis_inventions.yaml"

# 特徴名 → 動かす重みキーと方向（weaken=乗算<1, strengthen=乗算>1）
_FEATURE_KNOBS: dict[str, tuple[tuple[str, str, float], ...]] = {
    "島厚": (
        ("island_mult", "weaken", 0.72),
        ("island_mult", "strengthen", 1.22),
        ("island_max", "weaken", 0.78),
        ("island_max", "strengthen", 1.12),
    ),
    "機種厚": (
        ("machine_mult", "weaken", 0.68),
        ("machine_mult", "strengthen", 1.28),
        ("machine_max", "weaken", 0.78),
        ("machine_max", "strengthen", 1.15),
    ),
    "台歴厚": (
        ("dai_mult", "weaken", 0.72),
        ("dai_mult", "strengthen", 1.25),
        ("dai_max", "weaken", 0.80),
        ("dai_max", "strengthen", 1.12),
    ),
    "末尾": (
        ("tail_mult", "weaken", 0.62),
        ("tail_mult", "strengthen", 1.35),
        ("tail_max", "weaken", 0.75),
        ("tail_max", "strengthen", 1.20),
    ),
    "前日補助": (
        ("prev_score_mult", "weaken", 0.55),
        ("prev_score_mult", "strengthen", 1.45),
        ("prev_high_bonus", "weaken", 0.40),
        ("prev_high_bonus", "strengthen", 1.35),
    ),
    "前日高設定ボーナス": (
        ("prev_high_bonus", "weaken", 0.40),
        ("prev_high_bonus", "strengthen", 1.40),
    ),
    "イベント": (
        ("calendar_event_boost", "weaken", 0.0),  # special: set absolute via factor 0
        ("calendar_event_boost", "strengthen", 1.40),
        ("ptown_boost_scale", "weaken", 0.55),
        ("ptown_boost_scale", "strengthen", 1.25),
    ),
    "前日差枚": (
        ("prev_diff_ge_2000", "soften", 0.45),  # penalties are negative; soften = *0.45 toward 0
        ("prev_diff_ge_1000", "soften", 0.45),
        ("prev_diff_ge_2000", "harden", 1.30),
        ("prev_diff_ge_1000", "harden", 1.30),
    ),
}

_FEATURE_JA = {
    "島厚": "島",
    "機種厚": "機種",
    "台歴厚": "台歴",
    "末尾": "末尾",
    "前日補助": "据置",
    "前日高設定ボーナス": "据置高",
    "イベント": "イベント",
    "前日差枚": "前日差枚",
}

# バンクに既にある単発と重複しやすい組み合わせは発明しない（署名で除外）
_BANK_LIKE_SIGNATURES = {
    frozenset({("island_mult", 0.7), ("island_max", 0.75)}),  # approx weaken_island
}


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def invention_id_from_deltas(deltas: dict[str, float]) -> str:
    payload = "|".join(f"{k}={deltas[k]:.4f}" for k in sorted(deltas))
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:10]
    return f"invent_{digest}"


def load_inventions(path: Path | None = None) -> dict[str, dict[str, Any]]:
    p = path or INVENTIONS_PATH
    if not p.exists():
        return {}
    with p.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or []
    if not isinstance(raw, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in raw:
        if isinstance(row, dict) and row.get("id"):
            out[str(row["id"])] = row
    return out


def save_inventions(rows: list[dict[str, Any]], path: Path | None = None) -> Path:
    p = path or INVENTIONS_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    # merge by id
    existing = load_inventions(p)
    for row in rows:
        existing[str(row["id"])] = row
    ordered = sorted(existing.values(), key=lambda r: str(r.get("id")))
    with p.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(ordered, handle, allow_unicode=True, sort_keys=False)
    return p


def is_invention_id(hid: str) -> bool:
    return hid.startswith("invent_")


def get_invention(hid: str, path: Path | None = None) -> dict[str, Any] | None:
    return load_inventions(path).get(hid)


def apply_weight_deltas(base: ScoreWeights, deltas: dict[str, float]) -> ScoreWeights:
    """deltas は各フィールドへの乗数（calendar_event_boost の 0.0 は 0 固定）。"""
    kwargs: dict[str, float] = {}
    fields = ScoreWeights.__dataclass_fields__
    for key, factor in deltas.items():
        if key not in fields:
            continue
        cur = float(getattr(base, key))
        if key == "calendar_event_boost" and factor == 0.0:
            kwargs[key] = 0.0
            continue
        # 負のペナルティ（prev_diff_*）も乗算で強弱
        nxt = cur * float(factor)
        kwargs[key] = _clamp_field(key, nxt)
    if not kwargs:
        return base
    return replace(base, **kwargs)


def _clamp_field(key: str, value: float) -> float:
    bounds = {
        "tail_mult": (0.05, 1.5),
        "tail_max": (2.0, 14.0),
        "island_mult": (0.2, 2.5),
        "island_max": (6.0, 32.0),
        "machine_mult": (0.2, 2.5),
        "machine_max": (6.0, 30.0),
        "dai_mult": (0.2, 2.5),
        "dai_max": (6.0, 30.0),
        "prev_score_mult": (0.0, 0.30),
        "prev_high_bonus": (0.0, 8.0),
        "prev_diff_ge_2000": (-16.0, 0.0),
        "prev_diff_ge_1000": (-8.0, 0.0),
        "calendar_event_boost": (0.0, 8.0),
        "ptown_boost_scale": (0.0, 1.8),
        "identifiability_machine_trust": (0.0, 1.0),
        "identifiability_scale_floor": (0.0, 0.9),
    }
    lo, hi = bounds.get(key, (None, None))
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def _knobs_for(feature: str, direction: str) -> dict[str, float]:
    deltas: dict[str, float] = {}
    for key, direc, factor in _FEATURE_KNOBS.get(feature, ()):
        if direc != direction:
            continue
        # 同じキーが複数ある場合は後勝ちでよい（max/mult 両方）
        deltas[key] = factor
    return deltas


def _title_for(parts: list[tuple[str, str]]) -> str:
    bits = []
    for feat, direc in parts:
        ja = _FEATURE_JA.get(feat, feat)
        if direc == "weaken":
            bits.append(f"{ja}↓")
        elif direc == "strengthen":
            bits.append(f"{ja}↑")
        elif direc == "soften":
            bits.append(f"{ja}緩和")
        else:
            bits.append(f"{ja}強化")
    return "発明: " + "＋".join(bits)


def invent_weight_hypotheses(
    *,
    overdriven: list[tuple[str, int]],
    underdriven: list[tuple[str, int]],
    max_inventions: int = 4,
    already_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """過大/過小特徴から組み合わせ仮説を最大 max_inventions 個作る。"""
    already = set(already_ids or ())
    over_feats = [str(f) for f, _ in overdriven if str(f) in _FEATURE_KNOBS][:4]
    under_feats = [str(f) for f, _ in underdriven if str(f) in _FEATURE_KNOBS][:4]

    candidates: list[tuple[int, list[tuple[str, str]], dict[str, float]]] = []

    # 1) 過大を弱め ＋ 過小を強め（本命の発明）
    for of in over_feats:
        for uf in under_feats:
            if of == uf:
                continue
            o_dir = "soften" if of == "前日差枚" else "weaken"
            u_dir = "harden" if uf == "前日差枚" else "strengthen"
            deltas = {**_knobs_for(of, o_dir), **_knobs_for(uf, u_dir)}
            if len(deltas) < 2:
                continue
            candidates.append((12, [(of, o_dir), (uf, u_dir)], deltas))

    # 2) 過大2つを同時に弱め
    for i, a in enumerate(over_feats):
        for b in over_feats[i + 1 :]:
            a_dir = "soften" if a == "前日差枚" else "weaken"
            b_dir = "soften" if b == "前日差枚" else "weaken"
            deltas = {**_knobs_for(a, a_dir), **_knobs_for(b, b_dir)}
            if len(deltas) < 2:
                continue
            candidates.append((18, [(a, a_dir), (b, b_dir)], deltas))

    # 3) 過小2つを同時に強め
    for i, a in enumerate(under_feats):
        for b in under_feats[i + 1 :]:
            a_dir = "harden" if a == "前日差枚" else "strengthen"
            b_dir = "harden" if b == "前日差枚" else "strengthen"
            deltas = {**_knobs_for(a, a_dir), **_knobs_for(b, b_dir)}
            if len(deltas) < 2:
                continue
            candidates.append((22, [(a, a_dir), (b, b_dir)], deltas))

    # 特徴が片方しかないとき: 単特徴の「強弱同時（mult+max）」でも組み合わせになるが
    # バンク単発と近いので、過大のみなら別特徴とイベント交絡を足す
    if not candidates and over_feats:
        of = over_feats[0]
        o_dir = "soften" if of == "前日差枚" else "weaken"
        # イベント弱めを交絡候補として足す
        extra = "イベント" if of != "イベント" else "島厚"
        e_dir = "weaken"
        deltas = {**_knobs_for(of, o_dir), **_knobs_for(extra, e_dir)}
        if len(deltas) >= 2:
            candidates.append((25, [(of, o_dir), (extra, e_dir)], deltas))

    out: list[dict[str, Any]] = []
    seen_sig: set[frozenset[tuple[str, float]]] = set(_BANK_LIKE_SIGNATURES)

    for priority, parts, deltas in sorted(candidates, key=lambda x: x[0]):
        if len(out) >= max_inventions:
            break
        # 丸めて署名
        rounded = {k: round(float(v), 4) for k, v in deltas.items()}
        sig = frozenset((k, rounded[k]) for k in rounded)
        if sig in seen_sig:
            continue
        hid = invention_id_from_deltas(rounded)
        if hid in already:
            continue
        seen_sig.add(sig)
        already.add(hid)
        out.append(
            {
                "id": hid,
                "title": _title_for(parts),
                "deltas": rounded,
                "source_features": [p[0] for p in parts],
                "directions": [p[1] for p in parts],
                "priority": 35 + min(priority, 20),
                "kind": "weight_invention",
                "created_at": _now(),
                "rca_snapshot": {
                    "overdriven": list(overdriven)[:6],
                    "underdriven": list(underdriven)[:6],
                },
                "provenance": {
                    "source": "auto_invent",
                    "confidence": "medium",
                    "note": "RCA過大/過小特徴から組み合わせ発明",
                },
                "falsify": [
                    "他店でも改善すること",
                    "後半ホールドアウトでも改善すること",
                ],
                "alt_explanations": [
                    "単機能仮説の足し算で偶然当たった",
                    "期間交絡",
                ],
            }
        )
    return out


def invent_candidates_from_rca(
    *,
    overdriven: list[tuple[str, int]],
    underdriven: list[tuple[str, int]],
    max_inventions: int = 4,
    already_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """重み発明に加え、将来の feature_spec ヒントを返す（runnable は呼び出し側）。"""
    weights = invent_weight_hypotheses(
        overdriven=overdriven,
        underdriven=underdriven,
        max_inventions=max_inventions,
        already_ids=already_ids,
    )
    extras: list[dict[str, Any]] = []
    # 島が過大なら「島前提」の検証候補
    over_names = {str(f) for f, _ in overdriven}
    if "島厚" in over_names:
        extras.append(
            {
                "id": "premise_test_island_means_allocation",
                "title": "前提検証: 島厚は店の配分意図を表す",
                "kind": "premise_test",
                "runnable": False,
                "manual_only": True,
                "priority": 55,
                "depends_premises": ["island_means_allocation"],
                "observe": "島厚",
                "falsify": [
                    "店別ホールドアウトで島厚リフトが消える",
                    "機種入れ替え後に島効果が消える",
                ],
                "provenance": {
                    "source": "auto_invent_premise",
                    "confidence": "low",
                },
                "created_at": _now(),
            }
        )
    if "機種厚" in over_names or "機種厚" in {str(f) for f, _ in underdriven}:
        extras.append(
            {
                "id": "feature_spec_identifiability_trust",
                "title": "研究候補: 設定判別力で機種厚の信頼度を変える",
                "kind": "feature_spec",
                "runnable": False,
                "manual_only": True,
                "priority": 45,
                "observe": "設定判別力,機種厚",
                "depends_premises": ["theory_identifiable", "machine_thickness_reproducible"],
                "falsify": [
                    "判別力で縮めてもリフトが改善しない",
                    "ホールドアウトで消える",
                ],
                "provenance": {
                    "source": "auto_invent_feature",
                    "confidence": "medium",
                    "note": "実装済みの enable_identifiability_machine_trust と対になる研究メモ",
                },
                "created_at": _now(),
            }
        )
    return weights + extras


def invent_and_persist_from_rca(
    *,
    overdriven: list[tuple[str, int]],
    underdriven: list[tuple[str, int]],
    max_inventions: int = 4,
) -> list[dict[str, Any]]:
    # 同じ RCA なら同じ invent_id になる。既存保存分もキューに再投入する。
    invented = invent_candidates_from_rca(
        overdriven=overdriven,
        underdriven=underdriven,
        max_inventions=max_inventions,
        already_ids=set(),
    )
    persistable = [r for r in invented if r.get("kind") == "weight_invention"]
    if persistable:
        save_inventions(persistable)
    return invented
