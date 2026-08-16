from __future__ import annotations

import json
from pathlib import Path

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine
from slot_analyzer.parsers.ptown_detail_parser import parse_m06_detail
from slot_analyzer.parsers.ptown_hist import (
    extract_earliest_at_hit_game,
    extract_earliest_cz_hit_game,
    extract_earliest_hit_game,
    extract_earliest_reg_hit_game,
    extract_last_completed_at,
    extract_reg_through,
)


PROBE = Path(__file__).resolve().parents[1] / "data" / "probes" / "m06_god_shinhorikawa_0685.json"


def test_extract_last_completed_at_from_god_probe() -> None:
    payload = json.loads(PROBE.read_text(encoding="utf-8"))
    proxy = extract_last_completed_at(payload["Hist"])
    assert proxy is not None
    assert proxy.payout >= 700
    assert proxy.zone_g >= 1000


def test_extract_prev_prev_completed_at_from_god_probe() -> None:
    from slot_analyzer.parsers.ptown_hist import extract_prev_prev_completed_at

    payload = json.loads(PROBE.read_text(encoding="utf-8"))
    prev = extract_last_completed_at(payload["Hist"])
    prev_prev = extract_prev_prev_completed_at(payload["Hist"])
    assert prev is not None
    assert prev_prev is not None
    assert prev_prev.payout == 461
    assert prev_prev.zone_g == 167
    assert prev.payout != prev_prev.payout


def test_extract_prev3_completed_at_from_god_probe() -> None:
    from slot_analyzer.parsers.ptown_hist import extract_prev3_completed_at

    payload = json.loads(PROBE.read_text(encoding="utf-8"))
    prev3 = extract_prev3_completed_at(payload["Hist"])
    assert prev3 is not None
    assert prev3.zone_g > 0
    assert prev3.payout != 461


def test_extract_earliest_hit_game_min() -> None:
    hist = [
        {"bonusId": 3, "nmk_status": "AT", "ren": 1, "game": 880, "sum_dedama": 100},
        {"bonusId": 2, "nmk_status": "REG", "ren": 1, "game": 150, "sum_dedama": 0},
        {"bonusId": 1, "nmk_status": "AT", "ren": 1, "game": 40, "sum_dedama": 200},
    ]
    assert extract_earliest_hit_game(hist) == 40
    assert extract_earliest_reg_hit_game(hist) == 150
    assert extract_earliest_at_hit_game(hist) == 40
    assert extract_earliest_cz_hit_game(hist) is None


def test_extract_earliest_hit_game_split_cz_at_reg() -> None:
    hist = [
        {"bonusId": 4, "nmk_status": "REG", "ren": 1, "game": 5, "sum_dedama": 0},
        {"bonusId": 3, "nmk_status": "CZ", "ren": 1, "game": 230, "sum_dedama": 0},
        {"bonusId": 2, "nmk_status": "AT", "ren": 1, "game": 500, "sum_dedama": 100},
        {"bonusId": 1, "nmk_status": "REG", "ren": 1, "game": 0, "sum_dedama": 0},
    ]
    assert extract_earliest_hit_game(hist) == 0
    assert extract_earliest_reg_hit_game(hist) == 0
    assert extract_earliest_cz_hit_game(hist) == 230
    assert extract_earliest_at_hit_game(hist) == 500


def test_parse_m06_attaches_hist_proxy_today() -> None:
    payload = json.loads(PROBE.read_text(encoding="utf-8"))
    records = parse_m06_detail(payload, shop_key="super_dome_shinhorikawa")
    today = next(r for r in records if r.business_date.isoformat() == "2026-07-17")
    assert today.prev_at_payout_proxy is not None
    assert today.prev_at_zone_g_proxy is not None
    assert today.prev_prev_at_payout_proxy == 461
    assert today.prev_prev_at_zone_g_proxy == 167


def test_history_combo_auto_uses_prev_prev_proxy() -> None:
    from slot_analyzer.hyena_payout_display import is_actionable_hyena_hit
    from slot_analyzer.hyena_rules import load_hyena_rules

    cfg = load_hyena_rules()
    # 優遇B(非天井1400-1699) × 冷遇A(非天井200-1099) → 50G
    ctx = MachineContext(
        cd_dai="685",
        cd_kisyu="99120358",
        machine_name="Lミリオンゴッド神々の軌跡",
        final_game=50,
        prev_at_payout_proxy=1500,
        prev_at_zone_g_proxy=800,
        prev_prev_at_payout_proxy=500,
        prev_prev_at_zone_g_proxy=400,
    )
    hits = evaluate_machine(ctx, rules=cfg, machine_key="million_god_kiseki")
    auto = [h for h in hits if h.rule_id.startswith("hist_auto_")]
    assert auto
    assert "優遇B" in auto[0].label and "冷遇A" in auto[0].label
    assert is_actionable_hyena_hit(auto[0])
    # 前々回があるので冷遇A想定フォールバックは出ない
    assume = [h for h in hits if h.rule_id.endswith("_proxy") and "想定" in h.label]
    assert not assume


def test_zeus_payout_1101_hist_proxy_hit() -> None:
    ctx = MachineContext(
        cd_dai="685",
        machine_name="Lミリオンゴッド神々の軌跡",
        final_game=68,
        prev_at_payout_proxy=1143,
        prev_at_zone_g_proxy=1403,
    )
    hits = evaluate_machine(ctx)
    ids = {h.rule_id for h in hits}
    assert "zeus_payout_1101_hist_proxy" in ids


def test_zeus_payout_1101_hist_proxy_miss_when_low_payout() -> None:
    ctx = MachineContext(
        cd_dai="685",
        machine_name="ミリオンゴッド",
        final_game=600,
        prev_at_payout_proxy=400,
    )
    hits = evaluate_machine(ctx)
    assert "zeus_payout_1101_hist_proxy" not in {h.rule_id for h in hits}


def test_extract_reg_through_from_big_reg_probe() -> None:
    payload = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "_probe_detail"
            / "persistent_m06.json"
        ).read_text(encoding="utf-8")
    )
    body = payload[0]["body"] if isinstance(payload, list) else payload
    proxy = extract_reg_through(body["Hist"])
    assert proxy.applicable is True
    assert proxy.through_count == 2  # newest REG, REG, then BIG
    assert proxy.last_nmk_status == "REG"


def test_extract_reg_through_god_not_applicable() -> None:
    payload = json.loads(PROBE.read_text(encoding="utf-8"))
    proxy = extract_reg_through(payload["Hist"])
    assert proxy.applicable is False
    assert proxy.through_count is None


def test_sao2_bb_counts_as_cz_through() -> None:
    """SAO2: BB=CZ。汎用だと BB でスルーが切れるが、専用では数える。"""
    from slot_analyzer.parsers.ptown_hist import extract_last_completed_at, extract_reg_through

    hist = [
        {"bonusId": 3, "nmk_status": "BB", "ren": 1, "game": 200, "sum_dedama": 0, "fg_end": 1},
        {"bonusId": 2, "nmk_status": "BB", "ren": 1, "game": 180, "sum_dedama": 0, "fg_end": 1},
        {"bonusId": 1, "nmk_status": "AT", "ren": 1, "game": 100, "sum_dedama": 800, "fg_end": 1},
    ]
    generic = extract_reg_through(hist)
    # 汎用は BB を AT系に寄せる／スルー非適用になりうる
    assert generic.through_count in {0, None} or generic.applicable is False

    sao2 = extract_reg_through(
        hist, machine_name="スマスロ ソードアート・オンラインⅡ", cd_kisyu="226050001"
    )
    assert sao2.applicable is True
    assert sao2.through_count == 2

    at = extract_last_completed_at(
        hist, machine_name="ソードアート", cd_kisyu="226050001"
    )
    assert at is not None
    assert at.payout == 800


def test_parse_m06_attaches_reg_through_today() -> None:
    payload = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "_probe_detail"
            / "persistent_m06.json"
        ).read_text(encoding="utf-8")
    )
    body = payload[0]["body"] if isinstance(payload, list) else payload
    records = parse_m06_detail(body, shop_key="test_shop")
    today = records[0]
    assert today.reg_through_count == 2
    assert today.last_nmk_status == "REG"
