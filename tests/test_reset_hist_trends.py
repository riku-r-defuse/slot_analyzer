from __future__ import annotations

from datetime import date

from slot_analyzer.reset_hist_trends import (
    _band_hits,
    _hit_stats,
    _parse_ceiling_g,
    build_machine_trends,
    build_progress_board,
)


def test_parse_ceiling_g() -> None:
    assert _parse_ceiling_g("495G天井・4周期に短縮") == 495
    assert _parse_ceiling_g("朝一ボーナス") is None


def test_band_hits_respects_floor() -> None:
    vals = [0, 5, 30, 520, 800]
    hits, rate = _band_hits(vals, ceiling=495, floor=10, alpha=50)
    assert hits == 2  # 30G と 520G
    assert rate == 40.0


def test_build_machine_trends_groups_by_machine() -> None:
    rows = [
        {
            "cd_kisyu": "99120279",
            "machine_name": "L東京喰種",
            "first_cz_hit_game_proxy": 230,
            "first_at_hit_game_proxy": None,
            "first_reg_hit_game_proxy": 5,
            "first_hit_game_proxy": 5,
        },
        {
            "cd_kisyu": "99120279",
            "machine_name": "L東京喰種",
            "first_cz_hit_game_proxy": 210,
            "first_at_hit_game_proxy": None,
            "first_reg_hit_game_proxy": None,
            "first_hit_game_proxy": 210,
        },
    ]
    trends = build_machine_trends(rows, benefit_index={}, min_any_samples=1)
    ghoul = next(t for t in trends if t.machine_id == "tokyo_ghoul")
    assert ghoul.cz.n == 2
    assert ghoul.cz.median == 230
    assert ghoul.readiness == "confirmed"


def test_progress_board_includes_no_data_benefit_machines() -> None:
    trends = build_machine_trends(
        [
            {
                "cd_kisyu": "99120279",
                "machine_name": "L東京喰種",
                "first_cz_hit_game_proxy": 230,
                "first_at_hit_game_proxy": None,
                "first_reg_hit_game_proxy": None,
                "first_hit_game_proxy": 230,
            }
        ],
        benefit_index={
            "tokyo_ghoul": {
                "benefit": "CZ天井200G+αに短縮",
                "hist_signature": "confirmed",
            },
            "monkey_turn_v": {
                "benefit": "495G天井・4周期に短縮",
                "hist_signature": "pending",
            },
        },
        min_any_samples=1,
    )
    board = build_progress_board(
        trends,
        benefit_index={
            "tokyo_ghoul": {
                "benefit": "CZ天井200G+αに短縮",
                "hist_signature": "confirmed",
            },
            "monkey_turn_v": {
                "benefit": "495G天井・4周期に短縮",
                "hist_signature": "pending",
            },
        },
    )
    assert any(t.machine_id == "tokyo_ghoul" for t in board["confirmed"])
    assert any(t.machine_id == "monkey_turn_v" for t in board["no_data"])
