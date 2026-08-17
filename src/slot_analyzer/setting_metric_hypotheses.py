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


PRIMARY_HEALTH_SHOP = "super_dome_shinhorikawa"


def _shop_series(metrics_by_shop: dict[str, dict[str, Any]]) -> tuple[list[float], list[float], list[float]]:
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
    return precs, bases, lifts


def metric_health_score(
    metrics_by_shop: dict[str, dict[str, Any]],
    *,
    eval_cfg: EvalMetricConfig,
    primary_shop: str | None = None,
) -> dict[str, Any]:
    """指標の健全度。渡された店だけを見る。店間ギャップは減点しない。

    - 主店の base_high_rate が健全帯に近い
    - 主店がうますぎ設定率でない
    - 主店の lift が極端に壊れない
    """
    all_precs, all_bases, _all_lifts = _shop_series(metrics_by_shop)
    if not all_precs and not all_bases:
        return {"score": 0.0, "shop_gap": None, "suspicious_shops": 0}

    shop_gap = (max(all_precs) - min(all_precs)) if len(all_precs) >= 2 else 0.0
    suspicious_all = sum(
        1 for b in all_bases if b >= float(eval_cfg.suspicious_base_rate)
    )

    focus = (
        {primary_shop: metrics_by_shop[primary_shop]}
        if primary_shop and primary_shop in metrics_by_shop
        else metrics_by_shop
    )
    precs, bases, lifts = _shop_series(focus)
    suspicious = sum(1 for b in bases if b >= float(eval_cfg.suspicious_base_rate))
    lo, hi = float(eval_cfg.healthy_base_lo), float(eval_cfg.healthy_base_hi)
    in_band = sum(1 for b in bases if lo <= b <= hi)
    band_rate = (in_band / len(bases)) if bases else 0.0
    avg_lift = (sum(lifts) / len(lifts)) if lifts else 1.0
    lift_term = max(0.0, min(1.5, avg_lift)) / 1.5

    # 0..100 目安。店間 gap は店癖なので減点しない
    score = 100.0
    score -= suspicious * 18.0
    score -= (1.0 - band_rate) * 25.0
    score += (lift_term - 0.5) * 10.0
    return {
        "score": round(score, 2),
        "shop_gap": round(shop_gap, 4) if all_precs else None,
        "suspicious_shops": suspicious_all,
        "band_rate": round(band_rate, 3),
        "avg_lift": round(avg_lift, 4) if lifts else None,
        "scored_shop": next(iter(focus.keys())) if len(focus) == 1 else None,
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
