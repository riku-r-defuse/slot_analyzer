# -*- coding: utf-8 -*-
from __future__ import annotations

from slot_analyzer.setting_dai_pred import ScoreWeights
from slot_analyzer.setting_hypothesis_invent import (
    apply_weight_deltas,
    invent_weight_hypotheses,
    invention_id_from_deltas,
    is_invention_id,
)


def test_invent_combines_over_and_under() -> None:
    rows = invent_weight_hypotheses(
        overdriven=[("島厚", 5), ("前日補助", 3)],
        underdriven=[("台歴厚", 4), ("末尾", 2)],
        max_inventions=4,
    )
    assert rows
    assert all(is_invention_id(r["id"]) for r in rows)
    assert all(r["kind"] == "weight_invention" for r in rows)
    # 組み合わせなので deltas は2キー以上
    assert all(len(r["deltas"]) >= 2 for r in rows)
    # 島↓＋台歴↑ 系が含まれる
    titles = " ".join(r["title"] for r in rows)
    assert "島" in titles or "据置" in titles
    assert "台歴" in titles or "末尾" in titles


def test_invention_id_stable() -> None:
    d = {"island_mult": 0.72, "dai_mult": 1.25}
    assert invention_id_from_deltas(d) == invention_id_from_deltas(d)
    assert invention_id_from_deltas(d).startswith("invent_")


def test_apply_weight_deltas_changes_multiple() -> None:
    base = ScoreWeights()
    trial = apply_weight_deltas(
        base,
        {"island_mult": 0.72, "dai_mult": 1.25},
    )
    assert trial.island_mult < base.island_mult
    assert trial.dai_mult > base.dai_mult


def test_apply_event_zero() -> None:
    base = ScoreWeights(calendar_event_boost=3.0)
    trial = apply_weight_deltas(base, {"calendar_event_boost": 0.0})
    assert trial.calendar_event_boost == 0.0

def test_invent_candidates_include_non_weight_kinds() -> None:
    from slot_analyzer.setting_hypothesis_invent import invent_candidates_from_rca

    rows = invent_candidates_from_rca(
        overdriven=[('島厚', 5), ('機種厚', 3)],
        underdriven=[('台歴厚', 4)],
        max_inventions=3,
    )
    kinds = {r['kind'] for r in rows}
    assert 'weight_invention' in kinds
    assert 'premise_test' in kinds or 'feature_spec' in kinds
    manuals = [r for r in rows if r.get('kind') in {'premise_test', 'feature_spec'}]
    assert manuals
    assert all(r.get('runnable') is False for r in manuals)


def test_assert_premises_and_feature_gap() -> None:
    from slot_analyzer.setting_premises import (
        assert_premises,
        audit_feature_coverage,
        invent_gap_candidates,
        premise_blocks_hypothesis,
    )

    gate = assert_premises(shops=('super_dome_shinhorikawa',))
    assert gate['status'] in {'pass', 'provisional', 'fail'}
    assert any(p['id'] == 'theory_identifiable' for p in gate['premises'])
    gap = audit_feature_coverage(write=False)
    assert gap['summary']['gap_count'] >= 1
    cands = invent_gap_candidates(gap)
    assert any(c['id'] == 'metric_use_identifiability' for c in cands)
    blocked = premise_blocks_hypothesis(
        {'id': 'enable_identifiability_machine_trust', 'depends_premises': ['theory_identifiable']},
        {'failed_premise_ids': ['theory_identifiable']},
    )
    assert blocked is not None


def test_weight_adopt_blocks_on_premise_fail() -> None:
    from slot_analyzer.setting_research import weight_auto_adopt_allowed

    moved = [
        {
            'before_precision': 0.3,
            'after_precision': 0.4,
            'before_lift': 1.5,
            'after_lift': 1.8,
            'ok': True,
        }
    ]
    bad, why = weight_auto_adopt_allowed(
        status='supported',
        passed_holdout=True,
        flat=False,
        rows_e=moved,
        rows_h=moved,
        label_status='pass',
        metric_health=80.0,
        premises_status='fail',
    )
    assert bad is False
    assert '前提' in why
