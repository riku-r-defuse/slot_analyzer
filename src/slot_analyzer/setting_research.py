"""設置狙いの自律研究ループ.

方針:
- 「できたつもり」「正しそう」を禁止。主張は検証で閉じる
- 仮説は複数ソース（データRCA / 外部メモ / 反証候補）から積む
- 当たっても因果とは限らない → 反証テスト（期間分割・他店・偽改善）を必須にする
- ネット情報は仮説の種まで。採用は検証通過のみ
"""
from __future__ import annotations

from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import yaml

from slot_analyzer.config import PROJECT_ROOT, load_config
from slot_analyzer.setting_dai_pred import (
    EvalMetricConfig,
    ScoreWeights,
    evaluate_range_metrics,
    load_eval_metrics,
    load_score_weights,
    save_eval_metrics,
    save_score_weights,
)
from slot_analyzer.setting_improve import (
    DEFAULT_IMPROVE_SHOPS,
    PRIMARY_SETTING_SHOP,
    REPORT_DIR,
)
from slot_analyzer.setting_metric_hypotheses import (
    METRIC_HYPOTHESIS_BANK,
    apply_metric_hypothesis,
    is_metric_hypothesis,
    metric_health_score,
    metric_improved,
)
from slot_analyzer.setting_rca import (
    HYPOTHESIS_BANK,
    diagnose_label_health,
    root_cause_range,
)
from slot_analyzer.setting_critique import load_auto_action_queue, mark_auto_actions_tried
from slot_analyzer.setting_factor_discovery import (
    FACTOR_CATALOG_LATEST,
    discover_setting_factors,
    factor_queue_candidates,
)
from slot_analyzer.setting_hypothesis_invent import (
    apply_weight_deltas,
    get_invention,
    invent_and_persist_from_rca,
    is_invention_id,
)
from slot_analyzer.setting_premises import (
    assert_premises,
    audit_feature_coverage,
    invent_gap_candidates,
    invent_premise_test_candidates,
    premise_blocks_hypothesis,
)

HYPOTHESIS_QUEUE = REPORT_DIR / "setting_hypothesis_queue.yaml"
RESEARCH_LOG = REPORT_DIR / "setting_research_log.yaml"
EXTERNAL_SEEDS = PROJECT_ROOT / "config" / "setting_hypothesis_seeds.yaml"
RESEARCH_POLICY = PROJECT_ROOT / "config" / "setting_research_policy.yaml"

# 取得失敗日を除いたうえで、これ未満しか残らないなら精度計測に進まない
MIN_USABLE_DAYS_FOR_METRICS = 3

WeightFn = Callable[[ScoreWeights], ScoreWeights]


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def load_research_policy() -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "max_hypotheses_per_day": 8,
        "max_inventions_per_day": 4,
        "factor_discovery_days": 90,
        "max_factor_candidates_in_queue": 8,
        "research_days": 14,
        "hyp_cooldown_days": 3,
        "critique_auto_cooldown_days": 2,
        "period_rotate": True,
        "per_shop_body": True,
        "play_shop": PRIMARY_SETTING_SHOP,
        "weight_auto_adopt": {
            "require_supported": True,
            "require_holdout": True,
            "require_label_not_fail": True,
            "require_premises_not_fail": True,
            "require_metric_health_min": 40,
            "require_shop_ok": True,
            "require_shop_lift_gain": True,
            "require_not_flat": True,
            "require_both_shops_ok": False,
            "require_any_shop_lift_gain": False,
        },
        "metric_auto_adopt": True,
    }
    if not RESEARCH_POLICY.exists():
        return defaults
    with RESEARCH_POLICY.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        return defaults
    out = {**defaults, **raw}
    wa = defaults["weight_auto_adopt"]
    if isinstance(raw.get("weight_auto_adopt"), dict):
        out["weight_auto_adopt"] = {**wa, **raw["weight_auto_adopt"]}
    return out


def _load_yaml_list(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or []
    return list(raw) if isinstance(raw, list) else []


def _save_yaml_list(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(rows, handle, allow_unicode=True, sort_keys=False)


def _split_period(
    start: date,
    end: date,
    *,
    rotate: bool = True,
) -> tuple[tuple[date, date], tuple[date, date]]:
    """前半=探索、後半=反証用ホールドアウト。

    rotate=True なら日付で切る位置を 40/50/60% にずらして、
    毎回同じ期間分割の偶然相関を減らす。
    """
    days = max(0, (end - start).days)
    if rotate:
        frac = (0.4, 0.5, 0.6)[end.toordinal() % 3]
        cut = max(1, int(round(days * frac)))
    else:
        cut = max(1, days // 2)
    mid = start + timedelta(days=cut)
    if mid > end:
        mid = end
    explore_end = mid - timedelta(days=1)
    if explore_end < start:
        explore_end = start
    hold_start = mid
    if hold_start > end:
        hold_start = end
    return (start, explore_end), (hold_start, end)


def _recently_tried(
    hid: str,
    *,
    cooldown_days: int,
    as_of: date,
    shop_key: str | None = None,
) -> bool:
    if cooldown_days <= 0:
        return False
    log = _load_yaml_list(RESEARCH_LOG)
    cutoff = as_of - timedelta(days=cooldown_days)
    for row in reversed(log):
        if str(row.get("id")) != hid:
            continue
        row_shop = str(row.get("shop_key") or "")
        if shop_key and row_shop and row_shop != shop_key:
            continue
        at = str(row.get("at") or "")[:10]
        try:
            d = date.fromisoformat(at)
        except ValueError:
            continue
        if d >= cutoff:
            return True
    return False


def _rows_flat(rows: list[dict[str, Any]]) -> bool:
    saw = False
    for row in rows:
        bp, ap = row.get("before_precision"), row.get("after_precision")
        bl, al = row.get("before_lift"), row.get("after_lift")
        if isinstance(bp, (int, float)) and isinstance(ap, (int, float)):
            saw = True
            if abs(float(bp) - float(ap)) > 1e-9:
                return False
        if isinstance(bl, (int, float)) and isinstance(al, (int, float)):
            saw = True
            if abs(float(bl) - float(al)) > 1e-9:
                return False
    return saw


def decision_shops(
    shops: tuple[str, ...],
    *,
    policy: dict[str, Any] | None = None,
) -> tuple[str, ...]:
    """合否を決める店。実験に渡した店がそのまま本体。"""
    _ = policy
    return shops


def _rows_for_primary(
    rows: list[dict[str, Any]],
    *,
    primary: str,
) -> list[dict[str, Any]]:
    tagged = [r for r in rows if r.get("shop_key") == primary]
    return tagged if tagged else list(rows)


def weight_auto_adopt_allowed(
    *,
    status: str,
    passed_holdout: bool,
    flat: bool,
    rows_e: list[dict[str, Any]],
    rows_h: list[dict[str, Any]],
    label_status: str | None,
    metric_health: float | None,
    policy: dict[str, Any] | None = None,
    premises_status: str | None = None,
) -> tuple[bool, str]:
    """重み自動採用ゲート。実験対象店の探索+ホールドアウトが本体。"""
    full = policy or load_research_policy()
    pol = full.get("weight_auto_adopt") or {}
    if pol.get("require_supported", True) and status != "supported":
        return False, "supported ではない"
    if pol.get("require_holdout", True) and not passed_holdout:
        return False, "ホールドアウト未通過"
    if pol.get("require_not_flat", True) and flat:
        return False, "数字が動いていない（無信号）"
    if pol.get("require_label_not_fail", True) and label_status == "fail":
        return False, "ラベルゲート FAIL"
    if pol.get("require_premises_not_fail", True) and premises_status == "fail":
        return False, "前提ゲート FAIL"
    min_h = float(pol.get("require_metric_health_min") or 0)
    if metric_health is not None and metric_health < min_h:
        return False, f"指標健全度不足 ({metric_health:.1f}<{min_h})"
    if pol.get("require_both_shops_ok", False):
        for row in list(rows_e) + list(rows_h):
            if row.get("ok") is False:
                return False, "店別 ok=False あり"
    target_rows = list(rows_e) + list(rows_h)
    require_shop_ok = pol.get("require_shop_ok", pol.get("require_primary_ok", True))
    if require_shop_ok:
        if any(row.get("ok") is False for row in target_rows):
            return False, "対象店 ok=False"
    require_lift = pol.get(
        "require_shop_lift_gain",
        pol.get("require_primary_lift_gain", True),
    ) or pol.get("require_any_shop_lift_gain", False)
    if require_lift:
        gained = False
        for row in target_rows:
            bl, al = row.get("before_lift"), row.get("after_lift")
            if (
                isinstance(bl, (int, float))
                and isinstance(al, (int, float))
                and float(al) > float(bl) + 1e-9
            ):
                gained = True
                break
        if not gained:
            return False, "対象店にリフト改善がない"
    return True, "gate_pass"


def _classify_label_issues(issues: list[str]) -> str:
    """日次ラベル問題を hard / soft に分ける。

    hard: ラベル定義そのものが壊れる系（高設定率の崩壊）
    soft: 一部機種の潰れ残り（全体レートは使えるが機種別は穴がある）

    取得品質（詳細の取りこぼし）は別軸。該当日を計測から外して扱うので
    ここでは欠陥に数えない。
    """
    hard_keys = ("高設定ラベル率が高すぎ", "高設定ラベル率が極低", "enriched")
    soft_keys = ("潰れ機種", "フォールバック")
    has_hard = any(any(k in str(i) for k in hard_keys) for i in issues)
    has_soft = any(any(k in str(i) for k in soft_keys) for i in issues)
    if has_hard:
        return "hard"
    if has_soft:
        return "soft"
    return "none"


def assert_label_health(
    *,
    shops: tuple[str, ...],
    as_of: date,
    lookback_days: int = 7,
) -> dict[str, Any]:
    """「ラベル健全」主張そのものを検証するゲート。

    - pass: 問題なし → 精度計測してよい
    - provisional: 潰れ残り機種など soft のみ → 研究は進めてよいが数字は暫定
    - fail: 欠損・高設定率崩壊など hard → 精度の前にラベル修正
    """
    hard_issues: list[str] = []
    soft_issues: list[str] = []
    per_shop: dict[str, Any] = {}
    collapsed_tally: dict[str, int] = {}
    excluded_dates: dict[str, list[str]] = {}
    d0 = as_of - timedelta(days=max(0, lookback_days - 1))
    for shop in shops:
        hard_days = 0
        soft_days = 0
        checked = 0
        usable_days = 0
        skipped: list[str] = []
        samples: list[dict[str, Any]] = []
        d = d0
        while d <= as_of:
            lab = diagnose_label_health(shop, d)
            if lab.get("reason") == "当日データなし":
                d += timedelta(days=1)
                continue
            checked += 1
            if lab.get("usable_for_metrics"):
                usable_days += 1
            else:
                skipped.append(d.isoformat())
            day_issues = list(lab.get("issues") or [])
            if lab.get("reason") and not day_issues:
                day_issues = [str(lab.get("reason"))]
            severity = _classify_label_issues(day_issues)
            if severity == "hard":
                hard_days += 1
                samples.append(
                    {"date": d.isoformat(), "severity": "hard", "issues": day_issues}
                )
            elif severity == "soft":
                soft_days += 1
                if len(samples) < 3:
                    samples.append(
                        {
                            "date": d.isoformat(),
                            "severity": "soft",
                            "issues": day_issues,
                        }
                    )
            for m in lab.get("collapsed_machines") or []:
                name = str(m).split("(", 1)[0]
                collapsed_tally[name] = collapsed_tally.get(name, 0) + 1
            d += timedelta(days=1)
        per_shop[shop] = {
            "checked_days": checked,
            "usable_days": usable_days,
            "skipped_days": len(skipped),
            "hard_days": hard_days,
            "soft_days": soft_days,
            "bad_days": hard_days + soft_days,
            "samples": samples[:3],
        }
        if skipped:
            excluded_dates[shop] = skipped
        if checked > 0 and hard_days / checked >= 0.5:
            hard_issues.append(f"{shop}: ラベル定義の崩れが{hard_days}/{checked}日")
        elif usable_days < MIN_USABLE_DAYS_FOR_METRICS:
            hard_issues.append(
                f"{shop}: 計測に使える日が{usable_days}日しかない（取得失敗が多い）"
            )
        elif checked > 0 and soft_days / checked >= 0.5:
            soft_issues.append(f"{shop}: 潰れ残りなど暫定問題日が{soft_days}/{checked}")

    if hard_issues:
        status = "fail"
        ok = False
        allow_research = False
        next_msg = "ラベル定義の修正、または取得失敗日の再取得が先。精度数字は信用しない"
    elif soft_issues:
        status = "provisional"
        ok = False  # 「健全」主張はまだ偽
        allow_research = True
        next_msg = (
            "主張『ラベル健全』は未達だが、全体レートは使える。"
            "精度実験は暫定扱い。潰れ機種の個別対応を並行"
        )
    else:
        status = "pass"
        ok = True
        allow_research = True
        next_msg = "精度計測・重み実験に進んでよい"

    top_collapsed = sorted(collapsed_tally.items(), key=lambda x: (-x[1], x[0]))[:8]
    return {
        "claim": "ラベルは精度計測に進めるほど健全",
        "ok": ok,
        "status": status,
        "allow_research": allow_research,
        "issues": hard_issues + soft_issues,
        "hard_issues": hard_issues,
        "soft_issues": soft_issues,
        "top_collapsed": [{"machine": m, "hits": n} for m, n in top_collapsed],
        "per_shop": per_shop,
        "excluded_dates": excluded_dates,
        "next": next_msg,
        "metrics_provisional": status == "provisional",
    }


def collect_hypotheses(
    *,
    start: date,
    end: date,
    shops: tuple[str, ...],
    top_n: int = 5,
    factor_candidates: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """データRCA + 外部シード + 反証用オルタナから仮説キューを作る。"""
    queue: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(item: dict[str, Any]) -> None:
        hid = str(item.get("id") or "")
        if not hid or hid in seen:
            # 既存より優先度が高い批判キューなら priority だけ更新
            if hid and hid in seen and item.get("source", "").startswith("critique_auto"):
                for q in queue:
                    if q.get("id") == hid:
                        q["priority"] = min(
                            int(q.get("priority") or 99),
                            int(item.get("priority") or 99),
                        )
                        q["source"] = item.get("source") or q.get("source")
                        break
            return
        kind = str(item.get("kind") or "")
        if kind in {"feature_spec", "premise_test"}:
            item = {**item, "runnable": False, "manual_only": True}
        elif (
            hid not in HYPOTHESIS_BANK
            and hid not in METRIC_HYPOTHESIS_BANK
            and not is_invention_id(hid)
            and not item.get("deltas")
            and not item.get("manual_only")
        ):
            # 実行不能なIDはキューに残すが runnable=False
            item = {**item, "runnable": False}
        else:
            item = {**item, "runnable": item.get("runnable", True)}
        # provenance 正規化
        prov = item.get("provenance")
        if not isinstance(prov, dict):
            prov = {}
        if item.get("source") and "source" not in prov:
            prov = {**prov, "source": item.get("source")}
        if item.get("url") and "url" not in prov:
            prov = {**prov, "url": item.get("url")}
        if prov:
            item = {**item, "provenance": prov}
        seen.add(hid)
        queue.append(item)

    # 0) 批判後の自動行動キュー（人が選ばない）
    for action in load_auto_action_queue():
        if action.get("kind") != "try_hypothesis":
            continue
        if str(action.get("status") or "queued") in {"tried", "done", "cancelled"}:
            continue
        hid = action.get("hypothesis_id")
        if not hid:
            continue
        if str(hid) in METRIC_HYPOTHESIS_BANK:
            title = METRIC_HYPOTHESIS_BANK[str(hid)]["title"]
        elif str(hid) in HYPOTHESIS_BANK:
            title = HYPOTHESIS_BANK[str(hid)]["title"]
        elif is_invention_id(str(hid)):
            inv = get_invention(str(hid))
            title = (inv or {}).get("title") or str(hid)
        else:
            title = str(hid)
        _add(
            {
                "id": hid,
                "title": title,
                "source": "critique_auto",
                "priority": int(action.get("priority") or 8),
                "note": action.get("plain") or action.get("reason"),
                "kind": "metric" if is_metric_hypothesis(str(hid)) else "weight",
                "deltas": (get_invention(str(hid)) or {}).get("deltas"),
                "falsify": [
                    "他店でも改善すること",
                    "後半ホールドアウトでも改善すること",
                ],
                "alt_explanations": [
                    "批判キュー由来の代替説明をまだ潰していない",
                ],
            }
        )

    # 1) 店ごとのRCAから（単発マッピング）＋合算して発明
    over_tally: dict[str, int] = {}
    under_tally: dict[str, int] = {}
    for shop in shops:
        rca = root_cause_range(
            start=start, end=end, shop_key=shop, top_n=top_n
        )
        for feat, n in rca.get("overdriven_features") or []:
            over_tally[str(feat)] = over_tally.get(str(feat), 0) + int(n)
            mapping = {
                "前日補助": "weaken_prev_assist",
                "前日高設定ボーナス": "weaken_prev_assist",
                "イベント": "weaken_event",
                "島厚": "weaken_island",
            }
            hid = mapping.get(str(feat))
            if hid:
                _add(
                    {
                        "id": hid,
                        "title": HYPOTHESIS_BANK[hid]["title"],
                        "source": f"rca_overdrive:{shop}",
                        "priority": 10,
                        "falsify": [
                            "対象店の探索期間で改善すること",
                            "後半ホールドアウトでも改善すること",
                            "逆方向の変更より良いこと",
                        ],
                        "alt_explanations": [
                            "たまたま厚い/薄い期間だった",
                            "ラベル定義の副作用",
                            "特定機種バイアス",
                        ],
                    }
                )
        for feat, n in rca.get("underdriven_features") or []:
            under_tally[str(feat)] = under_tally.get(str(feat), 0) + int(n)
            mapping = {
                "台歴厚": "strengthen_dai",
                "末尾": "strengthen_tail",
            }
            hid = mapping.get(str(feat))
            if hid:
                _add(
                    {
                        "id": hid,
                        "title": HYPOTHESIS_BANK[hid]["title"],
                        "source": f"rca_underdrive:{shop}",
                        "priority": 20,
                        "falsify": [
                            "対象店の探索期間で改善すること",
                            "後半ホールドアウトでも改善すること",
                        ],
                        "alt_explanations": [
                            "取りこぼしは運・入れ替えで説明できる",
                            "フィルタ閾値の問題で重みではない",
                        ],
                    }
                )

    # 1b) バンクにない組み合わせを発明してキューへ
    invented = invent_and_persist_from_rca(
        overdriven=sorted(over_tally.items(), key=lambda x: (-x[1], x[0])),
        underdriven=sorted(under_tally.items(), key=lambda x: (-x[1], x[0])),
        max_inventions=int(load_research_policy().get("max_inventions_per_day") or 4),
    )
    for inv in invented:
        _add(
            {
                "id": inv["id"],
                "title": inv["title"],
                "source": "auto_invent",
                "priority": int(inv.get("priority") or 40),
                "kind": inv.get("kind") or "weight_invention",
                "deltas": inv.get("deltas"),
                "note": "RCAから自動発明",
                "runnable": inv.get("runnable", inv.get("kind") == "weight_invention"),
                "manual_only": bool(inv.get("manual_only")),
                "depends_premises": list(inv.get("depends_premises") or []),
                "observe": inv.get("observe"),
                "provenance": inv.get("provenance"),
                "falsify": inv.get("falsify")
                or ["他店でも改善", "ホールドアウト改善"],
                "alt_explanations": inv.get("alt_explanations") or [],
            }
        )

    # 2) 外部シード（ネット調査メモ・人手仮説）
    seeds = []
    if EXTERNAL_SEEDS.exists():
        with EXTERNAL_SEEDS.open(encoding="utf-8") as handle:
            raw = yaml.safe_load(handle) or {}
        seeds = list(raw.get("hypotheses") or [])
    for seed in seeds:
        _add(
            {
                "id": seed.get("id"),
                "title": seed.get("title") or seed.get("id"),
                "source": seed.get("source") or "external_seed",
                "priority": int(seed.get("priority") or 50),
                "note": seed.get("note"),
                "kind": seed.get("kind"),
                "falsify": seed.get("falsify")
                or ["対象店で改善", "ホールドアウト改善"],
                "alt_explanations": seed.get("alt_explanations") or [],
                "manual_only": bool(seed.get("manual_only")),
                "url": seed.get("url"),
                "depends_premises": list(seed.get("depends_premises") or []),
                "observe": seed.get("observe"),
                "provenance": {
                    "source": seed.get("source") or "external_seed",
                    "url": seed.get("url"),
                    "quote": seed.get("quote"),
                    "fetched_at": seed.get("fetched_at"),
                    "author": seed.get("author"),
                    "confidence": seed.get("confidence") or "low",
                    "note": seed.get("note"),
                },
            }
        )

    # 2b) 特徴量ギャップ・前提検証から候補を足す（多くは runnable=False）
    gap = audit_feature_coverage(write=True)
    for cand in invent_gap_candidates(gap):
        _add({**cand, "source": cand.get("provenance", {}).get("source") or "feature_gap"})

    # 2c) 既存ノブの外側を毎日発想・スクリーニングした候補。
    # factor_screen / feature_spec は候補止めで、日次処理から本番へは入らない。
    for cand in factor_candidates or []:
        _add(cand)

    # 3) 常設のオルタナ（当たった仮説を疑い続ける用）
    _add(
        {
            "id": "null_control_noise",
            "title": "偽改善チェック: ノイズ変更は採用しない",
            "source": "built_in_control",
            "priority": 90,
            "runnable": True,
            "control": True,
            "falsify": ["ノイズ変更で主店が改善したら検証器が甘い"],
            "alt_explanations": [],
        }
    )

    queue.sort(key=lambda x: (int(x.get("priority") or 99), str(x.get("id"))))
    _save_yaml_list(HYPOTHESIS_QUEUE, queue)
    return queue


def _noise_weights(w: ScoreWeights) -> ScoreWeights:
    """因果が無い変更。これで改善したら検証器が甘い。"""
    return replace(
        w,
        calendar_event_boost=w.calendar_event_boost,  # no-op-ish
        prev_score_mult=max(0.0, min(0.2, w.prev_score_mult + 0.01)),
        island_mult=w.island_mult,
    )


def _apply_hypothesis(
    hid: str,
    base: ScoreWeights,
    *,
    hypothesis: dict[str, Any] | None = None,
) -> ScoreWeights | None:
    if hid == "null_control_noise":
        return _noise_weights(base)
    if is_metric_hypothesis(hid):
        return None  # 指標仮説は verify_metric_hypothesis 側
    deltas = None
    if hypothesis and isinstance(hypothesis.get("deltas"), dict):
        deltas = {str(k): float(v) for k, v in hypothesis["deltas"].items()}
    if deltas is None and is_invention_id(hid):
        inv = get_invention(hid)
        if inv and isinstance(inv.get("deltas"), dict):
            deltas = {str(k): float(v) for k, v in inv["deltas"].items()}
    if deltas:
        return apply_weight_deltas(base, deltas)
    spec = HYPOTHESIS_BANK.get(hid)
    if not spec:
        return None
    return spec["apply"](base)


def verify_metric_hypothesis(
    *,
    hypothesis: dict[str, Any],
    start: date,
    end: date,
    shops: tuple[str, ...],
    top_n: int = 5,
    adopt: bool = False,
) -> dict[str, Any]:
    """指標定義を検証する。adopt=False では本番設定を一切変更しない。"""
    hid = str(hypothesis.get("id"))
    base_ev = load_eval_metrics()
    trial_ev = apply_metric_hypothesis(hid, base_ev)
    if trial_ev is None:
        return {
            "id": hid,
            "status": "skipped",
            "reason": "未知の指標仮説",
            "kind": "metric",
        }

    weights = load_score_weights(shop_key=shops[0] if shops else None)
    policy = load_research_policy()
    (e_start, e_end), (h_start, h_end) = _split_period(
        start, end, rotate=bool(policy.get("period_rotate", True))
    )

    before_e = _metrics_block(
        start=e_start, end=e_end, shops=shops, top_n=top_n, weights=weights, eval_cfg=base_ev
    )
    after_e = _metrics_block(
        start=e_start, end=e_end, shops=shops, top_n=top_n, weights=weights, eval_cfg=trial_ev
    )
    health_be = metric_health_score(before_e, eval_cfg=base_ev)
    health_ae = metric_health_score(after_e, eval_cfg=trial_ev)
    ok_e, gain_e = metric_improved(health_be, health_ae)

    before_h = _metrics_block(
        start=h_start, end=h_end, shops=shops, top_n=top_n, weights=weights, eval_cfg=base_ev
    )
    after_h = _metrics_block(
        start=h_start, end=h_end, shops=shops, top_n=top_n, weights=weights, eval_cfg=trial_ev
    )
    health_bh = metric_health_score(before_h, eval_cfg=base_ev)
    health_ah = metric_health_score(after_h, eval_cfg=trial_ev)
    ok_h, gain_h = metric_improved(health_bh, health_ah)

    passed_primary = ok_e and gain_e
    passed_holdout = ok_h and gain_h

    if passed_primary and passed_holdout:
        status = "supported"
        decision = "candidate"
    elif passed_primary and not passed_holdout:
        status = "spurious_suspect"
        decision = "reject"
    else:
        status = "rejected"
        decision = "reject"

    adopted = False
    policy = load_research_policy()
    label_ok = str(hypothesis.get("label_status") or "") != "fail"
    premises_ok = str(hypothesis.get("premises_status") or "") != "fail"
    promotion_gate_ok = (
        status == "supported"
        and label_ok
        and premises_ok
        and bool(policy.get("metric_auto_adopt", True))
    )
    if adopt and promotion_gate_ok:
        save_eval_metrics(trial_ev)
        adopted = True
        decision = "adopt"
    elif status == "supported":
        decision = "candidate"

    rows_e = [
        {
            "shop_key": s,
            "before_precision": (before_e.get(s) or {}).get("precision"),
            "after_precision": (after_e.get(s) or {}).get("precision"),
            "before_lift": (before_e.get(s) or {}).get("lift"),
            "after_lift": (after_e.get(s) or {}).get("lift"),
            "ok": True,
        }
        for s in shops
    ]
    rows_h = [
        {
            "shop_key": s,
            "before_precision": (before_h.get(s) or {}).get("precision"),
            "after_precision": (after_h.get(s) or {}).get("precision"),
            "before_lift": (before_h.get(s) or {}).get("lift"),
            "after_lift": (after_h.get(s) or {}).get("lift"),
            "ok": True,
        }
        for s in shops
    ]

    result = {
        "at": _now(),
        "id": hid,
        "shop_key": shops[0] if shops else None,
        "title": hypothesis.get("title") or METRIC_HYPOTHESIS_BANK.get(hid, {}).get("title"),
        "source": hypothesis.get("source"),
        "kind": "metric",
        "status": status,
        "decision": decision,
        "promotion_requested": bool(adopt),
        "promotion_gate_ok": promotion_gate_ok,
        "promotion_gate_reason": (
            "gate_pass"
            if promotion_gate_ok
            else "ラベル/前提/指標ゲート未通過"
        ),
        "trial_eval_config": asdict(trial_ev),
        "explore_period": [e_start.isoformat(), e_end.isoformat()],
        "holdout_period": [h_start.isoformat(), h_end.isoformat()],
        "explore": {
            "passed": passed_primary,
            "health_before": health_be,
            "health_after": health_ae,
            "rows": rows_e,
        },
        "holdout": {
            "passed": passed_holdout,
            "health_before": health_bh,
            "health_after": health_ah,
            "rows": rows_h,
        },
        "falsify_checklist": hypothesis.get("falsify") or [],
        "alt_explanations": hypothesis.get("alt_explanations")
        or ["店の当たりやすさの差", "サンプル偏り"],
        "interpretation": _interpret_metric(status, hid, adopted),
        "weights_adopted": False,
        "metrics_adopted": adopted,
    }
    log = _load_yaml_list(RESEARCH_LOG)
    log.append(result)
    _save_yaml_list(RESEARCH_LOG, log)
    return result


def _interpret_metric(status: str, hid: str, adopted: bool) -> str:
    title = METRIC_HYPOTHESIS_BANK.get(hid, {}).get("title", hid)
    if status == "supported" and adopted:
        return f"指標「{title}」が探索・反証とも健全度改善→ setting_eval_metrics.yaml を自動更新した"
    if status == "supported":
        return f"指標「{title}」は支持されたが採用保留"
    if status == "spurious_suspect":
        return f"指標「{title}」は前半だけ良く後半ダメ→採用しない"
    return f"指標「{title}」は健全度が改善せず→却下"


def verify_hypothesis(
    *,
    hypothesis: dict[str, Any],
    start: date,
    end: date,
    shops: tuple[str, ...],
    top_n: int = 5,
    adopt: bool = False,
) -> dict[str, Any]:
    """主検証 + 反証セット。

    通過条件:
    1. 対象店の探索期間で非悪化 & 改善
    2. 対象店のホールドアウト期間でも非悪化 & 改善
    3. 対照（ノイズ）ではない
    店は1店舗が1本体。他店の数字は合否に使わない。
    制御仮説 null_control_noise が通ったら検証器警告

    指標仮説は精度％ではなく健全度で判定する。
    adopt=False の日次研究では重み・指標とも本番設定を変更しない。
    """
    hid = str(hypothesis.get("id"))
    kind = str(hypothesis.get("kind") or "")
    if kind in {"feature_spec", "premise_test"}:
        return {
            "at": _now(),
            "id": hid,
            "title": hypothesis.get("title"),
            "source": hypothesis.get("source"),
            "kind": kind or "manual",
            "status": "skipped",
            "decision": "manual_only",
            "reason": "コード未実装の研究候補。実装後に verify する",
            "falsify_checklist": hypothesis.get("falsify") or [],
            "provenance": hypothesis.get("provenance"),
            "observe": hypothesis.get("observe"),
            "depends_premises": hypothesis.get("depends_premises") or [],
        }
    block = premise_blocks_hypothesis(
        hypothesis,
        hypothesis.get("premises_gate")
        if isinstance(hypothesis.get("premises_gate"), dict)
        else None,
    )
    if block:
        return {
            "at": _now(),
            "id": hid,
            "title": hypothesis.get("title"),
            "source": hypothesis.get("source"),
            "kind": kind or "weight",
            "status": "skipped",
            "decision": "blocked_by_premise",
            "reason": block,
            "falsify_checklist": hypothesis.get("falsify") or [],
            "depends_premises": hypothesis.get("depends_premises") or [],
        }
    if is_metric_hypothesis(hid):
        return verify_metric_hypothesis(
            hypothesis=hypothesis,
            start=start,
            end=end,
            shops=shops,
            top_n=top_n,
            adopt=adopt,
        )

    body = shops[0] if shops else None
    base = load_score_weights(shop_key=body)
    trial = _apply_hypothesis(hid, base, hypothesis=hypothesis)
    if trial is None:
        return {
            "id": hid,
            "status": "skipped",
            "reason": "実行不能な仮説ID（コード未実装）。シードに残して手動/実装待ち",
        }

    eval_cfg = load_eval_metrics()
    policy = load_research_policy()
    (e_start, e_end), (h_start, h_end) = _split_period(
        start, end, rotate=bool(policy.get("period_rotate", True))
    )
    before_e = _metrics_block(
        start=e_start, end=e_end, shops=shops, top_n=top_n, weights=base, eval_cfg=eval_cfg
    )
    after_e = _metrics_block(
        start=e_start, end=e_end, shops=shops, top_n=top_n, weights=trial, eval_cfg=eval_cfg
    )
    ok_e, gain_e, rows_e = _improved(before_e, after_e, shops, eval_cfg=eval_cfg)

    before_h = _metrics_block(
        start=h_start, end=h_end, shops=shops, top_n=top_n, weights=base, eval_cfg=eval_cfg
    )
    after_h = _metrics_block(
        start=h_start, end=h_end, shops=shops, top_n=top_n, weights=trial, eval_cfg=eval_cfg
    )
    ok_h, gain_h, rows_h = _improved(before_h, after_h, shops, eval_cfg=eval_cfg)

    flat = _rows_flat(rows_e) and _rows_flat(rows_h)
    is_control = bool(hypothesis.get("control"))
    passed_primary = ok_e and gain_e
    passed_holdout = ok_h and gain_h

    if is_control:
        status = "validator_warning" if (passed_primary and passed_holdout) else "control_ok"
        decision = "reject"
    elif flat and not is_control:
        status = "no_signal"
        decision = "reject"
    elif passed_primary and passed_holdout:
        status = "supported"
        decision = "hold_for_review"
    elif passed_primary and not passed_holdout:
        status = "spurious_suspect"
        decision = "reject"
    elif not passed_primary:
        status = "rejected"
        decision = "reject"
    else:
        status = "inconclusive"
        decision = "reject"

    health = metric_health_score(after_h if after_h else after_e, eval_cfg=eval_cfg)
    gate_ok, gate_reason = weight_auto_adopt_allowed(
        status=status,
        passed_holdout=passed_holdout,
        flat=flat,
        rows_e=rows_e,
        rows_h=rows_h,
        label_status=str(hypothesis.get("label_status") or ""),
        metric_health=float(health.get("score") or 0.0),
        policy=policy,
        premises_status=str(hypothesis.get("premises_status") or ""),
    )
    # 採用は「明示要求」かつ全ゲート通過時だけ。日次 research は adopt=False。
    if status == "supported" and bool(adopt) and gate_ok:
        decision = "adopt"
        save_score_weights(trial, shop_key=body)
    elif status == "supported":
        decision = "candidate"

    result = {
        "at": _now(),
        "id": hid,
        "shop_key": body,
        "title": hypothesis.get("title"),
        "source": hypothesis.get("source"),
        "kind": "weight",
        "status": status,
        "decision": decision,
        "flat": flat,
        "adopt_gate_ok": gate_ok,
        "adopt_gate_reason": gate_reason,
        "promotion_requested": bool(adopt),
        "trial_weights": asdict(trial),
        "metric_health": health,
        "explore_period": [e_start.isoformat(), e_end.isoformat()],
        "holdout_period": [h_start.isoformat(), h_end.isoformat()],
        "explore": {"passed": passed_primary, "rows": rows_e},
        "holdout": {"passed": passed_holdout, "rows": rows_h},
        "falsify_checklist": hypothesis.get("falsify") or [],
        "alt_explanations": hypothesis.get("alt_explanations") or [],
        "interpretation": _interpret(status, hypothesis),
        "weights_adopted": decision == "adopt",
        "metrics_adopted": False,
    }
    log = _load_yaml_list(RESEARCH_LOG)
    log.append(result)
    _save_yaml_list(RESEARCH_LOG, log)
    return result


def _metrics_block(
    *,
    start: date,
    end: date,
    shops: tuple[str, ...],
    top_n: int,
    weights: ScoreWeights,
    eval_cfg: EvalMetricConfig | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for shop in shops:
        out[shop] = evaluate_range_metrics(
            start=start,
            end=end,
            shop_key=shop,
            top_n=top_n,
            weights=weights,
            eval_cfg=eval_cfg,
        )
    return out


def _improved(
    before: dict[str, Any],
    after: dict[str, Any],
    shops: tuple[str, ...],
    *,
    eval_cfg: EvalMetricConfig | None = None,
) -> tuple[bool, bool, list[dict[str, Any]]]:
    """対象店の非悪化 & 改善。実験に渡した店だけが本体。

    primary_objective=lift のときはリフトを主、精度は副次。
    """
    primary = (eval_cfg or load_eval_metrics()).primary_objective
    decide = set(decision_shops(shops))
    rows: list[dict[str, Any]] = []
    for shop in shops:
        b, a = before[shop], after[shop]
        bp, ap = b.get("precision"), a.get("precision")
        bl, al = b.get("lift"), a.get("lift")
        ok = True
        gain = False
        if primary == "lift":
            if bl is not None and al is not None and al + 1e-9 < bl:
                ok = False
            # 精度の大幅悪化だけ禁止
            if bp is not None and ap is not None and ap + 0.05 < bp:
                ok = False
            if bl is not None and al is not None and al > bl + 1e-9:
                gain = True
            elif bp is not None and ap is not None and ap > bp + 1e-9:
                gain = True
        else:
            if bp is None or ap is None or ap + 1e-9 < bp:
                ok = False
            if bl is not None and al is not None and al + 1e-9 < bl:
                ok = False
            if (bp is not None and ap is not None and ap > bp + 1e-9) or (
                bl is not None and al is not None and al > bl + 1e-9
            ):
                gain = True
        rows.append(
            {
                "shop_key": shop,
                "before_precision": bp,
                "after_precision": ap,
                "before_lift": bl,
                "after_lift": al,
                "ok": ok,
                "gain": gain,
            }
        )
    primary_rows = [r for r in rows if r["shop_key"] in decide]
    if not primary_rows:
        primary_rows = rows
    all_ok = all(bool(r.get("ok")) for r in primary_rows)
    any_gain = any(bool(r.get("gain")) for r in primary_rows)
    return all_ok, any_gain, rows


def _interpret(status: str, hypothesis: dict[str, Any]) -> str:
    alts = " / ".join(hypothesis.get("alt_explanations") or []) or "期間運・ラベル副作用"
    if status == "no_signal":
        return (
            "仮説を変えても精度・リフトが動かない＝重みが効いていないか指標が鈍い。"
            "次は指標仮説（潰れ除外・ラベル厳格化・リフト優先）を優先する。"
        )
    if status == "supported":
        return (
            "探索・ホールドアウト両方で支持。それでも代替説明 "
            f"（{alts}）は残る。採用は自動ゲート通過時のみ。"
        )
    if status == "spurious_suspect":
        return (
            "探索では改善したがホールドアウトで落ちた → 偶然の可能性大。"
            f"代替説明を優先: {alts}"
        )
    if status == "rejected":
        return "主検証で改善せず（数字は動いたが良くならなかった）。この仮説は下げて次へ。"
    if status == "validator_warning":
        return "ノイズ対照が通った。検証器が甘いか期間が短すぎる。採用停止して見直す。"
    if status == "control_ok":
        return "ノイズ対照は改善せず（検証器は一応機能）。"
    return "判断保留。追加データか別仮説へ。"


def _shop_hyp_budget(n_shops: int, total: int) -> list[int]:
    n = max(1, n_shops)
    total = max(0, int(total))
    if total >= n:
        base, rem = divmod(total, n)
        return [base + (1 if i < rem else 0) for i in range(n)]
    return [1 if i < total else 0 for i in range(n)]


def _merge_label_gates(gates: list[dict[str, Any]]) -> dict[str, Any]:
    if not gates:
        return {"ok": False, "status": "fail"}
    statuses = [str(g.get("status") or "") for g in gates]
    if all(s == "fail" for s in statuses):
        status = "fail"
    elif any(s == "fail" for s in statuses) or any(s == "provisional" for s in statuses):
        status = "provisional"
    else:
        status = "pass"
    return {
        "ok": status == "pass",
        "status": status,
        "allow_research": any(bool(g.get("allow_research")) for g in gates),
        "metrics_provisional": any(bool(g.get("metrics_provisional")) for g in gates),
        "claim": "店ごとにラベル健全を見る（1店舗が1本体）",
        "next": "店別ゲートを見る",
        "per_shop": gates,
        "issues": [i for g in gates for i in (g.get("issues") or [])],
        "top_collapsed": [x for g in gates for x in (g.get("top_collapsed") or [])][:8],
    }


def _run_research_loop_per_shop(
    *,
    start: date,
    end: date,
    shops: tuple[str, ...],
    top_n: int,
    max_hypotheses: int,
    adopt: bool,
    skip_label_gate: bool,
    policy: dict[str, Any],
) -> dict[str, Any]:
    discovery_days = max(28, int(policy.get("factor_discovery_days") or 90))
    discovery_start = end - timedelta(days=discovery_days - 1)
    factor_catalog = discover_setting_factors(
        shops=shops,
        start=discovery_start,
        end=end,
        write=True,
    )
    max_factor_queue = max(1, int(policy.get("max_factor_candidates_in_queue") or 8))
    factor_candidates = factor_queue_candidates(
        factor_catalog,
        max_screen_candidates=max_factor_queue,
    )
    reuse = {
        "factor_catalog": factor_catalog,
        "factor_candidates": factor_candidates,
    }
    budgets = _shop_hyp_budget(len(shops), max_hypotheses)
    parts: list[dict[str, Any]] = []
    for shop, budget in zip(shops, budgets):
        if budget <= 0:
            continue
        parts.append(
            run_research_loop(
                start=start,
                end=end,
                shops=(shop,),
                top_n=top_n,
                max_hypotheses=budget,
                adopt=adopt,
                skip_label_gate=skip_label_gate,
                _reuse=reuse,
            )
        )
    queues: list[dict[str, Any]] = []
    seen_q: set[str] = set()
    results: list[dict[str, Any]] = []
    next_actions: list[str] = []
    for shop, part in zip(
        [s for s, b in zip(shops, budgets) if b > 0],
        parts,
    ):
        for h in part.get("hypothesis_queue") or []:
            key = f"{shop}:{h.get('id')}"
            if key in seen_q:
                continue
            seen_q.add(key)
            queues.append({**h, "shop_key": shop})
        results.extend(part.get("results") or [])
        for a in part.get("next_actions") or []:
            tagged = f"[{shop}] {a}"
            if tagged not in next_actions:
                next_actions.append(tagged)
    gates = [p.get("label_gate") or {} for p in parts]
    premises = [p.get("premises_gate") or {} for p in parts]
    phases = [str(p.get("phase") or "") for p in parts]
    if any(ph == "label_gate" for ph in phases) and not any(
        ph.startswith("research") for ph in phases
    ):
        phase = "label_gate"
    elif any("provisional" in ph for ph in phases):
        phase = "research_provisional"
    else:
        phase = "research"
    merged_pg = premises[0] if premises else {}
    if any(str(g.get("status")) == "fail" for g in premises):
        merged_pg = {**merged_pg, "status": "fail"}
    elif any(str(g.get("status")) in {"provisional", "untested"} for g in premises):
        merged_pg = {**merged_pg, "status": "provisional"}
    payload = {
        "phase": phase,
        "shops": list(shops),
        "per_shop_body": True,
        "label_gate": _merge_label_gates(gates),
        "premises_gate": {**merged_pg, "per_shop": premises},
        "factor_discovery": factor_catalog.get("summary") or {},
        "hypothesis_queue": queues,
        "results": results,
        "next_actions": next_actions[:20]
        or ["店ごとに仮説をためす"],
        "report_paths": (parts[0].get("report_paths") if parts else {}),
        "shop_runs": [
            {
                "shop_key": s,
                "phase": p.get("phase"),
                "label_status": (p.get("label_gate") or {}).get("status"),
                "n_results": len(p.get("results") or []),
            }
            for s, p in zip([s for s, b in zip(shops, budgets) if b > 0], parts)
        ],
    }
    _save_yaml_list(HYPOTHESIS_QUEUE, queues)
    return payload


def run_research_loop(
    *,
    start: date,
    end: date,
    shops: tuple[str, ...] | None = None,
    top_n: int = 5,
    max_hypotheses: int = 0,
    adopt: bool = False,
    skip_label_gate: bool = False,
    _reuse: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """自律研究の1周。複数店なら店ごとに本体として回す。"""
    shops = shops or DEFAULT_IMPROVE_SHOPS
    policy = load_research_policy()
    if max_hypotheses is None or max_hypotheses <= 0:
        max_hypotheses = int(policy.get("max_hypotheses_per_day") or 4)
    if (
        _reuse is None
        and bool(policy.get("per_shop_body", True))
        and len(shops) > 1
    ):
        return _run_research_loop_per_shop(
            start=start,
            end=end,
            shops=shops,
            top_n=top_n,
            max_hypotheses=max_hypotheses,
            adopt=adopt,
            skip_label_gate=skip_label_gate,
            policy=policy,
        )
    gate = assert_label_health(shops=shops, as_of=end)
    premises_gate = assert_premises(shops=shops)
    if _reuse:
        factor_catalog = _reuse.get("factor_catalog") or {}
        factor_candidates = list(_reuse.get("factor_candidates") or [])
    else:
        discovery_days = max(28, int(policy.get("factor_discovery_days") or 90))
        discovery_start = end - timedelta(days=discovery_days - 1)
        factor_catalog = discover_setting_factors(
            shops=shops,
            start=discovery_start,
            end=end,
            write=True,
        )
        max_factor_queue = max(
            1, int(policy.get("max_factor_candidates_in_queue") or 8)
        )
        factor_candidates = factor_queue_candidates(
            factor_catalog,
            max_screen_candidates=max_factor_queue,
        )
    queue = collect_hypotheses(
        start=start,
        end=end,
        shops=shops,
        top_n=top_n,
        factor_candidates=factor_candidates,
    )
    # 前提テスト候補をキューへ（重複は _add 側で弾くため再保存）
    for cand in invent_premise_test_candidates(premises_gate):
        hid = str(cand.get("id") or "")
        if hid and not any(h.get("id") == hid for h in queue):
            queue.append({**cand, "runnable": False, "manual_only": True})
    queue.sort(key=lambda x: (int(x.get("priority") or 99), str(x.get("id"))))
    _save_yaml_list(HYPOTHESIS_QUEUE, queue)

    results: list[dict[str, Any]] = []
    allow = bool(gate.get("allow_research")) or skip_label_gate
    if not skip_label_gate and not allow:
        return {
            "phase": "label_gate",
            "label_gate": gate,
            "premises_gate": premises_gate,
            "factor_discovery": factor_catalog.get("summary") or {},
            "hypothesis_queue": queue,
            "results": [],
            "next_actions": [
                "ラベル構造問題（欠損・高設定率崩壊）の修正",
                "詳細未取得の埋め直し",
                "ゲート通過後に research を再実行",
            ],
            "report_paths": {
                "queue": str(HYPOTHESIS_QUEUE),
                "log": str(RESEARCH_LOG),
                "feature_gap": str(REPORT_DIR / "setting_feature_gap.yaml"),
                "factor_catalog": str(FACTOR_CATALOG_LATEST),
            },
        }

    cooldown = int(policy.get("hyp_cooldown_days") or 3)
    critique_cd = int(policy.get("critique_auto_cooldown_days") or cooldown)
    tried = 0
    for hyp in queue:
        if tried >= max_hypotheses:
            break
        if hyp.get("control"):
            continue
        if not hyp.get("runnable", True):
            continue
        hid = str(hyp.get("id") or "")
        src = str(hyp.get("source") or "")
        cd = critique_cd if src.startswith("critique_auto") else cooldown
        if hid and _recently_tried(
            hid,
            cooldown_days=cd,
            as_of=end,
            shop_key=shops[0] if shops else None,
        ):
            continue
        # 失敗前提依存はスキップ結果として残す
        blocked = premise_blocks_hypothesis(hyp, premises_gate)
        hyp = {
            **hyp,
            "label_status": gate.get("status"),
            "premises_status": premises_gate.get("status"),
            "premises_gate": premises_gate,
        }
        if blocked:
            results.append(
                {
                    "at": _now(),
                    "id": hid,
                    "title": hyp.get("title"),
                    "source": hyp.get("source"),
                    "kind": hyp.get("kind"),
                    "status": "skipped",
                    "decision": "blocked_by_premise",
                    "reason": blocked,
                }
            )
            # 前提ブロックは検証枠を消費しない（研究をもっと回す）
            continue
        results.append(
            verify_hypothesis(
                hypothesis=hyp,
                start=start,
                end=end,
                shops=shops,
                top_n=top_n,
                adopt=adopt,
            )
        )
        tried += 1

    # 対照を1回
    control = next((h for h in queue if h.get("control")), None)
    if control is not None:
        results.append(
            verify_hypothesis(
                hypothesis={
                    **control,
                    "label_status": gate.get("status"),
                    "premises_status": premises_gate.get("status"),
                },
                start=start,
                end=end,
                shops=shops,
                top_n=top_n,
                adopt=False,
            )
        )

    tried_ids = {
        str(r.get("id"))
        for r in results
        if r.get("id")
        and str(r.get("status") or "") not in {"skipped"}
        and str(r.get("decision") or "") != "blocked_by_premise"
    }
    if tried_ids:
        mark_auto_actions_tried(tried_ids)

    next_actions = _next_actions(gate, results, queue, premises_gate=premises_gate)
    phase = "research_provisional" if gate.get("metrics_provisional") else "research"
    if premises_gate.get("status") in {"fail", "provisional"} and phase == "research":
        phase = "research_provisional"
    return {
        "phase": phase,
        "label_gate": gate,
        "premises_gate": premises_gate,
        "factor_discovery": factor_catalog.get("summary") or {},
        "hypothesis_queue": [
            {
                k: h.get(k)
                for k in (
                    "id",
                    "title",
                    "source",
                    "priority",
                    "runnable",
                    "kind",
                    "depends_premises",
                )
            }
            for h in queue
        ],
        "results": results,
        "next_actions": next_actions,
        "report_paths": {
            "queue": str(HYPOTHESIS_QUEUE),
            "log": str(RESEARCH_LOG),
            "seeds": str(EXTERNAL_SEEDS),
            "feature_gap": str(REPORT_DIR / "setting_feature_gap.yaml"),
            "factor_catalog": str(FACTOR_CATALOG_LATEST),
            "inventions": str(
                PROJECT_ROOT / "data" / "reports" / "setting_hypothesis_inventions.yaml"
            ),
        },
    }


def _next_actions(
    gate: dict[str, Any],
    results: list[dict[str, Any]],
    queue: list[dict[str, Any]],
    *,
    premises_gate: dict[str, Any] | None = None,
) -> list[str]:
    actions: list[str] = []
    status = gate.get("status")
    if status == "fail":
        actions.append("ラベル構造問題の解消（研究停止中）")
    elif status == "provisional":
        actions.append("精度数字は暫定。潰れ残り機種の個別ラベル対応を並行")
        for row in (gate.get("top_collapsed") or [])[:5]:
            actions.append(f"潰れ候補: {row.get('machine')} (出現{row.get('hits')})")
    elif not gate.get("ok"):
        actions.append("ラベルゲート未通過の解消")
    pg = premises_gate or {}
    if pg.get("status") == "fail":
        for pid in (pg.get("failed_premise_ids") or [])[:3]:
            actions.append(f"失敗前提の再検証: {pid}")
    elif pg.get("status") in {"provisional", "untested"} or pg.get("provisional_premise_ids"):
        actions.append("未検証前提あり。premise_test 候補を確認")
    supported = [r for r in results if r.get("status") == "supported"]
    spurious = [r for r in results if r.get("status") == "spurious_suspect"]
    warned = [r for r in results if r.get("status") == "validator_warning"]
    if warned:
        actions.append("検証器見直し（期間を延ばす / 指標を厳しく）")
    if supported:
        actions.append(
            "支持された仮説の再検証（別期間）と、代替説明の潰し込み"
        )
    if spurious:
        actions.append("偶然疑いの仮説は捨て、代替説明側の仮説をキュー上位へ")
    pending = [h for h in queue if h.get("runnable") and not h.get("control")]
    tried_ids = {r.get("id") for r in results}
    left = [h for h in pending if h.get("id") not in tried_ids]
    if left:
        actions.append(f"未検証仮説が{len(left)}件残。次周で継続")
    feature_specs = [h for h in queue if h.get("kind") == "feature_spec"]
    if feature_specs:
        actions.append(
            f"特徴量候補が{len(feature_specs)}件。"
            "実装してから runnable にする（推測値の本番投入禁止）"
        )
    factor_screens = [h for h in queue if h.get("kind") == "factor_screen"]
    if factor_screens:
        actions.append(
            f"既存ノブ外の再現候補が{len(factor_screens)}件。"
            "交絡確認後にだけ予測特徴として実装する"
        )
    unrunnable = [
        h
        for h in queue
        if h.get("runnable") is False and h.get("kind") not in {"feature_spec", "premise_test"}
    ]
    if unrunnable:
        actions.append(
            f"外部シード未実装が{len(unrunnable)}件。"
            f" config/setting_hypothesis_seeds.yaml と HYPOTHESIS_BANK を接続"
        )
    if not actions:
        actions.append("新規仮説をネット/現場メモから seeds に追加して再実行")
    return actions


def _scoreboard_md_prefix(payload: dict[str, Any]) -> str:
    """研究レポートの先頭は台出し成績。やり直し精度を本体にしない。"""
    existing = payload.get("scoreboard_md")
    if isinstance(existing, str) and existing.strip():
        return existing.strip() + "\n\n---\n\n"
    try:
        from slot_analyzer.setting_scoreboard import SCOREBOARD_LATEST_MD

        if SCOREBOARD_LATEST_MD.exists():
            text = SCOREBOARD_LATEST_MD.read_text(encoding="utf-8").strip()
            if text:
                return text + "\n\n---\n\n"
    except OSError:
        pass
    return (
        "# 台出し成績（目標）\n"
        "朝出した本命の答え合わせが未作成。"
        "下の研究数字はやり直し精度であり、目標ではない。\n\n---\n\n"
    )


def format_research_report(payload: dict[str, Any]) -> str:
    names = {k: s.name for k, s in load_config().shops.items()}
    lines = [
        _scoreboard_md_prefix(payload),
        "# 設置狙い 自律研究レポート（補助）",
        f"phase: {payload.get('phase')}",
        f"shops: {', '.join(payload.get('shops') or [])}",
        "",
        "## ラベル健全ゲート（主張の検証）",
    ]
    gate = payload.get("label_gate") or {}
    status = str(gate.get("status") or ("pass" if gate.get("ok") else "fail")).upper()
    lines.append(f"- 主張: {gate.get('claim')}")
    lines.append(f"- 結果: {status}")
    if gate.get("metrics_provisional"):
        lines.append("- 注意: 精度数字は暫定（主張は未達）")
    lines.append(f"- 次: {gate.get('next')}")
    for issue in gate.get("issues") or []:
        lines.append(f"  - {issue}")
    for row in gate.get("top_collapsed") or []:
        lines.append(f"  - 潰れ候補: {row.get('machine')} x{row.get('hits')}")
    lines.append("")

    lines.append("## 前提ゲート（信号の意味）")
    pg = payload.get("premises_gate") or {}
    lines.append(f"- 主張: {pg.get('claim')}")
    lines.append(f"- 結果: {str(pg.get('status') or 'n/a').upper()}")
    lines.append(f"- 次: {pg.get('next')}")
    for prem in (pg.get("premises") or [])[:8]:
        lines.append(
            f"  - [{prem.get('status')}] {prem.get('id')}: {prem.get('claim')}"
        )
    lines.append("")

    discovery = payload.get("factor_discovery") or {}
    lines.append("## 新要因の自動発見（相関スクリーニング）")
    lines.append(f"- 調査要因数: {discovery.get('screened', 0)}")
    lines.append(f"- 再現候補: {discovery.get('interesting', 0)}")
    lines.append(
        f"- 外部出典・追加データ待ち: {discovery.get('unmeasurable_ideas', 0)}"
    )
    lines.append("- 注意: 候補は本番へ自動反映しない")
    lines.append("")

    lines.append("## 仮説キュー")
    for h in payload.get("hypothesis_queue") or []:
        run = "run" if h.get("runnable", True) else "seed-only"
        lines.append(
            f"- [{h.get('priority')}] {h.get('id')} / {h.get('title')} "
            f"({h.get('source')}, {run})"
        )
    lines.append("")

    lines.append("## 検証結果")
    if not payload.get("results"):
        lines.append("- （未実施）")
    for r in payload.get("results") or []:
        lines.append(
            f"### {r.get('shop_key') or ''} {r.get('id')} → {r.get('status')} / decision={r.get('decision')}"
        )
        lines.append(f"- {r.get('interpretation')}")
        for row in (r.get("explore") or {}).get("rows") or []:
            name = names.get(row["shop_key"], row["shop_key"])
            bp, ap = row.get("before_precision"), row.get("after_precision")
            lines.append(
                f"- 探索 {name}: {bp and f'{bp:.0%}'}→{ap and f'{ap:.0%}'} "
                f"{'OK' if row.get('ok') else 'NG'}"
            )
        for row in (r.get("holdout") or {}).get("rows") or []:
            name = names.get(row["shop_key"], row["shop_key"])
            bp, ap = row.get("before_precision"), row.get("after_precision")
            lines.append(
                f"- 反証 {name}: {bp and f'{bp:.0%}'}→{ap and f'{ap:.0%}'} "
                f"{'OK' if row.get('ok') else 'NG'}"
            )
        lines.append("")

    lines.append("## 次アクション")
    for a in payload.get("next_actions") or []:
        lines.append(f"- {a}")
    lines.append("")
    paths = payload.get("report_paths") or {}
    if paths:
        lines.append("## ファイル")
        for k, v in paths.items():
            lines.append(f"- {k}: `{v}`")
    return "\n".join(lines) + "\n"


def write_research_report(payload: dict[str, Any], text: str | None = None) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"setting_research_{_now().replace(':', '').replace('-', '')}.md"
    # stable name too
    latest = REPORT_DIR / "setting_research_latest.md"
    body = text or format_research_report(payload)
    path.write_text(body, encoding="utf-8")
    latest.write_text(body, encoding="utf-8")
    return latest
