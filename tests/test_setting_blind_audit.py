"""二重監査: 事実パケットに結論を混ぜない・一致時のみ昇格候補。"""

from __future__ import annotations

from slot_analyzer.setting_blind_audit import (
    blind_audit_from_facts,
    build_audit_facts_packet,
    promote_allowed_by_dual_audit,
    reconcile_dual_audit,
)


def _sample_payload(*, label_ok: bool = True, improve: bool = True) -> dict:
    delta = 0.05 if improve else 0.0
    rows = [
        {
            "shop_key": "shin",
            "before_precision": 0.40,
            "after_precision": 0.40 + delta,
            "before_lift": 1.0,
            "after_lift": 1.0 + delta,
        },
        {
            "shop_key": "omega",
            "before_precision": 0.42,
            "after_precision": 0.42 + delta,
            "before_lift": 1.1,
            "after_lift": 1.1 + delta,
        },
    ]
    return {
        "phase": "research",
        "shops": ["shin", "omega"],
        "days": 14,
        "label_gate": {
            "ok": label_ok,
            "status": "pass" if label_ok else "fail",
            "score": 70 if label_ok else 20,
        },
        "premises_gate": {"status": "pass"},
        "results": [
            {
                "id": "weaken_island",
                "title": "島を弱める",
                "kind": "weight",
                "status": "supported" if improve else "no_signal",
                "decision": "candidate" if improve else "reject",
                "interpretation": "検証役の結論（監査に渡してはいけない）",
                "flat": not improve,
                "explore_period": ["2026-07-01", "2026-07-10"],
                "holdout_period": ["2026-07-11", "2026-07-20"],
                "explore": {"passed": improve, "rows": rows},
                "holdout": {"passed": improve, "rows": rows},
                "metric_health": {"score": 60},
            }
        ],
        "factor_discovery": {"n_screened": 3, "candidates": []},
    }


def test_facts_packet_hides_verifier_conclusions():
    facts = build_audit_facts_packet(_sample_payload())
    assert "trust_level" not in facts
    assert "findings" not in facts
    hyp = facts["hypotheses_tried"][0]
    assert "status" not in hyp
    assert "decision" not in hyp
    assert "interpretation" not in hyp
    assert hyp["explore"]["rows"][0]["after_precision"] == 0.45
    # passed は研究エンジン結論なので事実から外す
    assert "passed" not in hyp["explore"]
    assert "passed" not in hyp["holdout"]


def test_blind_auditor_rejects_on_label_fail():
    facts = build_audit_facts_packet(_sample_payload(label_ok=False, improve=True))
    audit = blind_audit_from_facts(facts)
    assert audit["trust_level"] == "do_not_trust"
    assert audit["hypothesis_verdicts"][0]["verdict"] == "reject"


def test_blind_auditor_credits_independent_of_engine_status():
    # エンジンが reject と言っても、数値が両期間改善なら監査は credit
    payload = _sample_payload(improve=True)
    payload["results"][0]["status"] = "reject"
    payload["results"][0]["decision"] = "reject"
    facts = build_audit_facts_packet(payload)
    audit = blind_audit_from_facts(facts)
    assert audit["trust_level"] == "trust"
    assert audit["hypothesis_verdicts"][0]["verdict"] == "credit"


def test_reconcile_promotion_only_on_agree_credit_and_auditor_trust():
    payload = _sample_payload(improve=True)
    facts = build_audit_facts_packet(payload)
    auditor = blind_audit_from_facts(facts)
    verifier = {
        "trust_level": "trust",
        "results": payload["results"],
    }
    rec = reconcile_dual_audit(verifier=verifier, auditor=auditor)
    assert rec["agreement"] == "promotion_ready"
    assert rec["promotion_candidates"][0]["id"] == "weaken_island"
    assert rec["auto_adopt"] is False


def test_reconcile_no_promotion_when_trust_diverges():
    payload = _sample_payload(improve=True)
    facts = build_audit_facts_packet(payload)
    auditor = blind_audit_from_facts(facts)
    verifier = {
        "trust_level": "do_not_trust",
        "results": payload["results"],
    }
    rec = reconcile_dual_audit(verifier=verifier, auditor=auditor)
    assert rec["promotion_candidates"] == []
    assert rec["agreement"] == "diverge"


def _metric_payload(*, e_gain: float, h_gain: float) -> dict:
    rows = [{"shop_key": "shin", "before_precision": 0.40, "after_precision": 0.30}]
    return {
        "label_gate": {"ok": True, "status": "pass"},
        "premises_gate": {"status": "pass"},
        "results": [
            {
                "id": "metric_exclude_collapsed",
                "kind": "metric",
                "status": "supported",
                "decision": "candidate",
                "explore": {
                    "rows": rows,
                    "health_before": {"score": 50.0},
                    "health_after": {"score": 50.0 + e_gain},
                },
                "holdout": {
                    "rows": rows,
                    "health_before": {"score": 50.0},
                    "health_after": {"score": 50.0 + h_gain},
                },
            }
        ],
    }


def test_metric_hypothesis_judged_by_health_not_precision():
    # 精度は下がるが指標健全度は改善。指標仮説は健全度で見る
    facts = build_audit_facts_packet(_metric_payload(e_gain=6.0, h_gain=4.0))
    audit = blind_audit_from_facts(facts)
    verdict = audit["hypothesis_verdicts"][0]
    assert verdict["verdict"] == "credit"


def test_metric_hypothesis_rejected_when_health_drops():
    facts = build_audit_facts_packet(_metric_payload(e_gain=6.0, h_gain=-5.0))
    audit = blind_audit_from_facts(facts)
    assert audit["hypothesis_verdicts"][0]["verdict"] == "reject"


def test_metric_hypothesis_hold_when_only_explore_improves():
    facts = build_audit_facts_packet(_metric_payload(e_gain=6.0, h_gain=0.0))
    audit = blind_audit_from_facts(facts)
    assert audit["hypothesis_verdicts"][0]["verdict"] == "hold"


def test_thin_usable_days_downgrades_auditor_trust():
    payload = _sample_payload(improve=True)
    payload["label_gate"]["per_shop"] = {
        "shin": {"checked_days": 7, "usable_days": 2, "skipped_days": 5},
    }
    facts = build_audit_facts_packet(payload)
    assert facts["label_gate"]["per_shop_days"]["shin"]["usable_days"] == 2
    audit = blind_audit_from_facts(facts)
    assert audit["trust_level"] == "provisional"
    assert any(f["code"] == "thin_usable_days" for f in audit["findings"])


def test_promote_gate_reads_candidates(tmp_path, monkeypatch):
    import slot_analyzer.setting_blind_audit as ba

    path = tmp_path / "dual.yaml"
    path.write_text(
        "promotion_candidates:\n  - id: weaken_island\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ba, "DUAL_AUDIT_LATEST", path)
    ok, reason = promote_allowed_by_dual_audit("weaken_island")
    assert ok is True
    ok2, _ = promote_allowed_by_dual_audit("other")
    assert ok2 is False


def test_blind_auditor_credits_primary_when_contrast_worsens():
    from slot_analyzer.setting_improve import PRIMARY_SETTING_SHOP

    rows = [
        {
            "shop_key": PRIMARY_SETTING_SHOP,
            "before_precision": 0.22,
            "after_precision": 0.28,
            "before_lift": 1.1,
            "after_lift": 1.4,
        },
        {
            "shop_key": "entertainment_omega_teramachi",
            "before_precision": 0.55,
            "after_precision": 0.40,
            "before_lift": 1.2,
            "after_lift": 1.0,
        },
    ]
    payload = {
        "phase": "research",
        "shops": [PRIMARY_SETTING_SHOP, "entertainment_omega_teramachi"],
        "days": 14,
        "label_gate": {"ok": True, "status": "pass", "score": 70},
        "premises_gate": {"status": "pass"},
        "results": [
            {
                "id": "weaken_island",
                "kind": "weight",
                "explore": {"rows": rows},
                "holdout": {"rows": rows},
            }
        ],
    }
    facts = build_audit_facts_packet(payload)
    audit = blind_audit_from_facts(facts)
    assert audit["hypothesis_verdicts"][0]["verdict"] == "credit"
    assert audit["trust_level"] == "trust"
