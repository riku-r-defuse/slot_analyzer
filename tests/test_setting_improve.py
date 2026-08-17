from __future__ import annotations

from slot_analyzer.setting_dai_pred import ScoreWeights, score_dai_contributions
from slot_analyzer.setting_improve import (
    ReasonStat,
    resolve_improve_shops,
    _reason_tags,
    _why_missed,
)
from slot_analyzer.setting_rca import (
    HYPOTHESIS_BANK,
    _contrib_delta,
    choose_hypothesis,
)


def test_reason_tags_extract_known_markers() -> None:
    tags = _reason_tags(["島厚(62%)", "前日補助100", "火末尾6厚(20%)"])
    assert "島厚" in tags
    assert "前日補助" in tags
    assert "末尾" in tags


def test_why_missed_mentions_carryover() -> None:
    why = _why_missed(
        {
            "reasons": ["島厚(50%)", "前日補助100"],
            "features": {"prev_high": 1, "prev_diff": 100},
        },
        {"setting_score": 40.0},
    )
    assert "据え置き" in why
    assert "40" in why


def test_why_hit_mentions_island_and_history() -> None:
    from slot_analyzer.setting_improve import pick_outcome_why

    why = pick_outcome_why(
        {"reasons": ["島厚(50%)", "台歴厚(20%)"], "features": {}},
        {"hit": True, "setting_score": 91.0},
    )
    assert "91" in why
    assert "島" in why and "台歴" in why


def test_reason_stat_precision() -> None:
    st = ReasonStat(tag="島厚", hits=2, misses=2)
    assert st.n == 4
    assert st.precision == 0.5


def test_resolve_improve_shops_default_includes_omega() -> None:
    shops = resolve_improve_shops(None)
    assert "super_dome_shinhorikawa" in shops
    assert "entertainment_omega_teramachi" in shops


def test_resolve_improve_shops_alias() -> None:
    shops = resolve_improve_shops(["オメガ"])
    assert shops == ("entertainment_omega_teramachi",)


def test_score_dai_contributions_sums() -> None:
    score, contrib, reasons = score_dai_contributions(
        dai="0001",
        kisyu="A",
        island="1",
        tail="1",
        prev_score=100.0,
        prev_high=1,
        prev_diff=500.0,
        weekday="月",
        base_rate=0.12,
        tail_rate={"1": 0.25},
        island_rate={"1": 0.30},
        machine_rate={"A": 0.28},
        dai_rate={"0001": 0.40},
        calendar_event=False,
        ptown_info={"active": False, "boost": 0, "reason": None},
        weights=ScoreWeights(),
    )
    assert abs(score - sum(contrib.values())) < 1e-6
    assert contrib["前日補助"] == 10.0
    assert contrib["前日高設定ボーナス"] == 3.0
    assert any("島厚" in r for r in reasons)


def test_contrib_delta_identifies_overdrive() -> None:
    deltas = _contrib_delta(
        {"前日補助": 10.0, "島厚": 5.0},
        {"前日補助": 2.0, "島厚": 8.0},
    )
    assert deltas[0][0] == "前日補助"
    assert deltas[0][1] == 8.0


def test_choose_hypothesis_from_overdriven() -> None:
    hyp = choose_hypothesis(
        {
            "label_issue_days": 0,
            "days_analyzed": 10,
            "overdriven_features": [("前日補助", 5)],
            "underdriven_features": [],
        }
    )
    assert hyp == "weaken_prev_assist"
    assert "weaken_prev_assist" in HYPOTHESIS_BANK
    w0 = ScoreWeights()
    w1 = HYPOTHESIS_BANK["weaken_prev_assist"]["apply"](w0)
    assert w1.prev_score_mult < w0.prev_score_mult


def test_weight_adopt_gate_and_flat_rows() -> None:
    from slot_analyzer.setting_research import _rows_flat, weight_auto_adopt_allowed
    from slot_analyzer.setting_rca import HYPOTHESIS_BANK

    assert "web_island_rotation_myth" in HYPOTHESIS_BANK
    assert "weaken_event" in HYPOTHESIS_BANK
    assert "weaken_machine" in HYPOTHESIS_BANK

    flat_rows = [
        {
            "before_precision": 0.3,
            "after_precision": 0.3,
            "before_lift": 1.5,
            "after_lift": 1.5,
            "ok": True,
        }
    ]
    assert _rows_flat(flat_rows) is True
    moved = [
        {
            "before_precision": 0.3,
            "after_precision": 0.4,
            "before_lift": 1.5,
            "after_lift": 1.8,
            "ok": True,
        }
    ]
    assert _rows_flat(moved) is False

    ok, reason = weight_auto_adopt_allowed(
        status="supported",
        passed_holdout=True,
        flat=False,
        rows_e=moved,
        rows_h=moved,
        label_status="provisional",
        metric_health=70.0,
    )
    assert ok is True
    assert reason == "gate_pass"

    bad, why = weight_auto_adopt_allowed(
        status="supported",
        passed_holdout=True,
        flat=True,
        rows_e=flat_rows,
        rows_h=flat_rows,
        label_status="pass",
        metric_health=80.0,
    )
    assert bad is False
    assert "無信号" in why


def test_daily_research_never_mutates_weight_or_metric_configs(monkeypatch) -> None:
    """adopt=False は全ゲート通過でも本番設定を書き換えない。"""
    from datetime import date

    import slot_analyzer.setting_research as research
    from slot_analyzer.setting_dai_pred import EvalMetricConfig, ScoreWeights

    moved = [
        {
            "before_precision": 0.3,
            "after_precision": 0.4,
            "before_lift": 1.5,
            "after_lift": 1.8,
            "ok": True,
        }
    ]
    saved_weights: list[ScoreWeights] = []
    saved_metrics: list[EvalMetricConfig] = []

    monkeypatch.setattr(research, "load_score_weights", lambda *a, **k: ScoreWeights())
    monkeypatch.setattr(research, "load_eval_metrics", lambda: EvalMetricConfig())
    monkeypatch.setattr(research, "_metrics_block", lambda **kwargs: {"shop": {}})
    monkeypatch.setattr(research, "_improved", lambda *args, **kwargs: (True, True, moved))
    monkeypatch.setattr(research, "_rows_flat", lambda rows: False)
    monkeypatch.setattr(
        research,
        "metric_health_score",
        lambda *args, **kwargs: {"score": 80.0},
    )
    monkeypatch.setattr(research, "metric_improved", lambda *args, **kwargs: (True, True))
    monkeypatch.setattr(research, "_load_yaml_list", lambda path: [])
    monkeypatch.setattr(research, "_save_yaml_list", lambda path, rows: None)
    monkeypatch.setattr(
        research, "save_score_weights", lambda w, *a, **k: saved_weights.append(w)
    )
    monkeypatch.setattr(research, "save_eval_metrics", saved_metrics.append)

    common = {
        "start": date(2026, 7, 1),
        "end": date(2026, 7, 14),
        "shops": ("shop",),
        "adopt": False,
    }
    weight = research.verify_hypothesis(
        hypothesis={
            "id": "weaken_island",
            "title": "島を弱める",
            "label_status": "pass",
            "premises_status": "pass",
        },
        **common,
    )
    metric = research.verify_hypothesis(
        hypothesis={
            "id": "metric_exclude_collapsed",
            "title": "潰れ除外",
            "kind": "metric",
            "label_status": "pass",
            "premises_status": "pass",
        },
        **common,
    )

    assert weight["status"] == "supported"
    assert metric["status"] == "supported"
    assert weight["decision"] == "candidate"
    assert metric["decision"] == "candidate"
    assert weight["promotion_requested"] is False
    assert metric["promotion_requested"] is False
    assert saved_weights == []
    assert saved_metrics == []

    promoted_weight = research.verify_hypothesis(
        hypothesis={
            "id": "weaken_island",
            "title": "島を弱める",
            "label_status": "pass",
            "premises_status": "pass",
        },
        **{**common, "adopt": True},
    )
    promoted_metric = research.verify_hypothesis(
        hypothesis={
            "id": "metric_exclude_collapsed",
            "title": "潰れ除外",
            "kind": "metric",
            "label_status": "pass",
            "premises_status": "pass",
        },
        **{**common, "adopt": True},
    )
    assert promoted_weight["decision"] == "adopt"
    assert promoted_metric["decision"] == "adopt"
    assert len(saved_weights) == 1
    assert len(saved_metrics) == 1


def test_metric_health_and_exclude_hypothesis_registered() -> None:
    from slot_analyzer.setting_dai_pred import EvalMetricConfig, default_eval_metrics
    from slot_analyzer.setting_metric_hypotheses import (
        METRIC_HYPOTHESIS_BANK,
        apply_metric_hypothesis,
        metric_health_score,
        metric_improved,
    )

    assert "metric_exclude_collapsed" in METRIC_HYPOTHESIS_BANK
    base = default_eval_metrics()
    trial = apply_metric_hypothesis("metric_exclude_collapsed", base)
    assert trial is not None and trial.exclude_collapsed_machines is True

    unhealthy = {
        "a": {"precision": 0.3, "base_high_rate": 0.15, "lift": 1.5},
        "b": {"precision": 0.9, "base_high_rate": 0.5, "lift": 1.2},
    }
    healthier = {
        "a": {"precision": 0.28, "base_high_rate": 0.14, "lift": 1.6},
        "b": {"precision": 0.35, "base_high_rate": 0.2, "lift": 1.4},
    }
    cfg = EvalMetricConfig()
    h0 = metric_health_score(unhealthy, eval_cfg=cfg)
    h1 = metric_health_score(healthier, eval_cfg=cfg)
    assert h1["score"] > h0["score"]
    ok, gain = metric_improved(h0, h1)
    assert ok and gain

    from slot_analyzer.setting_critique import (
        critique_research_payload,
        format_discord_plain,
        format_llm_critique_prompt,
        propose_auto_actions,
    )

    payload = {
        "phase": "research_provisional",
        "label_gate": {
            "ok": False,
            "status": "provisional",
            "metrics_provisional": True,
        },
        "next_actions": [
            "精度数字は暫定。潰れ残り機種の個別ラベル対応を並行",
            "潰れ候補: 真打 吉宗 (出現5)",
            "未検証仮説が4件残。次周で継続",
        ],
        "results": [
            {
                "id": "weaken_island",
                "title": "島厚の寄与を弱める",
                "status": "rejected",
                "explore": {
                    "rows": [
                        {
                            "shop_key": "super_dome_shinhorikawa",
                            "before_precision": 0.29,
                            "after_precision": 0.29,
                        },
                        {
                            "shop_key": "entertainment_omega_teramachi",
                            "before_precision": 0.95,
                            "after_precision": 0.95,
                        },
                    ]
                },
                "holdout": {"rows": []},
            }
        ],
    }
    c = critique_research_payload(payload)
    assert c["trust_level"] in {"provisional", "do_not_trust"}
    codes = {f["code"] for f in c["findings"]}
    assert "label_provisional" in codes
    assert "suspicious_precision" in codes or "shop_gap" in codes
    prompt = format_llm_critique_prompt(c, research_text="dummy")
    assert "批判者" in prompt
    assert "yes / provisional / no" in prompt
    plain = format_discord_plain(c)
    assert "検証側:" in plain
    assert "昇格候補:" in plain
    assert "信用しすぎない" in plain or "信用しない" in plain
    assert "PROVISIONAL" not in plain
    assert "trust" not in plain.lower()
    assert "今日ためしたこと:" in plain
    assert "島" in plain
    actions = propose_auto_actions(c)
    assert any(a.get("kind") == "try_hypothesis" for a in actions)
    c2 = {**c, "auto_actions": actions}
    plain2 = format_discord_plain(c2)
    assert "自動で進める" in plain2
    assert "選ぶ必要" in plain2 or "決めなくて" in plain2


def test_shop_gap_alone_does_not_queue_stricter_quantile() -> None:
    from slot_analyzer.setting_critique import propose_auto_actions

    critique = {
        "trust_level": "trust",
        "findings": [
            {
                "code": "shop_gap",
                "msg": "店間精度差",
                "severity": "low",
            }
        ],
        "results": [],
        "label_gate_status": "pass",
    }
    actions = propose_auto_actions(critique)
    assert "metric_stricter_quantile" not in {
        a.get("hypothesis_id")
        for a in actions
        if a.get("reason") == "suspicious_metrics"
    }
    assert any(a.get("reason") == "shop_habit_observe" for a in actions)


def test_split_period_and_research_report() -> None:
    from datetime import date

    from slot_analyzer.setting_research import (
        _classify_label_issues,
        _split_period,
        format_research_report,
    )

    (a, b), (c, d) = _split_period(
        date(2026, 7, 1), date(2026, 7, 14), rotate=False
    )
    assert a <= b <= c <= d
    (a2, b2), (c2, d2) = _split_period(
        date(2026, 7, 1), date(2026, 7, 14), rotate=True
    )
    assert a2 <= b2 <= c2 <= d2
    assert _classify_label_issues(["ラベル信号でも潰れ機種2: foo"]) == "soft"
    assert _classify_label_issues(["高設定ラベル率が高すぎ(52%)→相対定義崩れ疑い"]) == "hard"
    # 取得品質は別軸（該当日を計測から外す）。ラベル定義の欠陥に数えない
    assert _classify_label_issues(["取得品質degraded: 詳細の取りこぼし(18/280)"]) == "none"
    text = format_research_report(
        {
            "phase": "research_provisional",
            "label_gate": {
                "claim": "x",
                "ok": False,
                "status": "provisional",
                "metrics_provisional": True,
                "issues": ["soft"],
                "next": "fix",
            },
            "hypothesis_queue": [],
            "results": [],
            "next_actions": ["do"],
        }
    )
    assert "ラベル健全ゲート" in text
    assert "PROVISIONAL" in text
    assert "暫定" in text
    assert "台出し成績" in text
    assert "補助" in text

def test_metric_use_identifiability_registered() -> None:
    from slot_analyzer.setting_metric_hypotheses import (
        METRIC_HYPOTHESIS_BANK,
        apply_metric_hypothesis,
    )
    from slot_analyzer.setting_dai_pred import default_eval_metrics
    from slot_analyzer.setting_rca import HYPOTHESIS_BANK

    assert 'metric_use_identifiability' in METRIC_HYPOTHESIS_BANK
    assert 'enable_identifiability_machine_trust' in HYPOTHESIS_BANK
    trial = apply_metric_hypothesis('metric_use_identifiability', default_eval_metrics())
    assert trial is not None and trial.use_identifiability is True
    w = HYPOTHESIS_BANK['enable_identifiability_machine_trust']['apply'](
        __import__('slot_analyzer.setting_dai_pred', fromlist=['ScoreWeights']).ScoreWeights()
    )
    assert w.identifiability_machine_trust == 1.0


def test_each_shop_body_is_independent() -> None:
    """実験に渡した店だけが本体。他店の悪化は別実験。"""
    from slot_analyzer.setting_dai_pred import EvalMetricConfig
    from slot_analyzer.setting_improve import PRIMARY_SETTING_SHOP
    from slot_analyzer.setting_research import _improved, weight_auto_adopt_allowed

    shin = PRIMARY_SETTING_SHOP
    omega = "entertainment_omega_teramachi"
    before = {
        shin: {"precision": 0.22, "lift": 1.10},
        omega: {"precision": 0.70, "lift": 1.20},
    }
    after = {
        shin: {"precision": 0.26, "lift": 1.40},
        omega: {"precision": 0.62, "lift": 1.00},
    }
    cfg = EvalMetricConfig(primary_objective="lift")
    ok_o, gain_o, rows_o = _improved(before, after, (omega,), eval_cfg=cfg)
    assert ok_o is False
    assert gain_o is False
    ok_s, gain_s, rows_s = _improved(before, after, (shin,), eval_cfg=cfg)
    assert ok_s is True and gain_s is True

    allowed, reason = weight_auto_adopt_allowed(
        status="supported",
        passed_holdout=True,
        flat=False,
        rows_e=rows_s,
        rows_h=rows_s,
        label_status="pass",
        metric_health=50.0,
        premises_status="pass",
    )
    assert allowed is True, reason


def test_metric_health_scores_passed_shops_only() -> None:
    from slot_analyzer.setting_dai_pred import EvalMetricConfig
    from slot_analyzer.setting_improve import PRIMARY_SETTING_SHOP
    from slot_analyzer.setting_metric_hypotheses import metric_health_score

    cfg = EvalMetricConfig()
    shin = {
        PRIMARY_SETTING_SHOP: {
            "precision": 0.22,
            "base_high_rate": 0.14,
            "lift": 1.5,
        }
    }
    omega = {
        "entertainment_omega_teramachi": {
            "precision": 0.82,
            "base_high_rate": 0.45,
            "lift": 1.1,
        }
    }
    h_s = metric_health_score(shin, eval_cfg=cfg)
    h_o = metric_health_score(omega, eval_cfg=cfg)
    mixed = metric_health_score({**shin, **omega}, eval_cfg=cfg)
    assert h_s.get("scored_shop") == PRIMARY_SETTING_SHOP
    assert h_o.get("scored_shop") == "entertainment_omega_teramachi"
    assert mixed["shop_gap"] is not None and mixed["shop_gap"] > 0.5
    assert h_s["score"] != h_o["score"]


def test_shop_weights_are_separate(tmp_path, monkeypatch) -> None:
    from slot_analyzer.setting_dai_pred import (
        ScoreWeights,
        load_score_weights,
        save_score_weights,
        shop_weights_path,
    )
    import slot_analyzer.setting_dai_pred as pred

    monkeypatch.setattr(pred, "SHOP_WEIGHTS_DIR", tmp_path)
    monkeypatch.setattr(pred, "WEIGHTS_PATH", tmp_path / "shared.yaml")
    save_score_weights(ScoreWeights(island_mult=9.0), shop_key="shop_a")
    save_score_weights(ScoreWeights(island_mult=0.5), shop_key="shop_b")
    a = load_score_weights(shop_key="shop_a")
    b = load_score_weights(shop_key="shop_b")
    assert a.island_mult == 9.0
    assert b.island_mult == 0.5
    assert shop_weights_path("shop_a").name == "shop_a.yaml"


def test_research_loop_calls_each_shop_separately(monkeypatch) -> None:
    from datetime import date

    import slot_analyzer.setting_research as research

    seen: list[tuple[str, ...]] = []

    monkeypatch.setattr(
        research,
        "assert_label_health",
        lambda **k: {"ok": True, "status": "pass", "allow_research": True},
    )
    monkeypatch.setattr(research, "assert_premises", lambda **k: {"status": "pass"})
    monkeypatch.setattr(
        research,
        "discover_setting_factors",
        lambda **k: {"summary": {"screened": 0, "interesting": 0}},
    )
    monkeypatch.setattr(research, "factor_queue_candidates", lambda *a, **k: [])
    monkeypatch.setattr(
        research,
        "collect_hypotheses",
        lambda **k: [
            {
                "id": "weaken_island",
                "title": "島",
                "runnable": True,
                "priority": 1,
            }
        ],
    )
    monkeypatch.setattr(research, "invent_premise_test_candidates", lambda g: [])
    monkeypatch.setattr(research, "_save_yaml_list", lambda *a, **k: None)
    monkeypatch.setattr(research, "_next_actions", lambda *a, **k: [])
    monkeypatch.setattr(research, "_recently_tried", lambda *a, **k: False)
    monkeypatch.setattr(research, "premise_blocks_hypothesis", lambda *a, **k: None)
    monkeypatch.setattr(research, "mark_auto_actions_tried", lambda *a, **k: None)

    def fake_verify(**kwargs):
        seen.append(kwargs["shops"])
        return {
            "id": "weaken_island",
            "shop_key": kwargs["shops"][0],
            "status": "rejected",
            "decision": "reject",
        }

    monkeypatch.setattr(research, "verify_hypothesis", fake_verify)
    payload = research.run_research_loop(
        start=date(2026, 7, 1),
        end=date(2026, 7, 14),
        shops=("shop_a", "shop_b"),
        max_hypotheses=2,
        adopt=False,
        skip_label_gate=True,
    )
    assert payload.get("per_shop_body") is True
    assert seen.count(("shop_a",)) >= 1
    assert seen.count(("shop_b",)) >= 1
    assert ("shop_a", "shop_b") not in seen
