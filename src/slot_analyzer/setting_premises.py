# -*- coding: utf-8 -*-
"""設置狙いの前提レジストリと特徴量ギャップ監査。

ラベル健全ゲートとは別に、「島厚＝配分意図」などの意味前提と、
データはあるが予測・仮説に未接続の項目を可視化する。
"""
from __future__ import annotations

from dataclasses import fields
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.config import CONFIG_DIR, PROJECT_ROOT
from slot_analyzer.machine_master import load_machine_specs
from slot_analyzer.setting_dai_pred import EvalMetricConfig, ScoreWeights
from slot_analyzer.setting_improve import REPORT_DIR
from slot_analyzer.setting_metric_hypotheses import METRIC_HYPOTHESIS_BANK
from slot_analyzer.setting_rca import HYPOTHESIS_BANK
from slot_analyzer.setting_score import compute_setting_identifiability

PREMISES_PATH = CONFIG_DIR / "setting_premises.yaml"
FEATURE_GAP_PATH = REPORT_DIR / "setting_feature_gap.yaml"

# score_dai_contributions が実際に出す寄与キー
LIVE_CONTRIB_KEYS = (
    "末尾",
    "島厚",
    "機種厚",
    "台歴厚",
    "前日補助",
    "前日高設定ボーナス",
    "前日差枚減点",
    "イベント",
)

# スペック側にあるが予測特徴としては未接続のもの
SPEC_SIDE_KEYS = (
    "combined",
    "bb",
    "reg",
    "toku_max",
    "設定判別力",
    "機械割",  # 未整備（予約）
)


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def load_premises(path: Path | None = None) -> list[dict[str, Any]]:
    p = path or PREMISES_PATH
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    rows = list(raw.get("premises") or [])
    return [r for r in rows if isinstance(r, dict) and r.get("id")]


def _check_theory_identifiability_coverage() -> dict[str, Any]:
    specs = load_machine_specs()
    if not specs:
        return {
            "status": "fail",
            "detail": "機種スペックが空",
            "high": 0,
            "medium": 0,
            "low": 0,
            "none": 0,
            "n": 0,
        }
    tallies = {"high": 0, "medium": 0, "low": 0, "none": 0}
    for spec in specs.values():
        ident = compute_setting_identifiability(spec)
        tallies[ident.level] = tallies.get(ident.level, 0) + 1
    n = len(specs)
    usable = tallies["high"] + tallies["medium"]
    if usable <= 0:
        status = "fail"
        detail = "判別可能な機種がほぼない"
    elif usable / n < 0.15:
        status = "fail"
        detail = f"判別可能機種が少なすぎる ({usable}/{n})"
    elif tallies["high"] == 0:
        status = "provisional"
        detail = f"high が0。medium={tallies['medium']} / {n}"
    else:
        status = "pass"
        detail = f"high={tallies['high']} medium={tallies['medium']} / {n}"
    return {"status": status, "detail": detail, "n": n, **tallies}


_CHECK_FUNCS = {
    "theory_identifiability_coverage": _check_theory_identifiability_coverage,
}


def assert_premises(
    *,
    shops: tuple[str, ...] | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    """前提を評価する。未実装チェックは untested のまま残す。"""
    _ = shops  # 店別前提チェックの将来拡張用
    premises = load_premises(path)
    results: list[dict[str, Any]] = []
    fail_ids: list[str] = []
    provisional_ids: list[str] = []
    for prem in premises:
        pid = str(prem["id"])
        check = str(prem.get("check") or "")
        fn = _CHECK_FUNCS.get(check)
        row = {
            "id": pid,
            "claim": prem.get("claim"),
            "severity": prem.get("severity") or "medium",
            "check": check,
            "depends_features": list(prem.get("depends_features") or []),
            "falsify": list(prem.get("falsify") or []),
            "note": prem.get("note"),
        }
        if fn is None:
            row["status"] = "untested"
            row["detail"] = "自動チェック未実装（反証条件のみ登録）"
        else:
            out = fn()
            row["status"] = out.get("status") or "untested"
            row["detail"] = out.get("detail")
            row["metrics"] = {
                k: v for k, v in out.items() if k not in {"status", "detail"}
            }
        if row["status"] == "fail":
            fail_ids.append(pid)
        elif row["status"] == "provisional":
            provisional_ids.append(pid)
        results.append(row)

    if fail_ids:
        status = "fail"
        allow = False
        next_msg = "失敗した前提に依存する仮説は自動採用しない"
    elif provisional_ids:
        status = "provisional"
        allow = True
        next_msg = "前提は暫定。依存仮説は検証継続可・自動採用は慎重に"
    else:
        # 全部 untested/pass
        if any(r["status"] == "untested" for r in results):
            status = "provisional"
            allow = True
            next_msg = "未検証前提あり。研究は進めてよいが前提依存の採用は制限"
        else:
            status = "pass"
            allow = True
            next_msg = "登録前提はゲート通過"

    return {
        "claim": "設置予測の主要前提はデータで検証されている",
        "status": status,
        "ok": status != "fail",
        "allow_research": allow,
        "failed_premise_ids": fail_ids,
        "provisional_premise_ids": provisional_ids,
        "premises": results,
        "next": next_msg,
        "at": _now(),
    }


def premise_blocks_hypothesis(
    hypothesis: dict[str, Any],
    premises_gate: dict[str, Any] | None,
) -> str | None:
    """失敗前提に依存する仮説ならブロック理由を返す。"""
    if not premises_gate:
        return None
    failed = set(premises_gate.get("failed_premise_ids") or [])
    if not failed:
        return None
    deps = set(hypothesis.get("depends_premises") or [])
    # バンク側の depends_premises
    hid = str(hypothesis.get("id") or "")
    bank = HYPOTHESIS_BANK.get(hid) or METRIC_HYPOTHESIS_BANK.get(hid) or {}
    deps |= set(bank.get("depends_premises") or [])
    hit = sorted(deps & failed)
    if hit:
        return f"失敗前提に依存: {', '.join(hit)}"
    return None


def audit_feature_coverage(
    *,
    write: bool = True,
) -> dict[str, Any]:
    """ScoreWeights / 寄与 / バンク / スペックの接続ギャップを出す。"""
    weight_fields = {f.name for f in fields(ScoreWeights)}
    eval_fields = {f.name for f in fields(EvalMetricConfig)}
    bank_features = {
        str(v.get("feature"))
        for v in HYPOTHESIS_BANK.values()
        if v.get("feature")
    }
    metric_ids = set(METRIC_HYPOTHESIS_BANK)

    # invent knobs は遅延 import（循環回避）
    from slot_analyzer.setting_hypothesis_invent import _FEATURE_KNOBS

    invent_features = set(_FEATURE_KNOBS)

    gaps: list[dict[str, Any]] = []

    # 寄与にあるが invent に無い
    for key in LIVE_CONTRIB_KEYS:
        invent_key = "前日差枚" if key == "前日差枚減点" else key
        if invent_key not in invent_features and key not in invent_features:
            gaps.append(
                {
                    "kind": "contrib_without_invent",
                    "item": key,
                    "note": "予測寄与はあるが発明ノブ未接続",
                }
            )
        if invent_key not in bank_features and key not in bank_features:
            # 前日高設定は前日補助バンクに含まれることが多いので緩和
            if key in {"前日高設定ボーナス"}:
                continue
            gaps.append(
                {
                    "kind": "contrib_without_bank",
                    "item": key,
                    "note": "予測寄与はあるが仮説バンクに feature 未登録",
                }
            )

    # スペック指標 → 予測未接続
    specs = load_machine_specs()
    has_combined = any(
        1 in s.theoretical and "combined" in s.theoretical[1] for s in specs.values()
    )
    has_toku = any(
        any("toku_max" in b for b in s.theoretical.values()) for s in specs.values()
    )
    if has_combined:
        gaps.append(
            {
                "kind": "spec_not_in_predict",
                "item": "combined/AT初当理論",
                "note": "ラベル用。翌日予測の直接特徴には未使用（判別力経由のみ）",
            }
        )
    if has_toku:
        gaps.append(
            {
                "kind": "spec_not_in_predict",
                "item": "toku_max",
                "note": "ラベル/代理。予測加点には未使用",
            }
        )
    gaps.append(
        {
            "kind": "spec_missing",
            "item": "機械割",
            "note": "YAML未整備。出典付き追加まで予測に使わない",
        }
    )

    # 判別力フィールドはあるがデフォルト無効
    if "use_identifiability" in eval_fields:
        gaps.append(
            {
                "kind": "flag_default_off",
                "item": "use_identifiability",
                "note": "EvalMetricConfig にあるが既定OFF。metric_use_identifiability で検証",
            }
        )
    if "identifiability_machine_trust" in weight_fields:
        gaps.append(
            {
                "kind": "flag_default_off",
                "item": "identifiability_machine_trust",
                "note": "ScoreWeights 既定0。enable_identifiability_machine_trust で検証",
            }
        )

    # reason_*_lift は寄与理由閾値で invent 対象外
    unused_weightish = sorted(
        f
        for f in weight_fields
        if f.startswith("reason_")
    )

    payload = {
        "at": _now(),
        "live_contrib": list(LIVE_CONTRIB_KEYS),
        "invent_features": sorted(invent_features),
        "bank_features": sorted(bank_features),
        "metric_hypothesis_ids": sorted(metric_ids),
        "reason_only_weights": unused_weightish,
        "gaps": gaps,
        "summary": {
            "gap_count": len(gaps),
            "spec_count": len(specs),
        },
    }
    if write:
        FEATURE_GAP_PATH.parent.mkdir(parents=True, exist_ok=True)
        with FEATURE_GAP_PATH.open("w", encoding="utf-8") as handle:
            yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
    return payload


def invent_gap_candidates(gap_payload: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """ギャップから runnable=False の研究候補を作る。"""
    gap = gap_payload or audit_feature_coverage(write=False)
    out: list[dict[str, Any]] = []
    for g in gap.get("gaps") or []:
        kind = str(g.get("kind") or "")
        item = str(g.get("item") or "")
        if kind == "spec_not_in_predict":
            if "機械割" in item:
                continue
            out.append(
                {
                    "id": f"feature_spec_{_slug(item)}",
                    "title": f"研究候補: {item}を信頼度/特徴へ接続",
                    "kind": "feature_spec",
                    "runnable": False,
                    "manual_only": True,
                    "priority": 60,
                    "observe": item,
                    "falsify": [
                        "explore+holdout でリフト改善しない",
                        "機種偏りだけで説明できる",
                    ],
                    "provenance": {
                        "source": "feature_gap_audit",
                        "confidence": "low",
                        "note": g.get("note"),
                    },
                    "depends_premises": ["theory_identifiable"],
                }
            )
        if kind == "spec_missing" and item == "機械割":
            out.append(
                {
                    "id": "feature_spec_payout_pct",
                    "title": "研究候補: 機械割を出典付きでスペック化し判別力へ",
                    "kind": "feature_spec",
                    "runnable": False,
                    "manual_only": True,
                    "priority": 70,
                    "observe": "機械割",
                    "falsify": ["出典不足のまま推測値を入れない"],
                    "provenance": {
                        "source": "feature_gap_audit",
                        "confidence": "low",
                        "note": g.get("note"),
                    },
                }
            )
        if kind == "flag_default_off" and item == "use_identifiability":
            out.append(
                {
                    "id": "metric_use_identifiability",
                    "title": METRIC_HYPOTHESIS_BANK["metric_use_identifiability"]["title"],
                    "kind": "metric",
                    "runnable": True,
                    "priority": 12,
                    "depends_premises": ["theory_identifiable"],
                    "falsify": [
                        "店別リフト改善なし",
                        "ホールドアウト悪化",
                    ],
                    "provenance": {
                        "source": "feature_gap_audit",
                        "confidence": "medium",
                    },
                }
            )
        if kind == "flag_default_off" and item == "identifiability_machine_trust":
            out.append(
                {
                    "id": "enable_identifiability_machine_trust",
                    "title": HYPOTHESIS_BANK["enable_identifiability_machine_trust"][
                        "title"
                    ],
                    "kind": "weight",
                    "runnable": True,
                    "priority": 14,
                    "depends_premises": [
                        "theory_identifiable",
                        "machine_thickness_reproducible",
                    ],
                    "falsify": [
                        "対象店で改善しない",
                        "ホールドアウトで消える",
                    ],
                    "provenance": {
                        "source": "feature_gap_audit",
                        "confidence": "medium",
                    },
                }
            )
    # 重複排除
    seen: set[str] = set()
    uniq: list[dict[str, Any]] = []
    for row in out:
        hid = str(row["id"])
        if hid in seen:
            continue
        seen.add(hid)
        uniq.append(row)
    return uniq


def _slug(text: str) -> str:
    keep = []
    for ch in text.lower():
        if ch.isalnum():
            keep.append(ch)
        elif ch in {"/", " ", "-", "_", "・"}:
            keep.append("_")
    s = "".join(keep).strip("_")
    while "__" in s:
        s = s.replace("__", "_")
    return s[:40] or "item"


def invent_premise_test_candidates(
    premises_gate: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """未検証・失敗前提から premise_test 候補を出す。"""
    if not premises_gate:
        return []
    out: list[dict[str, Any]] = []
    for prem in premises_gate.get("premises") or []:
        status = str(prem.get("status") or "")
        if status not in {"untested", "fail", "provisional"}:
            continue
        pid = str(prem.get("id") or "")
        out.append(
            {
                "id": f"premise_test_{pid}",
                "title": f"前提検証: {prem.get('claim')}",
                "kind": "premise_test",
                "runnable": False,
                "manual_only": True,
                "priority": 55 if status != "fail" else 8,
                "depends_premises": [pid],
                "falsify": list(prem.get("falsify") or []),
                "observe": ",".join(prem.get("depends_features") or []),
                "provenance": {
                    "source": "premise_registry",
                    "confidence": "low",
                    "note": prem.get("detail") or prem.get("note"),
                },
            }
        )
    return out
