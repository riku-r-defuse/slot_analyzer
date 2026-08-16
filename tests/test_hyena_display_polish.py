from __future__ import annotations

from slot_analyzer.hyena_eval import HyenaHit, MachineContext, evaluate_machine, format_hyena_message
from slot_analyzer.hyena_payout_display import format_machine_block, humanize_rule_label


def test_yoshimune_partial_label_not_duplicated() -> None:
    ctx = MachineContext(
        cd_dai="300",
        machine_name="真打吉宗",
        final_game=75,
        reg_through_count=6,
        diff_coins=-5200,
        cd_kisyu="226040000",
    )
    hits = evaluate_machine(ctx, machine_key="shinuchi_yoshimune")
    at_hit = next(h for h in hits if h.rule_id == "yoshi_at_diff_s_5001")
    assert "差枚-5200" not in at_hit.label
    assert "【S】" in at_hit.label


def test_kabaneri_auto_and_visual_merged() -> None:
    ctx = MachineContext(
        cd_dai="400",
        machine_name="甲鉄城",
        final_game=20,
        kokuen_absorb_count=14,
        is_shortened_proxy=False,
        final_upper_payout_proxy=1700,
        cd_kisyu="99120354",
    )
    hits = evaluate_machine(ctx, machine_key="kabaneri_kaimon")
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert msg.count("▼ 台400") == 1
    assert "【1】着いたら液晶" not in msg
    assert "①液晶" in msg
    assert "早見" not in msg


def test_rules_sorted_by_payout_pct() -> None:
    high = HyenaHit(
        machine_key="tokyo_revengers",
        rule_id="revengers_at_4through",
        label="【S】東リベ RB4スルー〜",
        priority="high",
        cd_dai="353",
        machine_name="東リベ",
        final_game=10,
        reg_through_count=4,
        diff_coins=None,
        status="ready",
        payout_pct=110,
    )
    low = HyenaHit(
        machine_key="tokyo_revengers",
        rule_id="revengers_at_01through_510",
        label="東リベ RB0-1スルー AT間 510G〜",
        priority="high",
        cd_dai="353",
        machine_name="東リベ",
        final_game=520,
        reg_through_count=0,
        diff_coins=None,
        status="ready",
        payout_pct=104,
    )
    block = "\n".join(format_machine_block([low, high]))
    assert block.index("110") < block.index("510G")


def test_visual_label_strips_double_prefix() -> None:
    hit = HyenaHit(
        machine_key="koukaku_shell",
        rule_id="koukaku_mode_d_t1_any",
        label="【要目視/S】攻殻 CZ1スルー・モードD 差枚不問 1G〜（かなり甘い）",
        priority="high",
        cd_dai="100",
        machine_name="攻殻",
        final_game=15,
        diff_coins=600,
        status="visual",
        payout_pct=110,
    )
    label = humanize_rule_label(hit)
    assert "要目視" not in label
    assert "攻殻" not in label
    block = "\n".join(format_machine_block([hit]))
    assert "見てS" in block
    assert "優先【" not in block


def test_revengers_visual_numbered_manual_check() -> None:
    from slot_analyzer.hyena_payout_display import format_manual_check_lines

    hit = HyenaHit(
        machine_key="tokyo_revengers",
        rule_id="revengers_visual_at_post_shallow",
        label="【要目視/A】東リベ AT直後→周期pt確認",
        priority="high",
        cd_dai="0353",
        machine_name="東リベ",
        final_game=30,
        diff_coins=None,
        status="visual",
        payout_pct=104,
        manual_check=("①右下周期ptを読む", "②緑ステチェン確認"),
    )
    lines = format_manual_check_lines(hit)
    assert any("見る1: 右下周期pt" in line for line in lines)
    block = "\n".join(format_machine_block([hit]))
    assert "早見" not in block
    assert "見る1: 右下周期pt" in block
    assert "└" not in block
