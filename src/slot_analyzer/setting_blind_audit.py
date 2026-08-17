"""二重AI監査: 検証役の結論を隠した事実だけで独立判定する。

方針:
- 監査側には trust / adopt / findings / interpretation を渡さない
- 監査側は数値・期間・店・試した仮説の生メトリクスだけを見る
- 両者が信用し、かつ仮説を credit と見たときだけ昇格候補
- 本番採用はしない（promote 明示が別途必要）
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.setting_improve import PRIMARY_SETTING_SHOP, REPORT_DIR

AUDIT_FACTS_LATEST = REPORT_DIR / "setting_audit_facts_latest.yaml"
BLIND_AUDIT_LATEST = REPORT_DIR / "setting_blind_audit_latest.yaml"
DUAL_AUDIT_LATEST = REPORT_DIR / "setting_dual_audit_latest.yaml"
PROMOTION_CANDIDATES = REPORT_DIR / "setting_promotion_candidates.yaml"
BLIND_LLM_PROMPT = REPORT_DIR / "setting_audit_blind_prompt.md"
EXTERNAL_AUDIT_RESPONSE = REPORT_DIR / "setting_audit_external_response.yaml"

# 監査側は検証側より少し厳しめ（独立性・過剰自信防止）
_AUDITOR_SUSPICIOUS_PRECISION = 0.65
_AUDITOR_SHOP_GAP = 0.30
_MIN_HOLD_GAIN = 1e-9
# 指標健全度は 0..100。測定ゆらぎを超える差だけ改善とみなす
_MIN_HEALTH_GAIN = 1.0
# 取得失敗日を除いた実測日がこれ未満なら、監査側は数字を薄いとみなす
_MIN_USABLE_DAYS = 5

_TRUST_RANK = {"do_not_trust": 0, "provisional": 1, "trust": 2}
_CREDIT_OK = frozenset({"credit"})


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _load_yaml(path: Path) -> Any:
    if not path.exists():
        return None
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _save_yaml(path: Path, obj: Any) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(obj, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return path


def _strip_row(row: dict[str, Any]) -> dict[str, Any]:
    """メトリクス行から判定語を除き、数値・識別子だけ残す。"""
    keep_keys = (
        "shop_key",
        "before_precision",
        "after_precision",
        "before_lift",
        "after_lift",
        "before_n",
        "after_n",
        "n_days",
        "n_labeled",
        "delta_precision",
        "delta_lift",
    )
    out: dict[str, Any] = {}
    for k in keep_keys:
        if k in row and row[k] is not None:
            out[k] = row[k]
    # 未知の数値キーも残す（結論語は除外）
    ban = {
        "passed",
        "improved",
        "ok",
        "status",
        "decision",
        "trust",
        "adopt",
        "interpretation",
        "reason",
        "msg",
    }
    for k, v in row.items():
        if k in out or k in ban:
            continue
        if isinstance(v, (int, float, str, bool)) and not str(k).endswith("_reason"):
            if isinstance(v, str) and v.lower() in {
                "supported",
                "reject",
                "adopt",
                "credit",
                "hold",
            }:
                continue
            out[k] = v
    return out


def _health_score(block: dict[str, Any] | None, key: str) -> float | None:
    val = (block or {}).get(key)
    if isinstance(val, dict):
        score = val.get("score")
        if isinstance(score, (int, float)):
            return float(score)
    return None


def _phase_facts(block: dict[str, Any] | None) -> dict[str, Any]:
    block = block or {}
    rows = [_strip_row(r) for r in (block.get("rows") or []) if isinstance(r, dict)]
    out: dict[str, Any] = {"rows": rows}
    # 指標仮説は精度ではなく健全度で測る。スコアは事実なので渡す
    before = _health_score(block, "health_before")
    after = _health_score(block, "health_after")
    if before is not None or after is not None:
        out["health_before"] = before
        out["health_after"] = after
    # passed 自体は研究エンジン結論なので監査事実からは外す
    return out


def build_audit_facts_packet(payload: dict[str, Any]) -> dict[str, Any]:
    """検証役の結論を含まない監査用事実パケット。"""
    gate = payload.get("label_gate") or {}
    premises = payload.get("premises_gate") or {}
    factors = payload.get("factor_discovery") or {}

    hyp_facts: list[dict[str, Any]] = []
    for r in payload.get("results") or []:
        if not isinstance(r, dict):
            continue
        hyp_facts.append(
            {
                "id": r.get("id"),
                "title": r.get("title"),
                "kind": r.get("kind"),
                "source": r.get("source"),
                "explore_period": r.get("explore_period"),
                "holdout_period": r.get("holdout_period"),
                "flat_numeric": r.get("flat"),
                "metric_health_score": (r.get("metric_health") or {}).get("score")
                if isinstance(r.get("metric_health"), dict)
                else None,
                "explore": _phase_facts(r.get("explore") if isinstance(r.get("explore"), dict) else None),
                "holdout": _phase_facts(r.get("holdout") if isinstance(r.get("holdout"), dict) else None),
                # エンジン判定は監査入力に入れない（監査側が再判定する）
            }
        )

    factor_candidates = []
    for c in (factors.get("candidates") or [])[:12]:
        if not isinstance(c, dict):
            continue
        factor_candidates.append(
            {
                "id": c.get("id"),
                "title": c.get("title"),
                "shop_key": c.get("shop_key"),
                "explore_delta": c.get("explore_delta"),
                "holdout_delta": c.get("holdout_delta"),
                "n_explore": c.get("n_explore"),
                "n_holdout": c.get("n_holdout"),
                "measurable": c.get("measurable"),
            }
        )

    return {
        "at": _now(),
        "role": "audit_facts_only",
        "note": "このパケットには検証役の trust/adopt/findings を含めない",
        "phase": payload.get("phase"),
        "as_of": payload.get("as_of"),
        "shops": list(payload.get("shops") or []),
        "days": payload.get("days"),
        "label_gate": {
            "status": gate.get("status") or ("pass" if gate.get("ok") else "fail"),
            "ok": bool(gate.get("ok")),
            "metrics_provisional": bool(gate.get("metrics_provisional")),
            "score": gate.get("score"),
            "shop_scores": gate.get("shop_scores"),
            "top_collapsed": list(gate.get("top_collapsed") or [])[:8],
            "per_shop_days": {
                shop: {
                    "checked_days": info.get("checked_days"),
                    "usable_days": info.get("usable_days"),
                    "skipped_days": info.get("skipped_days"),
                }
                for shop, info in (gate.get("per_shop") or {}).items()
                if isinstance(info, dict)
            },
            "excluded_dates": gate.get("excluded_dates") or {},
        },
        "premises_gate": {
            "status": premises.get("status"),
            "failed_premise_ids": list(premises.get("failed_premise_ids") or []),
            "provisional_premise_ids": list(premises.get("provisional_premise_ids") or []),
        },
        "hypotheses_tried": hyp_facts,
        "factor_screening": {
            "n_screened": factors.get("n_screened") or factors.get("screened_count"),
            "n_candidates": len(factor_candidates) or factors.get("n_candidates"),
            "n_needs_source": factors.get("n_needs_source"),
            "candidates": factor_candidates,
        },
        "forbidden_for_auditor": [
            "検証役の trust_level を推測して合わせない",
            "本番重みの採用指示を出さない",
            "未検証のネット知恵を信用判定に使わない",
        ],
    }


def _precision_pairs(rows: list[dict[str, Any]]) -> list[tuple[str, float, float]]:
    out: list[tuple[str, float, float]] = []
    for row in rows:
        bp, ap = row.get("before_precision"), row.get("after_precision")
        if isinstance(bp, (int, float)) and isinstance(ap, (int, float)):
            out.append((str(row.get("shop_key") or "?"), float(bp), float(ap)))
    return out


def _decision_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """合否は主店。主店キーが無い旧データは全行を同等扱い。"""
    tagged = [r for r in rows if r.get("shop_key") == PRIMARY_SETTING_SHOP]
    return tagged if tagged else list(rows)


def _phase_gain(rows: list[dict[str, Any]]) -> tuple[bool, bool, float]:
    """主店の非悪化 & 改善, 最大改善幅。"""
    pairs = _precision_pairs(_decision_rows(rows))
    if not pairs:
        return False, False, 0.0
    all_ok = True
    any_gain = False
    max_gain = 0.0
    for _, bp, ap in pairs:
        d = ap - bp
        max_gain = max(max_gain, d)
        if d < -1e-12:
            all_ok = False
        if d > _MIN_HOLD_GAIN:
            any_gain = True
    return all_ok, any_gain, max_gain


def _judge_metric_hypothesis(hyp: dict[str, Any], *, label_status: str) -> dict[str, Any]:
    """指標仮説は精度％ではなく指標健全度で判定する。"""
    e, h = hyp.get("explore") or {}, hyp.get("holdout") or {}
    e_gain = _delta(e.get("health_before"), e.get("health_after"))
    h_gain = _delta(h.get("health_before"), h.get("health_after"))
    base = {
        "id": hyp.get("id"),
        "explore_health_gain": e_gain,
        "holdout_health_gain": h_gain,
    }
    if e_gain is None or h_gain is None:
        return {**base, "verdict": "hold", "reason": "健全度スコアが取れず判定不能"}
    if e_gain < -_MIN_HEALTH_GAIN or h_gain < -_MIN_HEALTH_GAIN:
        return {**base, "verdict": "reject", "reason": "いずれかの期間で指標健全度が悪化"}
    if e_gain > _MIN_HEALTH_GAIN and h_gain > _MIN_HEALTH_GAIN:
        if label_status != "pass":
            return {**base, "verdict": "hold", "reason": "健全度は両期間改善だがラベルが暫定"}
        return {**base, "verdict": "credit", "reason": "指標健全度が両期間で改善（監査側再計算）"}
    if e_gain > _MIN_HEALTH_GAIN:
        return {**base, "verdict": "hold", "reason": "探索のみ健全度改善。偶然の疑い"}
    return {**base, "verdict": "hold", "reason": "健全度がほぼ動かない"}


def _delta(before: Any, after: Any) -> float | None:
    if isinstance(before, (int, float)) and isinstance(after, (int, float)):
        return float(after) - float(before)
    return None


def _judge_hypothesis(hyp: dict[str, Any], *, label_status: str) -> dict[str, Any]:
    if label_status == "fail":
        return {
            "id": hyp.get("id"),
            "verdict": "reject",
            "reason": "ラベルゲート FAIL のため数値改善を信用しない",
        }
    if str(hyp.get("kind") or "") == "metric":
        return _judge_metric_hypothesis(hyp, label_status=label_status)
    e_rows = list((hyp.get("explore") or {}).get("rows") or [])
    h_rows = list((hyp.get("holdout") or {}).get("rows") or [])
    e_ok, e_gain, e_max = _phase_gain(e_rows)
    h_ok, h_gain, h_max = _phase_gain(h_rows)
    flat = bool(hyp.get("flat_numeric"))
    if flat or (e_rows and h_rows and not e_gain and not h_gain):
        return {
            "id": hyp.get("id"),
            "verdict": "reject",
            "reason": "精度が動かない/改善なし",
            "explore_max_gain": e_max,
            "holdout_max_gain": h_max,
        }
    if e_ok and e_gain and h_ok and h_gain:
        shops_e = {p[0] for p in _precision_pairs(_decision_rows(e_rows))}
        shops_h = {p[0] for p in _precision_pairs(_decision_rows(h_rows))}
        if not shops_e or not shops_h:
            return {
                "id": hyp.get("id"),
                "verdict": "hold",
                "reason": "改善はあるが主店データ不足",
                "explore_max_gain": e_max,
                "holdout_max_gain": h_max,
            }
        if label_status != "pass":
            return {
                "id": hyp.get("id"),
                "verdict": "hold",
                "reason": "探索・ホールドアウト改善だがラベルが暫定",
                "explore_max_gain": e_max,
                "holdout_max_gain": h_max,
            }
        return {
            "id": hyp.get("id"),
            "verdict": "credit",
            "reason": "探索・ホールドアウトとも非悪化かつ改善（監査側再計算）",
            "explore_max_gain": e_max,
            "holdout_max_gain": h_max,
        }
    if e_ok and e_gain and not (h_ok and h_gain):
        return {
            "id": hyp.get("id"),
            "verdict": "hold",
            "reason": "探索のみ改善。偶然の疑い",
            "explore_max_gain": e_max,
            "holdout_max_gain": h_max,
        }
    return {
        "id": hyp.get("id"),
        "verdict": "reject",
        "reason": "監査側再計算で改善条件を満たさない",
        "explore_max_gain": e_max,
        "holdout_max_gain": h_max,
    }


def blind_audit_from_facts(facts: dict[str, Any]) -> dict[str, Any]:
    """事実パケットのみから独立に trust / 仮説判定を書く。"""
    findings: list[dict[str, str]] = []
    trust = "trust"
    label = facts.get("label_gate") or {}
    label_status = str(label.get("status") or ("pass" if label.get("ok") else "fail"))
    premises = facts.get("premises_gate") or {}

    if label_status == "fail" or not label.get("ok"):
        trust = "do_not_trust"
        findings.append(
            {
                "severity": "critical",
                "code": "label_fail",
                "msg": "ラベルゲート FAIL。精度比較を信用しない",
            }
        )
    elif label_status == "provisional" or label.get("metrics_provisional"):
        trust = "provisional"
        findings.append(
            {
                "severity": "high",
                "code": "label_provisional",
                "msg": "ラベル暫定。昇格候補に上げない",
            }
        )

    for shop, info in (label.get("per_shop_days") or {}).items():
        usable = info.get("usable_days")
        if isinstance(usable, int) and usable < _MIN_USABLE_DAYS:
            if trust == "trust":
                trust = "provisional"
            findings.append(
                {
                    "severity": "high",
                    "code": "thin_usable_days",
                    "msg": f"{shop}: 計測に使える日が{usable}日。標本が薄い",
                }
            )

    p_status = str(premises.get("status") or "")
    if p_status == "fail":
        if trust == "trust":
            trust = "provisional"
        findings.append(
            {
                "severity": "high",
                "code": "premise_fail",
                "msg": "前提ゲート FAIL",
            }
        )
    elif p_status == "provisional" or premises.get("provisional_premise_ids"):
        if trust == "trust":
            trust = "provisional"
        findings.append(
            {
                "severity": "medium",
                "code": "premise_provisional",
                "msg": "前提が暫定",
            }
        )

    # うますぎ / 店間差（監査側閾値）
    for hyp in facts.get("hypotheses_tried") or []:
        for phase in ("explore", "holdout"):
            rows = list((hyp.get(phase) or {}).get("rows") or [])
            by_shop: dict[str, list[float]] = {}
            for shop, bp, ap in _precision_pairs(rows):
                for val in (bp, ap):
                    if val >= _AUDITOR_SUSPICIOUS_PRECISION:
                        findings.append(
                            {
                                "severity": "high",
                                "code": "suspicious_precision",
                                "msg": f"{hyp.get('id')}/{phase}/{shop} precision={val:.0%} はうますぎ疑い",
                            }
                        )
                    by_shop.setdefault(shop, []).append(val)
            if len(by_shop) >= 2:
                means = {s: sum(vs) / len(vs) for s, vs in by_shop.items()}
                gap = max(means.values()) - min(means.values())
                if gap >= _AUDITOR_SHOP_GAP:
                    findings.append(
                        {
                            "severity": "low",
                            "code": "shop_gap",
                            "msg": (
                                f"{hyp.get('id')}/{phase} 店間精度差={gap:.0%}"
                                "（店癖の可能性。合否は主店）"
                            ),
                        }
                    )

    hyp_judgments = [
        _judge_hypothesis(h, label_status=label_status)
        for h in (facts.get("hypotheses_tried") or [])
        if h.get("id") and h.get("id") != "null_control_noise"
    ]

    if any(j.get("verdict") == "hold" for j in hyp_judgments):
        findings.append(
            {
                "severity": "medium",
                "code": "hold_hyps",
                "msg": "監査側 hold の仮説あり。偶然/データ不足の疑い",
            }
        )

    if not findings:
        findings.append(
            {
                "severity": "info",
                "code": "clear",
                "msg": "監査側の重大赤旗なし。それでも本番採用はしない",
            }
        )

    seen: set[str] = set()
    uniq: list[dict[str, str]] = []
    for f in findings:
        m = f["msg"]
        if m in seen:
            continue
        seen.add(m)
        uniq.append(f)

    return {
        "at": _now(),
        "role": "blind_auditor",
        "input": "facts_only",
        "trust_level": trust,
        "findings": uniq,
        "hypothesis_verdicts": hyp_judgments,
        "notes": [
            "検証役の trust/adopt は見ていない",
            "credit は昇格候補の材料であり本番採用ではない",
        ],
    }


def _verifier_hyp_verdict(result: dict[str, Any]) -> str:
    """検証パイプライン結果を credit/hold/reject に正規化。"""
    st = str(result.get("status") or "")
    decision = str(result.get("decision") or "")
    if st == "supported" or decision in {"candidate", "adopt"}:
        return "credit"
    if st in {"spurious_suspect", "inconclusive"} or decision == "hold":
        return "hold"
    if st in {"validator_warning"}:
        return "reject"
    return "reject"


def reconcile_dual_audit(
    *,
    verifier: dict[str, Any],
    auditor: dict[str, Any],
    external: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """一致したときだけ昇格候補。本番採用はしない。"""
    v_trust = str(verifier.get("trust_level") or "provisional")
    a_trust = str(auditor.get("trust_level") or "provisional")
    trust_agree = v_trust == a_trust
    # 昇格に必要な全体信用: 両方とも do_not_trust 以外、かつ監査が trust か双方 provisional 以上で一致
    promotion_trust_ok = trust_agree and v_trust in {"trust", "provisional"} and a_trust == "trust"
    # provisional 同士の一致は研究継続可だが昇格は不可
    if trust_agree and v_trust == "provisional":
        promotion_trust_ok = False

    v_map = {
        str(r.get("id")): _verifier_hyp_verdict(r)
        for r in (verifier.get("results") or [])
        if r.get("id") and r.get("id") != "null_control_noise"
    }
    a_map = {
        str(j.get("id")): str(j.get("verdict") or "reject")
        for j in (auditor.get("hypothesis_verdicts") or [])
        if j.get("id")
    }

    ext_map: dict[str, str] = {}
    if external and isinstance(external.get("hypothesis_verdicts"), list):
        for j in external["hypothesis_verdicts"]:
            if isinstance(j, dict) and j.get("id"):
                ext_map[str(j["id"])] = str(j.get("verdict") or "reject")

    promotion: list[dict[str, Any]] = []
    divergences: list[dict[str, Any]] = []
    all_ids = sorted(set(v_map) | set(a_map) | set(ext_map))
    for hid in all_ids:
        vv, av = v_map.get(hid, "reject"), a_map.get(hid, "reject")
        row: dict[str, Any] = {
            "id": hid,
            "verifier": vv,
            "auditor": av,
            "agree": vv == av,
        }
        if ext_map:
            ev = ext_map.get(hid, "reject")
            row["external"] = ev
            row["agree"] = vv == av == ev
        if vv != av or (ext_map and ext_map.get(hid) not in {vv, av}):
            divergences.append(row)
        if (
            promotion_trust_ok
            and vv in _CREDIT_OK
            and av in _CREDIT_OK
            and (not ext_map or ext_map.get(hid) in _CREDIT_OK)
        ):
            promotion.append(
                {
                    "id": hid,
                    "status": "promotion_candidate",
                    "verifier": vv,
                    "auditor": av,
                    **({"external": ext_map[hid]} if hid in ext_map else {}),
                    "note": "両者 credit + 監査 trust。本番 adopt は promote 明示のみ",
                }
            )

    agreement = "agree" if trust_agree and not divergences else (
        "trust_agree_hyp_diverge" if trust_agree else "diverge"
    )
    if promotion:
        agreement = "promotion_ready"

    return {
        "at": _now(),
        "role": "dual_audit_reconcile",
        "verifier_trust": v_trust,
        "auditor_trust": a_trust,
        "external_trust": (external or {}).get("trust_level") if external else None,
        "trust_agree": trust_agree,
        "agreement": agreement,
        "promotion_trust_ok": promotion_trust_ok,
        "promotion_candidates": promotion,
        "divergences": divergences,
        "auto_adopt": False,
        "human_role": "昇格候補がある日だけ promote 可否を見る。無ければ無視してよい",
    }


def format_blind_llm_prompt(facts: dict[str, Any]) -> str:
    """別AI向け。検証役の結論を一切載せない。"""
    body = yaml.safe_dump(facts, allow_unicode=True, sort_keys=False)
    if len(body) > 12000:
        body = body[:12000] + "\n…(truncated)\n"
    return f"""あなたは設置狙い予測の**独立監査役**です。検証役・実装役ではありません。

## 重要
- 下の事実パケット以外を見たと仮定しない
- 検証役の trust / adopt / findings は渡されていない（推測して合わせない）
- 目的は独立に credit / hold / reject と全体の信頼度を書くこと
- 本番の重み採用指示は出さない

## 事実パケット
```yaml
{body}
```

## 必ず YAML だけで答えること
```yaml
trust_level: trust|provisional|do_not_trust
findings:
  - severity: critical|high|medium|low|info
    code: short_code
    msg: 短い日本語
hypothesis_verdicts:
  - id: hypothesis_id
    verdict: credit|hold|reject
    reason: 短い理由
```

## 判定目安
- label_gate fail → do_not_trust、仮説は原則 reject
- 探索のみ改善 → hold
- 探索+ホールドアウトで主店改善、かつ label pass → credit 候補。他店悪化だけでは棄却しない
- credit でも本番採用は書かない
"""


def load_external_audit_response(path: Path | None = None) -> dict[str, Any] | None:
    raw = _load_yaml(path or EXTERNAL_AUDIT_RESPONSE)
    if not isinstance(raw, dict):
        return None
    if "trust_level" not in raw and "hypothesis_verdicts" not in raw:
        return None
    return raw


def write_dual_audit_artifacts(
    *,
    facts: dict[str, Any],
    auditor: dict[str, Any],
    reconcile: dict[str, Any],
) -> dict[str, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    paths = {
        "facts": _save_yaml(AUDIT_FACTS_LATEST, facts),
        "blind_audit": _save_yaml(BLIND_AUDIT_LATEST, auditor),
        "dual_audit": _save_yaml(DUAL_AUDIT_LATEST, reconcile),
        "promotion_candidates": _save_yaml(
            PROMOTION_CANDIDATES,
            {
                "at": reconcile.get("at"),
                "candidates": reconcile.get("promotion_candidates") or [],
                "auto_adopt": False,
            },
        ),
        "blind_prompt": BLIND_LLM_PROMPT,
    }
    BLIND_LLM_PROMPT.write_text(format_blind_llm_prompt(facts), encoding="utf-8")
    return paths


def run_dual_audit_after_research(
    payload: dict[str, Any],
    *,
    verifier_critique: dict[str, Any],
) -> dict[str, Any]:
    """日次: 事実抽出 → 独立監査 → 一致判定。"""
    facts = build_audit_facts_packet(payload)
    auditor = blind_audit_from_facts(facts)
    external = load_external_audit_response()
    if external:
        auditor["external_loaded"] = True
    reconcile = reconcile_dual_audit(
        verifier=verifier_critique,
        auditor=auditor,
        external=external,
    )
    paths = write_dual_audit_artifacts(facts=facts, auditor=auditor, reconcile=reconcile)
    return {
        "facts": facts,
        "auditor": auditor,
        "reconcile": reconcile,
        "external": external,
        "paths": {k: str(v) for k, v in paths.items()},
    }


def promote_allowed_by_dual_audit(
    hypothesis_id: str,
    *,
    dual_path: Path | None = None,
) -> tuple[bool, str]:
    """明示 promote 時の二重監査ゲート。"""
    raw = _load_yaml(dual_path or DUAL_AUDIT_LATEST)
    if not isinstance(raw, dict):
        return False, "dual_audit 結果がありません（先に research/critique を実行）"
    cands = {str(c.get("id")) for c in (raw.get("promotion_candidates") or [])}
    if hypothesis_id not in cands:
        return (
            False,
            f"{hypothesis_id} は昇格候補にない（agreement={raw.get('agreement')}）",
        )
    return True, "dual_audit promotion_candidate"
