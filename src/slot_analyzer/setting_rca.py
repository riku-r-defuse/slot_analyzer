"""設置狙いの原因追求（RCA）と因果実験ループ.

1. 寄与分解: どの特徴が何点で誤ランクしたか
2. 当たった台との差分比較
3. ラベル健全性（欠損・相対スコア潰れ）
4. 店日の難易度（予測ミスか当たりづらい日か）
5. 仮説1つ → backtest → 採用/却下
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import yaml

from slot_analyzer.config import load_config
from slot_analyzer.setting_dai_pred import (
    HIGH_SCORE,
    ScoreWeights,
    apply_machine_is_high,
    day_data_quality,
    evaluate_range_metrics,
    load_enriched,
    load_eval_metrics,
    load_score_weights,
    machine_high_label_config,
    predict_all_scored,
    predict_shop_dais,
    resolve_label_signal,
    save_score_weights,
    shop_weights_path,
    verify_picks,
)
from slot_analyzer.setting_improve import DEFAULT_IMPROVE_SHOPS, REPORT_DIR

WEEKDAY_JP = ("月", "火", "水", "木", "金", "土", "日")
EXPERIMENT_LOG = REPORT_DIR / "setting_causal_experiments.yaml"

# 潰れ機種が対象台のこの割合を超えたらラベル欠陥として扱う（未満は被覆率の制約）
COLLAPSED_IMPACT_SHARE = 0.35


HypothesisFn = Callable[[ScoreWeights], ScoreWeights]


def _history(df, business_date: date):
    return df[df["date"] < business_date].copy()


def _fmt_contrib(contrib: dict[str, float] | None, *, top: int = 4) -> str:
    if not contrib:
        return "-"
    items = sorted(contrib.items(), key=lambda x: abs(x[1]), reverse=True)
    parts = [f"{k}{v:+.1f}" for k, v in items[:top] if abs(v) >= 0.05]
    return ", ".join(parts) if parts else "-"


def _contrib_delta(
    miss: dict[str, float] | None,
    hit: dict[str, float] | None,
) -> list[tuple[str, float]]:
    keys = set(miss or {}) | set(hit or {})
    deltas = []
    for k in keys:
        d = float((miss or {}).get(k, 0.0)) - float((hit or {}).get(k, 0.0))
        if abs(d) >= 0.5:
            deltas.append((k, d))
    deltas.sort(key=lambda x: abs(x[1]), reverse=True)
    return deltas


def diagnose_label_health(
    shop_key: str,
    business_date: date,
) -> dict[str, Any]:
    """ラベルが壊れていないか。

    低回転でスコアを出さない台は「欠損問題」に数えない（意図的スキップ）。
    問題にするのは詳細未取得・相対スコア潰れなど。
    """
    df = load_enriched(shop_key)
    if df.empty:
        return {"ok": False, "reason": "enrichedなし"}
    hist = _history(df, business_date)
    day = df[df["date"] == business_date].copy()
    if day.empty:
        return {"ok": False, "reason": "当日データなし", "missing_rate": 1.0}
    quality = day_data_quality(df, business_date)

    cfg = machine_high_label_config(hist)
    day = apply_machine_is_high(day, cfg)
    n = len(day)
    score = day.get("setting_score")
    reason_col = day["setting_score_reason"] if "setting_score_reason" in day.columns else None
    conf_col = day["confidence"] if "confidence" in day.columns else None

    no_detail = 0
    low_games = 0
    other_unscored = 0
    if score is not None:
        for i, val in score.items():
            if val == val:  # not NaN
                continue
            reason = str(reason_col.loc[i]) if reason_col is not None else ""
            conf = str(conf_col.loc[i]) if conf_col is not None else ""
            if reason == "no_detail" or conf == "none":
                no_detail += 1
            elif reason == "low_games" or conf == "low":
                low_games += 1
            else:
                other_unscored += 1

    scored = day[score.notna()] if score is not None else day.iloc[0:0]
    n_scored = len(scored)
    high_rate = (
        float(scored["is_high"].mean())
        if n_scored > 0 and "is_high" in scored.columns
        else None
    )

    # ラベル信号でも閾値が作れない機種（本当に潰れている）
    collapsed: list[str] = []
    if "cd_kisyu" in hist.columns:
        for kisyu, g in hist.groupby("cd_kisyu"):
            key = str(kisyu)
            scored_n = int(pd.to_numeric(g.get("setting_score"), errors="coerce").notna().sum())
            if scored_n < 25:
                continue
            if key in cfg.thresholds:
                continue
            signal_name, series = resolve_label_signal(g)
            s = pd.to_numeric(series, errors="coerce").dropna()
            if len(s) < 25:
                continue
            top_rate = float((s >= float(s.max())).mean()) if len(s) else 1.0
            name = ""
            if "machine_name" in g.columns and not g["machine_name"].isna().all():
                name = str(g["machine_name"].dropna().iloc[0])[:20]
            collapsed.append(
                f"{name or key}(signal={signal_name},top率{top_rate:.0%})"
            )

    fallback_share = 0.0
    if n_scored > 0 and "cd_kisyu" in scored.columns:
        used_fb = scored["cd_kisyu"].map(lambda k: str(k) not in cfg.thresholds)
        fallback_share = float(used_fb.mean())

    issues: list[str] = []
    # 低回転(low_games)は無視。詳細取りこぼしは「取得品質」であってラベル定義の壊れではない
    day_quality = str(quality.get("quality") or "good")
    if day_quality != "good":
        issues.append(f"取得品質{day_quality}: {quality.get('reason')}")
    if high_rate is not None and high_rate >= 0.45:
        issues.append(f"高設定ラベル率が高すぎ({high_rate:.0%})→相対定義崩れ疑い")
    if high_rate is not None and n_scored >= 20 and high_rate <= 0.02:
        issues.append(f"高設定ラベル率が極低({high_rate:.0%})→当たりづらい or 閾値厳しすぎ")
    # 潰れ機種は「ラベルを付けられない範囲」。影響が小さいうちは欠陥でなく被覆率の話
    if collapsed and fallback_share >= COLLAPSED_IMPACT_SHARE:
        issues.append(
            f"ラベル信号でも潰れ機種{len(collapsed)}(対象の{fallback_share:.0%}): "
            f"{', '.join(collapsed[:3])}"
        )
    if fallback_share >= 0.4:
        issues.append(f"フォールバック閾値依存が強い({fallback_share:.0%})")

    return {
        "ok": not issues,
        "n": n,
        "n_scored": n_scored,
        "missing": no_detail + low_games + other_unscored,
        "no_detail": no_detail,
        "low_games_ignored": low_games,
        "other_unscored": other_unscored,
        "missing_rate": (no_detail + other_unscored) / max(n, 1),
        "low_games_rate": low_games / max(n, 1),
        "high_rate": high_rate,
        "fallback_share": fallback_share,
        "collapsed_machines": collapsed[:8],
        "collapsed_impact_share": round(fallback_share, 4),
        "day_quality": day_quality,
        "usable_for_metrics": day_quality == "good",
        "issues": issues,
    }


def diagnose_day_difficulty(
    shop_key: str,
    business_date: date,
    *,
    lookback_days: int = 28,
) -> dict[str, Any]:
    """店全体が高設定日だったか（当たりやすさ）。"""
    df = load_enriched(shop_key)
    if df.empty:
        return {"label": "unknown", "day_high_rate": None, "period_high_rate": None}

    hist = _history(df, business_date)
    cfg = machine_high_label_config(hist)
    day = apply_machine_is_high(df[df["date"] == business_date].copy(), cfg)
    if day.empty:
        return {
            "label": "no_data",
            "day_high_rate": None,
            "period_high_rate": None,
            "note": "当日データなし→採点不能",
        }

    day_scored = day[day["setting_score"].notna()] if "setting_score" in day.columns else day
    if day_scored.empty:
        return {
            "label": "no_scored",
            "day_high_rate": None,
            "period_high_rate": None,
            "note": "採点可能台なし（低回転のみ）→この日は無視",
        }
    day_rate = float(day_scored["is_high"].mean())
    start = business_date - timedelta(days=lookback_days)
    period = df[(df["date"] >= start) & (df["date"] < business_date)].copy()
    if period.empty:
        period_rate = day_rate
    else:
        # 日ごとの閾値は粗いが、期間平均の目安として当日閾値を流用
        period = apply_machine_is_high(period, cfg)
        period_scored = (
            period[period["setting_score"].notna()]
            if "setting_score" in period.columns
            else period
        )
        period_rate = (
            float(period_scored["is_high"].mean()) if not period_scored.empty else day_rate
        )

    if day_rate <= max(0.05, period_rate * 0.6):
        label = "hard_day"
        note = "店全体が薄い日。外れは予測より環境要因が強い"
    elif day_rate >= min(0.35, period_rate * 1.5 + 0.05):
        label = "easy_day"
        note = "店全体が厚い日。取りこぼしはモデル順位の問題"
    else:
        label = "normal_day"
        note = "店全体は平常。外れはモデル要因を優先して疑う"

    return {
        "label": label,
        "day_high_rate": day_rate,
        "period_high_rate": period_rate,
        "note": note,
    }


def root_cause_miss(
    shop_key: str,
    business_date: date,
    *,
    top_n: int = 5,
    weights: ScoreWeights | None = None,
) -> dict[str, Any]:
    """1日分の原因追求。"""
    w = weights or load_score_weights(shop_key=shop_key)
    picks = predict_shop_dais(shop_key, business_date, top_n=top_n, weights=w)
    all_scored = predict_all_scored(shop_key, business_date, weights=w)
    by_dai = {p.dai: p for p in all_scored}
    results = {r["dai"]: r for r in verify_picks(shop_key, business_date, picks)} if picks else {}

    label = diagnose_label_health(shop_key, business_date)
    difficulty = diagnose_day_difficulty(shop_key, business_date)

    # 当日ヒット台
    df = load_enriched(shop_key)
    hist = _history(df, business_date)
    cfg = machine_high_label_config(hist)
    day = apply_machine_is_high(df[df["date"] == business_date].copy(), cfg)
    actual_highs: list[dict[str, Any]] = []
    if not day.empty and "is_high" in day.columns:
        highs = day[day["is_high"]].copy()
        if "setting_score" in highs.columns:
            highs = highs.sort_values("setting_score", ascending=False)
        for _, r in highs.head(12).iterrows():
            dai = str(r.get("cd_dai") or "").zfill(4)
            pred = by_dai.get(dai)
            actual_highs.append(
                {
                    "dai": dai,
                    "machine": str(r.get("machine_name") or "")[:28],
                    "setting_score": None
                    if r.get("setting_score") != r.get("setting_score")
                    else round(float(r["setting_score"]), 1),
                    "pred_rank": pred.rank if pred else None,
                    "pred_score": pred.pred_score if pred else None,
                    "contributions": (pred.features or {}).get("contributions") if pred else None,
                }
            )

    picked = {p.dai for p in picks}
    miss_cases: list[dict[str, Any]] = []
    for p in picks:
        res = results.get(p.dai) or {}
        if res.get("hit") is not True and res.get("hit") is not None:
            # 比較相手: 取りこぼした高設定のうち予測点が最も近い台
            rivals = [h for h in actual_highs if h["dai"] not in picked]
            rival = rivals[0] if rivals else None
            miss_c = (p.features or {}).get("contributions") or {}
            hit_c = (rival or {}).get("contributions") or {}
            deltas = _contrib_delta(miss_c, hit_c)
            over = [f"{k}を{v:+.1f}点上げすぎ" for k, v in deltas if v > 0][:3]
            under = [
                f"当たり台は{k}が{-v:+.1f}点分上"
                for k, v in deltas
                if v < 0
            ][:3]

            root: list[str] = []
            if label.get("issues"):
                root.extend([f"ラベル:{x}" for x in label["issues"][:2]])
            if difficulty.get("label") == "hard_day":
                root.append(f"環境:{difficulty.get('note')}")
            if res.get("setting_score") is None:
                note = str(res.get("note") or "")
                if "低回転" in note:
                    root.append("結果:低回転のため採点対象外（無視）")
                else:
                    root.append("結果:当日スコアなし")
            if over:
                root.append("モデル:" + " / ".join(over))
            if under and rival:
                root.append(
                    f"比較:当たり#{rival['dai']}(予{rival.get('pred_rank')})との差 → "
                    + " / ".join(under)
                )
            if not root:
                root.append("モデル:順位付け誤差（寄与差が小さい）")

            miss_cases.append(
                {
                    "dai": p.dai,
                    "machine": p.machine,
                    "rank": p.rank,
                    "pred_score": p.pred_score,
                    "setting_score": res.get("setting_score"),
                    "contributions": miss_c,
                    "contrib_text": _fmt_contrib(miss_c),
                    "rival": rival,
                    "deltas": deltas[:5],
                    "root_causes": root,
                }
            )

    # 取りこぼし原因（当たりなのに順位低）
    fn_cases: list[dict[str, Any]] = []
    for h in actual_highs:
        if h["dai"] in picked:
            continue
        pred = by_dai.get(h["dai"])
        # 比較: top1 ミス台 or top1 ピック
        top_pick = picks[0] if picks else None
        top_c = (top_pick.features or {}).get("contributions") if top_pick else {}
        hit_c = h.get("contributions") or {}
        deltas = _contrib_delta(hit_c, top_c)  # hit - top: 負なら足りない
        lack = [f"{k}が{-v:.1f}点不足" for k, v in deltas if v < 0][:3]
        cause = []
        if difficulty.get("label") == "easy_day":
            cause.append("厚い日の順位ミス")
        if lack:
            cause.append("モデル:" + " / ".join(lack))
        elif pred and top_pick and pred.pred_score < top_pick.pred_score:
            cause.append(
                f"モデル:予測点{pred.pred_score} < top1の{top_pick.pred_score}"
            )
        else:
            cause.append("モデル:フィルタ/閾値で落ちた可能性")
        fn_cases.append(
            {
                "dai": h["dai"],
                "machine": h["machine"],
                "setting_score": h["setting_score"],
                "pred_rank": h.get("pred_rank"),
                "pred_score": h.get("pred_score"),
                "contributions": hit_c,
                "contrib_text": _fmt_contrib(hit_c),
                "root_causes": cause,
            }
        )

    # 寄与の集約: 外れで上げすぎていた特徴
    over_counter: Counter[str] = Counter()
    for m in miss_cases:
        for k, v in m.get("deltas") or []:
            if v >= 1.0:
                over_counter[k] += 1
    under_counter: Counter[str] = Counter()
    for f in fn_cases:
        pred = by_dai.get(f["dai"])
        top_pick = picks[0] if picks else None
        if not pred or not top_pick:
            continue
        deltas = _contrib_delta(
            (pred.features or {}).get("contributions"),
            (top_pick.features or {}).get("contributions"),
        )
        for k, v in deltas:
            if v <= -1.0:
                under_counter[k] += 1

    return {
        "date": business_date.isoformat(),
        "weekday": WEEKDAY_JP[business_date.weekday()],
        "shop_key": shop_key,
        "label": label,
        "difficulty": difficulty,
        "precision": (
            (sum(1 for p in picks if (results.get(p.dai) or {}).get("hit") is True) / len(picks))
            if picks
            else None
        ),
        "miss_cases": miss_cases,
        "fn_cases": fn_cases[:8],
        "overdriven_features": over_counter.most_common(5),
        "underdriven_features": under_counter.most_common(5),
    }


def root_cause_range(
    *,
    start: date,
    end: date,
    shop_key: str,
    top_n: int = 5,
    weights: ScoreWeights | None = None,
    max_days: int = 21,
) -> dict[str, Any]:
    days: list[dict[str, Any]] = []
    over = Counter()
    under = Counter()
    hard = 0
    easy = 0
    label_bad = 0
    d = start
    n = 0
    while d <= end and n < max_days:
        day = root_cause_miss(shop_key, d, top_n=top_n, weights=weights)
        days.append(day)
        for k, c in day.get("overdriven_features") or []:
            over[k] += c
        for k, c in day.get("underdriven_features") or []:
            under[k] += c
        if (day.get("difficulty") or {}).get("label") == "hard_day":
            hard += 1
        if (day.get("difficulty") or {}).get("label") == "easy_day":
            easy += 1
        if not (day.get("label") or {}).get("ok", True):
            label_bad += 1
        d += timedelta(days=1)
        n += 1

    primary: list[str] = []
    if label_bad >= max(2, n // 4):
        primary.append(
            f"ラベル問題が{label_bad}/{n}日。詳細未取得や相対スコア定義を優先して直す"
            "（低回転のスコア無しは対象外）"
        )
    if hard >= max(2, n // 3):
        primary.append(
            f"薄い日(hard)が{hard}/{n}日。外れの一部は環境。play閾値見直しも候補"
        )
    if over:
        k, c = over.most_common(1)[0]
        primary.append(f"外れで上げすぎ最多は「{k}」({c}件)。重み下げ仮説が第一候補")
    if under:
        k, c = under.most_common(1)[0]
        primary.append(f"取りこぼしで不足最多は「{k}」({c}件)。重み上げ/フィルタ緩和候補")
    if not primary:
        primary.append("支配的な単一要因なし。寄与差の小さい順位誤差が中心")

    return {
        "shop_key": shop_key,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days_analyzed": n,
        "hard_days": hard,
        "easy_days": easy,
        "label_issue_days": label_bad,
        "overdriven_features": over.most_common(5),
        "underdriven_features": under.most_common(5),
        "primary_causes": primary,
        "days": days,
    }


# --- 因果実験 ---

HYPOTHESIS_BANK: dict[str, dict[str, Any]] = {
    "weaken_prev_assist": {
        "title": "前日補助（据え置き）を弱める",
        "feature": "前日補助",
        "apply": lambda w: replace(
            w,
            prev_score_mult=max(0.0, w.prev_score_mult * 0.5),
            prev_high_bonus=max(0.0, w.prev_high_bonus * 0.33),
        ),
    },
    "strengthen_prev_assist": {
        "title": "前日補助（据え置き）を強める",
        "feature": "前日補助",
        "apply": lambda w: replace(
            w,
            prev_score_mult=min(0.25, w.prev_score_mult * 1.5 + 0.02),
            prev_high_bonus=min(6.0, w.prev_high_bonus * 1.4 + 0.5),
        ),
    },
    "weaken_event": {
        "title": "イベント加点を弱める",
        "feature": "イベント",
        "apply": lambda w: replace(
            w,
            calendar_event_boost=0.0,
            ptown_boost_scale=max(0.0, w.ptown_boost_scale * 0.5),
        ),
    },
    "strengthen_event": {
        "title": "イベント加点を強める",
        "feature": "イベント",
        "apply": lambda w: replace(
            w,
            calendar_event_boost=min(6.0, max(3.0, w.calendar_event_boost) * 1.4),
            ptown_boost_scale=min(1.5, w.ptown_boost_scale * 1.25),
        ),
    },
    "weaken_island": {
        "title": "島厚の寄与を弱める",
        "feature": "島厚",
        "apply": lambda w: replace(
            w,
            island_mult=max(0.2, w.island_mult * 0.7),
            island_max=max(8.0, w.island_max * 0.75),
        ),
    },
    "strengthen_island": {
        "title": "島厚の寄与を強める",
        "feature": "島厚",
        "apply": lambda w: replace(
            w,
            island_mult=min(2.2, w.island_mult * 1.25),
            island_max=min(30.0, w.island_max * 1.15),
        ),
    },
    "web_island_rotation_myth": {
        "title": "島ローテ寄り（島を強め機種を弱め）",
        "feature": "島厚",
        "apply": lambda w: replace(
            w,
            island_mult=min(2.0, w.island_mult * 1.2),
            island_max=min(28.0, w.island_max * 1.1),
            machine_mult=max(0.4, w.machine_mult * 0.75),
            machine_max=max(8.0, w.machine_max * 0.8),
        ),
    },
    "strengthen_dai": {
        "title": "台歴厚を強める（取りこぼし対策）",
        "feature": "台歴厚",
        "apply": lambda w: replace(
            w,
            dai_mult=min(2.0, w.dai_mult * 1.25),
            dai_max=min(28.0, w.dai_max * 1.15),
        ),
    },
    "weaken_dai": {
        "title": "台歴厚を弱める",
        "feature": "台歴厚",
        "apply": lambda w: replace(
            w,
            dai_mult=max(0.3, w.dai_mult * 0.7),
            dai_max=max(10.0, w.dai_max * 0.8),
        ),
    },
    "strengthen_tail": {
        "title": "末尾×曜日を強める",
        "feature": "末尾",
        "apply": lambda w: replace(
            w,
            tail_mult=min(1.2, w.tail_mult * 1.4),
            tail_max=min(12.0, w.tail_max * 1.25),
        ),
    },
    "weaken_tail": {
        "title": "末尾×曜日を弱める",
        "feature": "末尾",
        "apply": lambda w: replace(
            w,
            tail_mult=max(0.15, w.tail_mult * 0.6),
            tail_max=max(4.0, w.tail_max * 0.75),
        ),
    },
    "strengthen_machine": {
        "title": "機種厚を強める",
        "feature": "機種厚",
        "apply": lambda w: replace(
            w,
            machine_mult=min(2.0, w.machine_mult * 1.3),
            machine_max=min(26.0, w.machine_max * 1.2),
        ),
    },
    "weaken_machine": {
        "title": "機種厚を弱める（入れ替え交絡の疑い）",
        "feature": "機種厚",
        "apply": lambda w: replace(
            w,
            machine_mult=max(0.3, w.machine_mult * 0.65),
            machine_max=max(8.0, w.machine_max * 0.75),
        ),
    },
    "soften_prev_diff_penalty": {
        "title": "前日差枚ペナルティを緩める",
        "feature": "前日差枚",
        "apply": lambda w: replace(
            w,
            prev_diff_ge_2000=max(-3.0, w.prev_diff_ge_2000 * 0.4),
            prev_diff_ge_1000=max(-1.0, w.prev_diff_ge_1000 * 0.4),
        ),
    },
    "harden_prev_diff_penalty": {
        "title": "前日差枚ペナルティを厳しくする",
        "feature": "前日差枚",
        "apply": lambda w: replace(
            w,
            prev_diff_ge_2000=min(-12.0, w.prev_diff_ge_2000 * 1.3 - 1.0),
            prev_diff_ge_1000=min(-5.0, w.prev_diff_ge_1000 * 1.3 - 0.5),
        ),
    },
    "enable_identifiability_machine_trust": {
        "title": "設定判別力で機種厚の信頼度を縮小する",
        "feature": "機種厚",
        "depends_premises": ["theory_identifiable", "machine_thickness_reproducible"],
        "apply": lambda w: replace(
            w,
            identifiability_machine_trust=1.0,
            identifiability_scale_floor=0.25,
        ),
    },
}


def choose_hypothesis(rca: dict[str, Any]) -> str | None:
    """RCA結果から試す仮説IDを1つ選ぶ。"""
    over = dict(rca.get("overdriven_features") or [])
    under = dict(rca.get("underdriven_features") or [])
    # ラベル問題優先なら実験より報告
    if rca.get("label_issue_days", 0) >= max(2, (rca.get("days_analyzed") or 1) // 3):
        return None
    mapping_over = {
        "前日補助": "weaken_prev_assist",
        "前日高設定ボーナス": "weaken_prev_assist",
        "イベント": "weaken_event",
        "島厚": "weaken_island",
    }
    for feat, hyp in mapping_over.items():
        if over.get(feat, 0) >= 2:
            return hyp
    mapping_under = {
        "台歴厚": "strengthen_dai",
        "末尾": "strengthen_tail",
    }
    for feat, hyp in mapping_under.items():
        if under.get(feat, 0) >= 3:
            return hyp
    if over:
        feat = max(over, key=over.get)
        return mapping_over.get(feat, "weaken_prev_assist")
    return "weaken_prev_assist"


def _load_experiment_log() -> list[dict[str, Any]]:
    if not EXPERIMENT_LOG.exists():
        return []
    with EXPERIMENT_LOG.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or []
    return list(raw) if isinstance(raw, list) else []


def _save_experiment_log(rows: list[dict[str, Any]]) -> None:
    EXPERIMENT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with EXPERIMENT_LOG.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(rows, handle, allow_unicode=True, sort_keys=False)


def already_tried(hypothesis_id: str, shop_key: str, start: date, end: date) -> bool:
    key = f"{hypothesis_id}:{shop_key}:{start}:{end}"
    for row in _load_experiment_log():
        if row.get("key") == key:
            return True
    return False


def run_causal_experiment(
    *,
    start: date,
    end: date,
    shops: tuple[str, ...] | None = None,
    top_n: int = 5,
    hypothesis_id: str | None = None,
    adopt: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """仮説1つを対象店で検証し、その店が改善ならその店の重みだけ採用。"""
    shops = shops or DEFAULT_IMPROVE_SHOPS
    from slot_analyzer.setting_research import _improved

    if len(shops) > 1:
        bodies = [
            run_causal_experiment(
                start=start,
                end=end,
                shops=(shop,),
                top_n=top_n,
                hypothesis_id=hypothesis_id,
                adopt=adopt,
                force=force,
            )
            for shop in shops
        ]
        statuses = {str(b.get("status")) for b in bodies}
        status = "multi"
        if statuses == {"adopt"}:
            status = "adopt"
        elif statuses <= {"reject", "skipped", "blocked"}:
            status = next(iter(statuses)) if len(statuses) == 1 else "reject"
        return {
            "status": status,
            "per_shop": bodies,
            "comparisons": [c for b in bodies for c in (b.get("comparisons") or [])],
            "hypothesis_id": hypothesis_id or (bodies[0].get("hypothesis_id") if bodies else None),
            "title": bodies[0].get("title") if bodies else None,
        }

    body = shops[0]
    base_w = load_score_weights(shop_key=body)
    rca = root_cause_range(
        start=start, end=end, shop_key=body, top_n=top_n, weights=base_w
    )
    hyp_id = hypothesis_id or choose_hypothesis(rca)
    if hyp_id is None:
        return {
            "status": "blocked",
            "reason": "ラベル問題が主因。重み実験よりデータ/定義修正が先",
            "shop_key": body,
            "rca_primary": rca.get("primary_causes"),
        }
    if hyp_id not in HYPOTHESIS_BANK:
        return {"status": "error", "reason": f"未知の仮説: {hyp_id}", "shop_key": body}

    if not force and already_tried(hyp_id, body, start, end):
        return {
            "status": "skipped",
            "reason": "同じ仮説・期間は再試行禁止（--force で上書き可）",
            "hypothesis_id": hyp_id,
            "shop_key": body,
        }

    hyp = HYPOTHESIS_BANK[hyp_id]
    trial_w: ScoreWeights = hyp["apply"](base_w)

    eval_cfg = load_eval_metrics()
    before = {
        body: evaluate_range_metrics(
            start=start,
            end=end,
            shop_key=body,
            top_n=top_n,
            weights=base_w,
            eval_cfg=eval_cfg,
        )
    }
    after = {
        body: evaluate_range_metrics(
            start=start,
            end=end,
            shop_key=body,
            top_n=top_n,
            weights=trial_w,
            eval_cfg=eval_cfg,
        )
    }

    improved_ok, any_gain, comparisons = _improved(
        before, after, shops, eval_cfg=eval_cfg
    )

    if improved_ok and any_gain and adopt:
        decision = "adopt"
    elif not improved_ok:
        decision = "reject"
    elif improved_ok and not any_gain:
        decision = "reject"
    else:
        decision = "hold"
    weights_path = None
    if decision == "adopt":
        weights_path = str(save_score_weights(trial_w, shop_key=body))

    row = {
        "key": f"{hyp_id}:{body}:{start}:{end}",
        "at": datetime.now().replace(microsecond=0).isoformat(timespec="seconds"),
        "hypothesis_id": hyp_id,
        "title": hyp["title"],
        "start": start.isoformat(),
        "end": end.isoformat(),
        "top_n": top_n,
        "shops": list(shops),
        "shop_key": body,
        "decision": decision,
        "comparisons": comparisons,
        "rca_primary": rca.get("primary_causes"),
        "weights_after": asdict(trial_w) if decision == "adopt" else None,
    }
    log = _load_experiment_log()
    log.append(row)
    _save_experiment_log(log)

    return {
        "status": decision,
        "shop_key": body,
        "hypothesis_id": hyp_id,
        "title": hyp["title"],
        "comparisons": comparisons,
        "rca_primary": rca.get("primary_causes"),
        "weights_path": weights_path or (
            str(shop_weights_path(body)) if decision == "adopt" else None
        ),
        "experiment_log": str(EXPERIMENT_LOG),
    }


def format_rca_report(rca: dict[str, Any], *, max_miss_days: int = 5) -> str:
    names = {k: s.name for k, s in load_config().shops.items()}
    name = names.get(rca["shop_key"], rca["shop_key"])
    lines = [
        f"# 原因追求 RCA {name} {rca['start']}〜{rca['end']}",
        f"分析日数 {rca['days_analyzed']} / hard{rca['hard_days']} easy{rca['easy_days']} "
        f"ラベル問題日{rca['label_issue_days']}",
        "※低回転（G数不足）のスコア無しは無視。問題視するのは詳細未取得・相対スコア崩れのみ。",
        "",
        "## 主因（結論）",
    ]
    for i, c in enumerate(rca.get("primary_causes") or [], 1):
        lines.append(f"{i}. {c}")
    lines.append("")
    lines.append("## 上げすぎ特徴（外れ時）")
    for k, n in rca.get("overdriven_features") or []:
        lines.append(f"- {k}: {n}件")
    lines.append("")
    lines.append("## 不足特徴（取りこぼし時）")
    for k, n in rca.get("underdriven_features") or []:
        lines.append(f"- {k}: {n}件")
    lines.append("")

    shown = 0
    for day in rca.get("days") or []:
        misses = day.get("miss_cases") or []
        if not misses:
            continue
        shown += 1
        if shown > max_miss_days:
            break
        diff = day.get("difficulty") or {}
        lab = day.get("label") or {}
        lines.append(
            f"## {day['date']}({day['weekday']}) "
            f"難易度={diff.get('label')} 店高設定率="
            f"{(diff.get('day_high_rate') or 0):.0%} "
            f"精度={day.get('precision')}"
        )
        if lab.get("issues"):
            lines.append(f"- ラベル: {'; '.join(lab['issues'])}")
        lines.append(f"- 環境: {diff.get('note')}")
        for m in misses[:3]:
            lines.append(
                f"- 外れ #{m['rank']} {m['machine']} #{m['dai']} "
                f"予測{m['pred_score']}→当日{m['setting_score']}"
            )
            lines.append(f"  寄与: {m.get('contrib_text')}")
            rival = m.get("rival")
            if rival:
                lines.append(
                    f"  比較先: {rival.get('machine')} #{rival['dai']} "
                    f"予順位{rival.get('pred_rank')} 寄与{_fmt_contrib(rival.get('contributions'))}"
                )
            for rc in m.get("root_causes") or []:
                lines.append(f"  原因: {rc}")
        for f in (day.get("fn_cases") or [])[:2]:
            lines.append(
                f"- 取りこぼし {f['machine']} #{f['dai']} "
                f"スコア{f['setting_score']} 予順位{f.get('pred_rank')}"
            )
            lines.append(f"  寄与: {f.get('contrib_text')}")
            for rc in f.get("root_causes") or []:
                lines.append(f"  原因: {rc}")
        lines.append("")
    return "\n".join(lines) + "\n"


def format_causal_result(result: dict[str, Any]) -> str:
    if result.get("per_shop"):
        chunks = [format_causal_result(row) for row in result["per_shop"]]
        return "\n".join(chunks)
    lines = [
        "# 因果実験結果",
        f"status: {result.get('status')}",
    ]
    if result.get("shop_key"):
        lines.append(f"店: {result.get('shop_key')}")
    if result.get("title"):
        lines.append(f"仮説: {result.get('hypothesis_id')} / {result.get('title')}")
    if result.get("reason"):
        lines.append(f"理由: {result['reason']}")
    for c in result.get("rca_primary") or []:
        lines.append(f"- RCA: {c}")
    names = {k: s.name for k, s in load_config().shops.items()}
    for row in result.get("comparisons") or []:
        name = names.get(row["shop_key"], row["shop_key"])
        bp, ap = row.get("before_precision"), row.get("after_precision")
        bl, al = row.get("before_lift"), row.get("after_lift")
        lines.append(
            f"- {name}: 精度 {bp and f'{bp:.0%}'}→{ap and f'{ap:.0%}'} / "
            f"リフト {bl and f'{bl:.2f}x'}→{al and f'{al:.2f}x'} "
            f"{'OK' if row.get('ok') else 'NG'}"
        )
    if result.get("weights_path"):
        lines.append(f"採用: 重みを保存 → {result['weights_path']}")
    elif result.get("status") == "reject":
        lines.append("却下: 重みは変更しない")
    return "\n".join(lines) + "\n"


def write_rca_report(rca: dict[str, Any], text: str | None = None) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = (
        REPORT_DIR
        / f"setting_rca_{rca['start']}_{rca['end']}_{rca['shop_key']}.md"
    )
    path.write_text(text or format_rca_report(rca), encoding="utf-8")
    return path
