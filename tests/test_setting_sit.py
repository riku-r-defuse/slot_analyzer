from __future__ import annotations

from slot_analyzer.setting_dai_pred import DaiPick
from slot_analyzer.setting_sit import apply_sit_rules, derive_sit_rules, pick_patterns


def test_island_only_pattern() -> None:
    assert pick_patterns(["島厚(20%)"]) == {"island_only"}
    assert pick_patterns(["島厚(20%)", "台歴厚(10%)"]) == {"island_and_history"}
    assert "event_day" in pick_patterns(["島厚(20%)", "来店"])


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
    assert "島厚だけでは座らない" in rules["shops"][shop]["plain"]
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
    assert "1台だけ" in plains[0]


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
    assert plains == ["島厚だけでは座らない"]
