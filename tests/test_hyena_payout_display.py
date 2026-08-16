from __future__ import annotations

from slot_analyzer.hyena_payout_display import (
    format_auto_hit_line,
    format_precision_hit_line,
    is_actionable_hyena_hit,
    payout_fields_from_rule,
)
from slot_analyzer.hyena_eval import HyenaHit, format_hyena_message, MachineContext, evaluate_machine


def test_actionable_mode_b_108_and_s_floor() -> None:
    """既定108%。【S】104%は通す。【A】104%とD/Eの104は切る。"""
    thin_a = HyenaHit(
        machine_key="sengoku_otome5",
        rule_id="otome5_at_hamari_650",
        label="【A】着いたらAT間天井か（650G〜）",
        priority="high",
        cd_dai="201",
        machine_name="乙女5",
        final_game=700,
        diff_coins=None,
        status="ready",
        payout_pct=104,
    )
    thin_s = HyenaHit(
        machine_key="sengoku_otome5",
        rule_id="otome5_cycle1_upper_20",
        label="【S】着いたら上位後1周期か（20G〜）",
        priority="high",
        cd_dai="202",
        machine_name="乙女5",
        final_game=40,
        diff_coins=None,
        status="ready",
        payout_pct=104,
    )
    thin_d = HyenaHit(
        machine_key="monkey_turn_v",
        rule_id="monkey_legacy_thin",
        label="【D】薄い帯サンプル",
        priority="medium",
        cd_dai="301",
        machine_name="モンキー",
        final_game=400,
        diff_coins=None,
        status="ready",
        payout_pct=104,
    )
    mid = HyenaHit(
        machine_key="enen_fireforce2",
        rule_id="enen2_rb4",
        label="【S】着いたら罠スルー4か",
        priority="high",
        cd_dai="401",
        machine_name="炎炎",
        final_game=10,
        diff_coins=None,
        status="partial",
        payout_pct=108,
    )
    thick = HyenaHit(
        machine_key="hokuto_tenseisyo2",
        rule_id="hokuto_final_g_yugu",
        label="【A】北斗ゆぐ",
        priority="high",
        cd_dai="89",
        machine_name="北斗",
        final_game=500,
        diff_coins=None,
        status="ready",
        payout_pct=110,
    )
    assert not is_actionable_hyena_hit(thin_a)
    assert is_actionable_hyena_hit(thin_s)
    assert not is_actionable_hyena_hit(thin_d)
    assert is_actionable_hyena_hit(mid)
    assert is_actionable_hyena_hit(thick)


def test_thick_approach_requires_108() -> None:
    from slot_analyzer.hyena_payout_display import is_thick_approach_hit

    s104 = HyenaHit(
        machine_key="sengoku_otome5",
        rule_id="otome5_cycle1_upper_20",
        label="【S】上位後",
        priority="high",
        cd_dai="202",
        machine_name="乙女5",
        final_game=40,
        diff_coins=None,
        status="ready",
        payout_pct=104,
    )
    a110 = HyenaHit(
        machine_key="hokuto_tenseisyo2",
        rule_id="hokuto_final_g_yugu",
        label="【A】北斗",
        priority="high",
        cd_dai="89",
        machine_name="北斗",
        final_game=420,
        diff_coins=None,
        status="ready",
        payout_pct=110,
    )
    assert not is_thick_approach_hit(s104)
    assert is_thick_approach_hit(a110)


def test_payout_fields_numeric() -> None:
    pct, hint = payout_fields_from_rule({"id": "x", "payout_pct": 106})
    assert pct == 106.0
    assert hint is None


def test_payout_fields_v_unverified_hint() -> None:
    pct, hint = payout_fields_from_rule(
        {
            "id": "zeus_payout_1101_hist_proxy",
            "assume": "prev_menu_symbol_v_unverified",
            "discord_label": "V確認",
        }
    )
    assert pct is None
    assert hint == "104%・V要確認"


def test_auto_hit_line_shows_hint_not_confirmed_pct() -> None:
    hit = HyenaHit(
        machine_key="million_god_kiseki",
        rule_id="god_final_g_standard",
        label="ゴッド 最終G 500-559",
        priority="medium",
        cd_dai="102",
        machine_name="ミリオンゴッド",
        final_game=520,
        diff_coins=None,
        status="ready",
        payout_hint="104%ライン",
    )
    line = format_auto_hit_line(hit)
    assert "機械割104%ライン" in line
    assert "優先【" not in line


def test_auto_hit_line_shows_numeric_pct() -> None:
    hit = HyenaHit(
        machine_key="tokyo_revengers",
        rule_id="revengers_at_4through",
        label="【S】東リベ RB4スルー〜",
        priority="high",
        cd_dai="353",
        machine_name="東リベ",
        final_game=10,
        diff_coins=None,
        status="ready",
        payout_pct=110,
    )
    line = format_auto_hit_line(hit)
    assert "機械割110%" in line


def test_precision_hit_line_puts_pct_first() -> None:
    hit = HyenaHit(
        machine_key="million_god_kiseki",
        rule_id="zeus_v_1101_no_1g_announce",
        label="ゴッド V後×1101枚+ → AT打切",
        priority="high",
        cd_dai="685",
        machine_name="ミリオンゴッド",
        final_game=68,
        diff_coins=None,
        status="manual",
        prev_at_payout_proxy=1143,
        payout_pct=119.7,
    )
    line = format_precision_hit_line(hit)
    assert "機械割119.7%" in line


def test_format_hyena_message_includes_auto_tag() -> None:
    ctx = MachineContext(
        cd_dai="685",
        machine_name="ミリオンゴッド 神々の軌跡",
        final_game=600,
        diff_coins=-1000,
        prev_at_payout_proxy=1200,
    )
    hits = evaluate_machine(ctx, machine_key="million_god_kiseki")
    msg = format_hyena_message("新堀川", hits, business_date="2026-07-18")
    assert "機械割" in msg or "104%" in msg
    assert "119.7%" in msg or "機械割" in msg or "台685" in msg
