"""当たり判定・評価指標の仮説バンクと健全度スコア。

重み実験とは別に、指標そのものを探索→ホールドアウトで試し、
通過したら setting_eval_metrics.yaml を自動更新する。
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from slot_analyzer.setting_dai_pred import EvalMetricConfig

METRIC_HYPOTHESIS_BANK: dict[str, dict[str, Any]] = {
    "metric_exclude_collapsed": {
        "title": "潰れ機種を当たり判定から外す",
        "kind": "metric",
        "apply": lambda c: replace(c, exclude_collapsed_machines=True),
    },
    "metric_use_identifiability": {
        "title": "設定判別力が低い機種をラベルから外す",
        "kind": "metric",
        "apply": lambda c: replace(c, use_identifiability=True),
        "depends_premises": ["theory_identifiable"],
        "falsify": [
            "店別リフトが改善しないなら判別力ゲートが厳しすぎる",
            "ホールドアウトで悪化したら期間交絡",
        ],
    },
    "metric_stricter_quantile": {
        "title": "高設定ラベルを厳しくする（上位を絞る）",
        "kind": "metric",
        "apply": lambda c: replace(
            c, high_quantile=min(0.95, float(c.high_quantile) + 0.05)
        ),
    },
    "metric_relax_collapse_cap": {
        "title": "潰れ判定を緩めて機種別閾値を増やす",
        "kind": "metric",
        "apply": lambda c: replace(
            c, collapse_top_rate=min(0.45, float(c.collapse_top_rate) + 0.10)
        ),
    },
    "metric_prefer_lift": {
        "title": "改善判定を精度％よりリフト優先にする",
        "kind": "metric",
        "apply": lambda c: replace(c, primary_objective="lift"),
    },
    "metric_lower_suspicious_cap": {
        "title": "うますぎ判定の基準を厳しくする",
        "kind": "metric",
        "apply": lambda c: replace(
            c, suspicious_base_rate=max(0.22, float(c.suspicious_base_rate) - 0.05)
        ),
    },
}


def is_metric_hypothesis(hid: str) -> bool:
    return hid in METRIC_HYPOTHESIS_BANK


def apply_metric_hypothesis(hid: str, base: EvalMetricConfig) -> EvalMetricConfig | None:
    spec = METRIC_HYPOTHESIS_BANK.get(hid)
    if not spec:
        return None
    return spec["apply"](base)


def metric_health_score(
    metrics_by_shop: dict[str, dict[str, Any]],
    *,
    eval_cfg: EvalMetricConfig,
) -> dict[str, Any]:
    """指標の健全度。高いほど「信じやすい指標」。

    - 店間の精度ギャップが小さい
    - base_high_rate が健全帯に近い
    - うますぎ店が少ない
    - lift が極端に壊れない
    """
    precs: list[float] = []
    bases: list[float] = []
    lifts: list[float] = []
    for m in metrics_by_shop.values():
        p = m.get("precision")
        b = m.get("base_high_rate")
        lit = m.get("lift")
        if isinstance(p, (int, float)):
            precs.append(float(p))
        if isinstance(b, (int, float)):
            bases.append(float(b))
        if isinstance(lit, (int, float)):
            lifts.append(float(lit))

    if not precs and not bases:
        return {"score": 0.0, "shop_gap": None, "suspicious_shops": 0}

    shop_gap = (max(precs) - min(precs)) if len(precs) >= 2 else 0.0
    suspicious = sum(1 for b in bases if b >= float(eval_cfg.suspicious_base_rate))
    lo, hi = float(eval_cfg.healthy_base_lo), float(eval_cfg.healthy_base_hi)
    in_band = 0
    for b in bases:
        if lo <= b <= hi:
            in_band += 1
        else:
            # 距離ペナルティは score 側で
            pass
    band_rate = (in_band / len(bases)) if bases else 0.0
    avg_lift = (sum(lifts) / len(lifts)) if lifts else 1.0
    lift_term = max(0.0, min(1.5, avg_lift)) / 1.5

    # 0..100 目安
    score = 100.0
    score -= min(40.0, shop_gap * 100.0)  # gap 0.4 → -40
    score -= suspicious * 18.0
    score -= (1.0 - band_rate) * 25.0
    score += (lift_term - 0.5) * 10.0
    return {
        "score": round(score, 2),
        "shop_gap": round(shop_gap, 4) if precs else None,
        "suspicious_shops": suspicious,
        "band_rate": round(band_rate, 3),
        "avg_lift": round(avg_lift, 4) if lifts else None,
    }


def metric_improved(
    before_health: dict[str, Any],
    after_health: dict[str, Any],
    *,
    min_gain: float = 1.0,
) -> tuple[bool, bool]:
    """(非悪化, 実質改善)。"""
    bs = float(before_health.get("score") or 0.0)
    as_ = float(after_health.get("score") or 0.0)
    ok = as_ + 1e-9 >= bs - 0.5  # わずかな悪化は許容しないが測定誤差は見る
    gain = as_ > bs + min_gain
    return ok, gain
