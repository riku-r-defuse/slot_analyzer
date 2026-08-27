from __future__ import annotations

from slot_analyzer.setting_dai_pred import DaiPick
from slot_analyzer.setting_sit import apply_sit_rules, derive_sit_rules, pick_patterns


def test_island_only_pattern() -> None:
    assert pick_patterns(["島厚(20%)"]) == {"island_only"}
    assert pick_patterns(["島厚(20%)", "台歴厚(10%)"]) == {"island_and_history"}
    assert pick_patterns(["島厚(20%)", "来店"]) == {"island_only", "visit_pick"}
    assert "calendar_event" in pick_patterns(["島厚(20%)", "イベント"])
    assert "event_day" not in pick_patterns(["島厚(20%)", "来店"])
    assert "visit_pick" not in pick_patterns(["島厚(20%)", "取材"])
    assert "syuzai_pick" in pick_patterns(["島厚(20%)", "取材"])


def test_collapsed_pattern_from_note() -> None:
    assert "collapsed_pick" in pick_patterns(["島厚"], note="潰れ機種のため採点対象外")


def test_derive_drops_island_only_when_worse() -> None:
    shop = "super_dome_shinhorikawa"
    marks_miss = [
        {
            "hit": False,
            "reasons": ["島厚(20%)"],
            "reason_tags": ["島厚"],
        }
        for _ in range(8)
    ]
    marks_hit = [
        {
            "hit": True,
            "reasons": ["島厚(20%)", "台歴厚(10%)"],
            "reason_tags": ["島厚", "台歴厚"],
        }
        for _ in range(4)
    ]
    board = {
        "shops": [shop],
        "per_shop": {
            shop: {
                "short_name": "新堀川",
                "window": {"hits": 4, "judged": 17},
                "days": [{"marks": marks_miss + marks_hit}],
            }
        },
    }
    rules = derive_sit_rules(board)
    drops = {d["id"] for d in rules["shops"][shop]["drop"]}
    assert "island_only" in drops
    assert "visit_pick" in drops
    assert "collapsed_pick" in drops
    assert "event_day" not in drops
    assert "島厚だけでは座らない" in rules["shops"][shop]["plain"]
    assert "来店本命は座らない" in rules["shops"][shop]["plain"]
    assert rules["shops"][shop]["max_picks"] == 1


def test_apply_thin_shop_keeps_one() -> None:
    shop = "s"
    rules = {
        "shops": {
            shop: {
                "plain": ["当たりが薄いので1台だけ座る（4/17）"],
                "drop": [],
                "prefer": [],
                "max_picks": 1,
            }
        }
    }
    picks = [
        DaiPick(shop, "0001", "A", 1, 80, ("島厚", "台歴厚"), {"confidence": "high"}),
        DaiPick(shop, "0002", "B", 2, 79, ("島厚", "台歴厚"), {"confidence": "high"}),
        DaiPick(shop, "0003", "C", 3, 78, ("島厚", "台歴厚"), {"confidence": "high"}),
    ]
    kept, dropped, plains = apply_sit_rules(picks, shop, rules)
    assert [p.dai for p in kept] == ["0001"]
    assert len(dropped) == 2
    assert any("1台だけ" in p for p in plains)


def test_apply_drops_island_only() -> None:
    shop = "s"
    rules = {
        "shops": {
            shop: {
                "plain": ["島厚だけでは座らない"],
                "drop": [
                    {
                        "id": "island_only",
                        "plain": "島厚だけでは座らない",
                    }
                ],
                "prefer": [],
            }
        }
    }
    picks = [
        DaiPick(shop, "0001", "A", 1, 80, ("島厚",), {"confidence": "high"}),
        DaiPick(shop, "0002", "B", 2, 79, ("島厚", "台歴厚"), {"confidence": "high"}),
    ]
    kept, dropped, plains = apply_sit_rules(picks, shop, rules)
    assert [p.dai for p in kept] == ["0002"]
    assert dropped[0][0].dai == "0001"
    assert "島厚だけでは座らない" in plains


def test_apply_hard_drops_visit_even_without_yaml() -> None:
    shop = "s"
    picks = [
        DaiPick(shop, "0001", "A", 1, 80, ("島厚", "来店"), {"confidence": "high"}),
        DaiPick(shop, "0002", "B", 2, 79, ("島厚", "台歴厚"), {"confidence": "high"}),
        DaiPick(
            shop,
            "0003",
            "C",
            3,
            78,
            ("島厚", "台歴厚"),
            {"confidence": "high", "collapsed": True},
        ),
    ]
    kept, dropped, plains = apply_sit_rules(picks, shop, {})
    assert [p.dai for p in kept] == ["0002"]
    drop_dais = {p.dai for p, _ in dropped}
    assert drop_dais == {"0001", "0003"}
    assert "来店本命は座らない" in plains
    assert "潰れ本命は座らない" in plains


def test_retired_event_day_yaml_is_ignored() -> None:
    shop = "s"
    rules = {
        "shops": {
            shop: {
                "plain": ["告知日の本命は座らない"],
                "drop": [{"id": "event_day", "plain": "告知日の本命は座らない"}],
                "prefer": [],
            }
        }
    }
    picks = [
        DaiPick(shop, "0001", "A", 1, 80, ("島厚", "イベント"), {"confidence": "high"}),
        DaiPick(shop, "0002", "B", 2, 79, ("島厚", "来店"), {"confidence": "high"}),
    ]
    kept, dropped, _plains = apply_sit_rules(picks, shop, rules)
    assert [p.dai for p in kept] == ["0001"]
    assert dropped[0][0].dai == "0002"
