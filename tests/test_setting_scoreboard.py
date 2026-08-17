from __future__ import annotations

from datetime import date, timedelta

import yaml

from slot_analyzer.setting_dai_pred import DaiPick


def _picks(shop_key: str, dais: list[str], *, conf: str = "high") -> list[DaiPick]:
    out: list[DaiPick] = []
    for i, dai in enumerate(dais, start=1):
        out.append(
            DaiPick(
                shop_key=shop_key,
                dai=dai,
                machine=f"機{dai}",
                rank=i,
                pred_score=80.0 - i,
                reasons=("島厚",),
                features={"confidence": conf},
            )
        )
    return out


def test_save_preserves_published_and_discord_uses_it(tmp_path, monkeypatch) -> None:
    from slot_analyzer import setting_dai_pred as dp

    monkeypatch.setattr(dp, "PRED_DIR", tmp_path)
    shop = "super_dome_shinhorikawa"
    d = date(2026, 8, 16)

    monkeypatch.setattr(
        dp,
        "predict_shop_dais",
        lambda *a, **k: _picks(shop, ["1012", "1013", "1014"]),
    )
    monkeypatch.setattr(dp, "load_ptown_visit_events", lambda *_a, **_k: [])
    monkeypatch.setattr(
        dp, "summarize_ptown_events", lambda *_a, **_k: {"active": False, "summary": ""}
    )
    monkeypatch.setattr(dp, "_is_event_day", lambda *_a, **_k: False)
    monkeypatch.setattr(
        "slot_analyzer.setting_sit.load_sit_rules",
        lambda path=None: {},
    )

    dp.save_day_prediction(d, shops=(shop,), top_n=10)
    msg = dp.format_discord_picks(d, shop_key=shop, max_morning_picks=3)
    payload = yaml.safe_load(dp.pred_path(d).read_text(encoding="utf-8"))
    pub = payload["shops"][shop]["published"]
    assert pub["dais"] == ["1012", "1013", "1014"]
    assert "#1012" in msg

    monkeypatch.setattr(
        dp,
        "predict_shop_dais",
        lambda *a, **k: _picks(shop, ["2000", "2001"]),
    )
    dp.save_day_prediction(d, shops=(shop,), top_n=10)
    payload2 = yaml.safe_load(dp.pred_path(d).read_text(encoding="utf-8"))
    assert payload2["shops"][shop]["published"]["dais"] == ["1012", "1013", "1014"]
    assert payload2["shops"][shop]["picks"][0]["dai"] == "2000"
    msg2 = dp.format_discord_picks(d, shop_key=shop, max_morning_picks=3)
    assert "#1012" in msg2
    assert "機1012" in msg2
    assert "#2000" not in msg2


def test_verify_day_grades_published_only(tmp_path, monkeypatch) -> None:
    from slot_analyzer import setting_dai_pred as dp

    monkeypatch.setattr(dp, "PRED_DIR", tmp_path)
    shop = "super_dome_shinhorikawa"
    d = date(2026, 8, 16)
    payload = {
        "date": d.isoformat(),
        "shops": {
            shop: {
                "picks": [
                    {
                        "rank": 1,
                        "dai": "1012",
                        "machine": "A",
                        "pred_score": 70,
                        "reasons": [],
                        "features": {"confidence": "high"},
                    },
                    {
                        "rank": 2,
                        "dai": "1099",
                        "machine": "B",
                        "pred_score": 60,
                        "reasons": [],
                        "features": {"confidence": "high"},
                    },
                ],
                "published": {
                    "dais": ["1012"],
                    "skipped": False,
                    "source": "discord_morning",
                },
            }
        },
    }
    dp.pred_path(d).write_text(yaml.safe_dump(payload), encoding="utf-8")

    def fake_verify(_shop, _day, picks):
        return [
            {
                "dai": p.dai,
                "hit": p.dai == "1012",
                "note": None,
                "setting_score": 90,
            }
            for p in picks
        ]

    monkeypatch.setattr(dp, "verify_picks", fake_verify)
    dp.verify_day(d, force=True, shop_keys=(shop,))
    graded = yaml.safe_load(dp.pred_path(d).read_text(encoding="utf-8"))
    pub_v = graded["shops"][shop]["published_verification"]
    assert pub_v["hits"] == 1
    assert pub_v["judged"] == 1
    assert [r["dai"] for r in pub_v["results"]] == ["1012"]
    replay = graded["shops"][shop]["verification"]
    assert replay["judged"] == 2


def test_scoreboard_counts_published_not_replay(tmp_path, monkeypatch) -> None:
    from slot_analyzer import setting_dai_pred as dp
    from slot_analyzer import setting_scoreboard as sb

    monkeypatch.setattr(dp, "PRED_DIR", tmp_path)
    shop = "super_dome_shinhorikawa"
    yday = date(2026, 8, 16)
    payload = {
        "date": yday.isoformat(),
        "shops": {
            shop: {
                "picks": [
                    {
                        "rank": 1,
                        "dai": "1012",
                        "machine": "A",
                        "pred_score": 70,
                        "reasons": ["島厚(20%)", "台歴厚(30%)"],
                        "features": {"confidence": "high"},
                    },
                    {
                        "rank": 2,
                        "dai": "1099",
                        "machine": "B",
                        "pred_score": 60,
                        "reasons": [],
                        "features": {"confidence": "high"},
                    },
                ],
                "published": {
                    "dais": ["1012"],
                    "skipped": False,
                    "source": "discord_morning",
                },
                "verification": {
                    "hits": 2,
                    "judged": 2,
                    "results": [
                        {"dai": "1012", "hit": True},
                        {"dai": "1099", "hit": True},
                    ],
                },
                "published_verification": {
                    "kind": "published",
                    "hits": 1,
                    "judged": 1,
                    "results": [
                        {
                            "dai": "1012",
                            "hit": True,
                            "setting_score": 88.0,
                        }
                    ],
                },
            }
        },
    }
    dp.pred_path(yday).write_text(yaml.safe_dump(payload), encoding="utf-8")
    board = sb.build_scoreboard(
        as_of=yday + timedelta(days=1), shops=(shop,), lookback_days=1
    )
    yest = board["per_shop"][shop]["yesterday"]
    assert yest["hits"] == 1
    assert yest["judged"] == 1
    assert "島と台歴" in str(yest["marks"][0].get("why"))
    text = sb.format_scoreboard_discord(board)
    assert "【台出し成績】" in text
    assert "1/1" in text
    assert "なぜ" in text or "島" in text
    assert "やり直し精度ではない" in text


def test_research_report_leads_with_scoreboard() -> None:
    from slot_analyzer.setting_research import format_research_report

    text = format_research_report(
        {
            "phase": "research_provisional",
            "scoreboard_md": "# 台出し成績（目標）\n新堀川 1/1\n",
            "label_gate": {"claim": "x", "ok": True, "status": "pass", "next": ""},
            "hypothesis_queue": [],
            "results": [],
            "next_actions": [],
        }
    )
    assert text.index("台出し成績") < text.index("自律研究レポート")
    assert "補助" in text
