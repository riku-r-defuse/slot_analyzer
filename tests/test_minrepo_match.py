from __future__ import annotations

from slot_analyzer.minrepo_match import (
    find_minrepo_rating,
    machine_names_match,
    normalize_machine_name_for_match,
)


def test_normalize_machine_name_strips_prefix() -> None:
    assert normalize_machine_name_for_match("L戦国ｺﾚｸｼｮﾝ6") == "戦国コレクション6"


def test_machine_names_match_sengoku_collection() -> None:
    assert machine_names_match("L戦国ｺﾚｸｼｮﾝ6", "戦国コレクション6") is True


def test_machine_names_match_bancho() -> None:
    assert machine_names_match("Lいざ!番長", "いざ！番長") is True


def test_machine_names_match_god_eater() -> None:
    assert machine_names_match(
        "Lｺﾞｯﾄﾞｲｰﾀｰ ﾘｻﾞﾚｸｼｮﾝ",
        "スマスロ ゴッドイーター リザレクション",
    ) is True


def test_find_minrepo_rating_prefers_stronger_symbol() -> None:
    rating = find_minrepo_rating(
        "L戦国乙女5",
        [
            ("▲", "戦国乙女5"),
            ("◎", "L戦国乙女5 業火を穿つ宿焔の双刃"),
        ],
    )
    assert rating == "◎"
