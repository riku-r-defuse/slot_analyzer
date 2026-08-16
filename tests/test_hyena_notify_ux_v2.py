from __future__ import annotations

from slot_analyzer.hyena_eval import HyenaHit, MachineContext, evaluate_machine, format_hyena_message
from slot_analyzer.hyena_payout_display import format_auto_hit_line, format_hit_stats, format_machine_block


def test_god_stats_hide_kabaneri_fields() -> None:
    hit = HyenaHit(
        machine_key="million_god_kiseki",
        rule_id="god_final_g_conservative",
        label="ゴッド 最終G>=560（104%下限寄り）",
        priority="high",
        cd_dai="0271",
        machine_name="Lﾐﾘｵﾝｺﾞｯﾄﾞ神々の軌跡",
        final_game=1108,
        diff_coins=-4285,
        status="ready",
        prev_at_payout_proxy=703,
        prev_at_zone_g_proxy=871,
        prev_at_ren_proxy=2,
        kokuen_absorb_count=2,
        cycle_1_reached_proxy=True,
        cycle_2_reached_proxy=True,
        last_nmk_status="AT/ART",
        payout_hint="104%ライン",
    )
    stats = format_hit_stats(hit)
    assert "現在G 1108" in stats
    assert "差枚-4285" in stats
    assert "連荘2" in stats
    assert "黒煙" not in stats
    assert "周期" not in stats
    assert "直近" not in stats
    block = "\n".join(format_machine_block([hit]))
    assert "▼ 台0271 ゴッド · **現在G 1108**" in block
    assert block.splitlines()[1].strip().startswith("差枚") or "差枚-4285" in block
    assert "現在G 1108" not in block.splitlines()[1]  # 見出し側のみ


def test_message_groups_same_dai() -> None:
    ctx = MachineContext(
        cd_dai="0271",
        machine_name="ミリオンゴッド 神々の軌跡",
        final_game=1108,
        diff_coins=-4285,
        prev_at_payout_proxy=703,
        prev_at_zone_g_proxy=871,
        prev_at_ren_proxy=2,
    )
    hits = evaluate_machine(ctx, machine_key="million_god_kiseki")
    assert hits
    assert all(h.rule_id != "example_ready" for h in hits)
    msg = format_hyena_message("キング", hits, business_date="2026-07-21")
    assert "▼ 台0271 ゴッド" in msg
    assert "1台" in msg
    assert "example_ready" not in msg
    assert msg.count("▼ 台0271") == 1


def test_sao2_hikikaeshi_deduped_and_clean() -> None:
    low = HyenaHit(
        machine_key="sao2_online2",
        rule_id="sao2_hikikaeshi_low_g",
        label="SAO2 引き戻し狙い 50G以内〜(120%+/135%+)",
        priority="high",
        cd_dai="0536",
        machine_name="スロット ソードアート・オンラインⅡ",
        final_game=43,
        diff_coins=None,
        status="partial",
        prev_at_payout_proxy=4,
        prev_at_zone_g_proxy=281,
        prev_at_ren_proxy=61,
        reg_through_count=0,
        last_nmk_status="BIG",
        manual_check=("前回AT終了直後か液晶確認", "上位後かどうか"),
        payout_hint="120%+",
    )
    hist = HyenaHit(
        machine_key="sao2_online2",
        rule_id="sao2_hikikaeshi_hist_proxy",
        label="SAO2 引き戻し(Hist) 50G以内〜",
        priority="high",
        cd_dai="0536",
        machine_name="スロット ソードアート・オンラインⅡ",
        final_game=43,
        diff_coins=None,
        status="partial",
        prev_at_payout_proxy=4,
        manual_check=("上位後判定",),
        payout_hint="120%+",
    )
    block = "\n".join(format_machine_block([low, hist]))
    assert "▼ 台0536 SAO2" in block
    assert "連荘" not in block
    assert "黒煙" not in block
    assert block.count("•") == 1
    assert "引き戻し狙い" in block
    assert "Hist" not in block
    assert "早見" not in block
    assert "上位後" in block


def test_auto_hit_line_uses_short_name() -> None:
    hit = HyenaHit(
        machine_key="koukaku_shell",
        rule_id="koukaku_cz_through_4",
        label="【S】攻殻 CZスルー4 1G〜",
        priority="high",
        cd_dai="528",
        machine_name="攻殻機動隊",
        final_game=10,
        diff_coins=None,
        status="ready",
        reg_through_count=4,
        payout_pct=110,
    )
    line = format_auto_hit_line(hit)
    assert "台528 攻殻" in line
    assert "[S]" in line
