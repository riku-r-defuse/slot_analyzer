from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from slot_analyzer.setting_dai_pred import (
    DaiPick,
    apply_machine_is_high,
    day_data_quality,
    machine_high_thresholds,
    verify_picks,
)


def _quality_frame(day: date, *, n: int, no_detail: int) -> pd.DataFrame:
    rows = []
    for i in range(n):
        nd = i < no_detail
        rows.append(
            {
                "date": day,
                "cd_dai": f"{i:04d}",
                "setting_score_reason": "no_detail" if nd else "ok",
                "confidence": "none" if nd else "high",
            }
        )
    return pd.DataFrame(rows)


def test_day_quality_small_detail_gap_is_still_good() -> None:
    d = date(2026, 8, 4)
    q = day_data_quality(_quality_frame(d, n=280, no_detail=14), business_date=d)
    assert q["quality"] == "good"


def test_day_quality_marks_fetch_failure_unusable() -> None:
    d = date(2026, 8, 5)
    q = day_data_quality(_quality_frame(d, n=278, no_detail=278), business_date=d)
    assert q["quality"] == "unusable"


def test_day_quality_marks_partial_gap_degraded() -> None:
    d = date(2026, 7, 5)
    q = day_data_quality(_quality_frame(d, n=278, no_detail=40), business_date=d)
    assert q["quality"] == "degraded"


def test_day_quality_missing_day_is_unusable() -> None:
    d = date(2026, 8, 4)
    q = day_data_quality(_quality_frame(d, n=10, no_detail=0), business_date=date(2026, 8, 6))
    assert q["quality"] == "unusable"
    assert q["reason"] == "当日データなし"


def test_verify_picks_ignores_low_games(monkeypatch) -> None:
    day = pd.DataFrame(
        [
            {
                "date": date(2026, 8, 1),
                "cd_dai": "0001",
                "cd_kisyu": "A",
                "setting_score": float("nan"),
                "diff_coins": -100,
                "confidence": "low",
                "setting_score_reason": "low_games",
                "is_high": False,
                "high_threshold": 70.0,
            },
            {
                "date": date(2026, 8, 1),
                "cd_dai": "0002",
                "cd_kisyu": "A",
                "setting_score": 90.0,
                "diff_coins": 200,
                "confidence": "high",
                "setting_score_reason": None,
                "is_high": True,
                "high_threshold": 70.0,
            },
        ]
    )
    hist = day.copy()

    def fake_load(_shop: str) -> pd.DataFrame:
        return pd.concat([hist.assign(date=date(2026, 7, 31)), day], ignore_index=True)

    monkeypatch.setattr(
        "slot_analyzer.setting_dai_pred.load_enriched",
        fake_load,
    )
    monkeypatch.setattr(
        "slot_analyzer.setting_dai_pred.machine_high_thresholds",
        lambda _hist: {"A": 70.0, "_fallback": 70.0},
    )
    monkeypatch.setattr(
        "slot_analyzer.setting_dai_pred.apply_machine_is_high",
        lambda df, _thr: df,
    )

    picks = [
        DaiPick("s", "0001", "X", 1, 60.0, ("島厚",), {}),
        DaiPick("s", "0002", "Y", 2, 55.0, ("島厚",), {}),
    ]
    results = verify_picks("s", date(2026, 8, 1), picks)
    by_dai = {r["dai"]: r for r in results}
    assert by_dai["0001"]["hit"] is None
    assert "低回転" in by_dai["0001"]["note"]
    assert by_dai["0002"]["hit"] is True


def test_resolve_label_signal_falls_back_to_rank_pct() -> None:
    from slot_analyzer.setting_dai_pred import resolve_label_signal

    g = pd.DataFrame(
        {
            "setting_score": [41.7] * 12,
            "setting_rank_pct": [10, 20, 30, 40, 50, 60, 70, 80, 15, 25, 35, 90],
            "estimated_setting": [3.08] * 12,
        }
    )
    name, series = resolve_label_signal(g)
    assert name == "setting_rank_pct"
    assert series.nunique() >= 8


def test_machine_high_label_config_uses_rank_when_score_collapsed() -> None:
    from slot_analyzer.setting_dai_pred import (
        apply_machine_is_high,
        machine_high_label_config,
    )

    rows = []
    base = date(2026, 7, 1)
    for i in range(40):
        rows.append(
            {
                "date": base + timedelta(days=i % 20),
                "cd_kisyu": "KOSAKU",
                "setting_score": 41.7,
                "setting_rank_pct": float((i % 10) * 10 + 5),
                "estimated_setting": 3.08,
                "cd_dai": f"{i:04d}",
            }
        )
    hist = pd.DataFrame(rows)
    cfg = machine_high_label_config(hist, min_samples=20)
    assert "KOSAKU" in cfg.thresholds
    assert cfg.signals.get("KOSAKU") == "setting_rank_pct"
    day = hist[hist["date"] == base].copy()
    out = apply_machine_is_high(day, cfg)
    assert out["label_signal"].iloc[0] == "setting_rank_pct"
    assert bool(out["is_high"].any()) or float(out["high_threshold"].iloc[0]) >= 0
    rows = []
    base = date(2026, 7, 1)
    # machine A: scores spread 40-100 → thr around high quantile
    for i, sc in enumerate([40, 50, 60, 70, 80, 90, 100] * 5):
        rows.append(
            {
                "date": base + timedelta(days=i % 20),
                "cd_kisyu": "A",
                "setting_score": sc,
                "cd_dai": f"{i:04d}",
            }
        )
    # machine B: almost all tied at 41.7 → should be skipped (no thr)
    for i in range(40):
        rows.append(
            {
                "date": base + timedelta(days=i % 10),
                "cd_kisyu": "B",
                "setting_score": 41.7,
                "cd_dai": f"{i:04d}",
            }
        )
    hist = pd.DataFrame(rows)
    thr = machine_high_thresholds(hist, min_samples=20)
    assert "A" in thr
    assert thr["A"] >= 80
    assert "B" not in thr


def test_apply_machine_is_high_uses_threshold() -> None:
    df = pd.DataFrame(
        [
            {"cd_kisyu": "A", "setting_score": 100.0, "cd_dai": "0001"},
            {"cd_kisyu": "A", "setting_score": 70.0, "cd_dai": "0002"},
            {"cd_kisyu": "Z", "setting_score": 70.0, "cd_dai": "0003"},
        ]
    )
    thr = {"A": 90.0, "_fallback": 70.0}
    out = apply_machine_is_high(df, thr)
    assert bool(out.loc[0, "is_high"]) is True
    assert bool(out.loc[1, "is_high"]) is False
    assert bool(out.loc[2, "is_high"]) is True


def test_filter_picks_by_confidence_high_only() -> None:
    from slot_analyzer.setting_dai_pred import DaiPick, filter_picks_by_confidence

    picks = [
        DaiPick("s", "0001", "A", 1, 60.0, ("島厚", "台歴厚"), {"confidence": "high"}),
        DaiPick("s", "0002", "B", 2, 50.0, ("島厚",), {"confidence": "medium"}),
        DaiPick("s", "0003", "C", 3, 45.0, ("総合点",), {"confidence": "low"}),
    ]
    high = filter_picks_by_confidence(picks, min_confidence="high")
    assert [p.dai for p in high] == ["0001"]
    assert high[0].rank == 1


def test_summarize_ptown_events_visitor_boost() -> None:
    from slot_analyzer.setting_dai_pred import summarize_ptown_events

    info = summarize_ptown_events(
        [
            {
                "event_type": "visitor",
                "event_title": "エアリアル来店",
                "visitor_name": "エアリアル",
            }
        ]
    )
    assert info["active"] is True
    assert info["boost"] == 8.0
    assert info["reason"] == "来店"
    assert "エアリアル" in str(info["summary"])


def test_summarize_ptown_events_empty() -> None:
    from slot_analyzer.setting_dai_pred import summarize_ptown_events

    info = summarize_ptown_events([])
    assert info["active"] is False
    assert info["boost"] == 0.0

def test_identifiability_scales_machine_contrib() -> None:
    from slot_analyzer.setting_dai_pred import ScoreWeights, score_dai_contributions

    base = ScoreWeights(identifiability_machine_trust=0.0)
    trusted = ScoreWeights(
        identifiability_machine_trust=1.0,
        identifiability_scale_floor=0.25,
    )
    kwargs = dict(
        dai='1001',
        kisyu='A',
        island='i1',
        tail='1',
        prev_score=None,
        prev_high=0,
        prev_diff=None,
        weekday='月',
        base_rate=0.1,
        tail_rate={},
        island_rate={},
        machine_rate={'A': 0.4},
        dai_rate={},
        calendar_event=False,
        ptown_info={'active': False},
    )
    s0, c0, _ = score_dai_contributions(**kwargs, weights=base, identifiability=0.1)
    s1, c1, _ = score_dai_contributions(**kwargs, weights=trusted, identifiability=0.1)
    assert c0['機種厚'] > 0
    assert c1['機種厚'] < c0['機種厚']
    assert s1 < s0


def test_use_identifiability_excludes_low_spec_machine(monkeypatch) -> None:
    import slot_analyzer.machine_master as mm
    from slot_analyzer.machine_master import MachineSpec
    from slot_analyzer.setting_dai_pred import EvalMetricConfig, machine_high_label_config

    weak = MachineSpec(
        cd_kisyu='WEAK1',
        name='弱',
        machine_type='at',
        indicators=('toku_ratio',),
        min_games=2000,
        theoretical={1: {'toku_max': 70.0}, 6: {'toku_max': 69.0}},
    )
    strong = MachineSpec(
        cd_kisyu='STRONG1',
        name='強',
        machine_type='bb_rb',
        indicators=('combined_prob', 'bb_prob', 'reg_prob'),
        min_games=2000,
        theoretical={
            1: {'bb': 364.0, 'reg': 455.0, 'combined': 202.0},
            6: {'bb': 229.0, 'reg': 268.0, 'combined': 127.0},
        },
    )
    monkeypatch.setattr(
        mm,
        'load_machine_specs',
        lambda config_dir=None: {'WEAK1': weak, 'STRONG1': strong},
    )

    rows = []
    base = date(2026, 7, 1)
    for kisyu in ('WEAK1', 'STRONG1'):
        for i in range(40):
            rows.append(
                {
                    'date': base + timedelta(days=i % 20),
                    'cd_kisyu': kisyu,
                    'setting_score': 40 + (i % 10) * 6,
                    'cd_dai': f'{i:04d}',
                }
            )
    hist = pd.DataFrame(rows)
    cfg_off = machine_high_label_config(
        hist, min_samples=20, eval_cfg=EvalMetricConfig(use_identifiability=False)
    )
    cfg_on = machine_high_label_config(
        hist,
        min_samples=20,
        eval_cfg=EvalMetricConfig(use_identifiability=True, identifiability_min=0.22),
    )
    assert 'WEAK1' in cfg_off.thresholds
    assert 'STRONG1' in cfg_off.thresholds
    assert 'WEAK1' not in cfg_on.thresholds
    assert 'STRONG1' in cfg_on.thresholds
