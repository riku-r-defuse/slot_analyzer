from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, format_hyena_message
from slot_analyzer.hyena_payout_display import format_auto_hit_line, format_auto_payout_tag
from slot_analyzer.hyena_eval import HyenaHit

NAME = "スマスロ 甲鉄城のカバネリ 海門決戦"
MACHINE = "kabaneri_kaimon"


def test_auto_tag_shows_numeric_pct_for_partial() -> None:
    hit = HyenaHit(
        machine_key=MACHINE,
        rule_id="kabaneri_kageyuki_1500_1999",
        label="景之",
        priority="high",
        cd_dai="1",
        machine_name=NAME,
        final_game=10,
        diff_coins=None,
        status="partial",
        manual_check=("確認",),
        payout_pct=115,
    )
    assert format_auto_payout_tag(hit) == "機械割115%"
    assert "機械割115%" in format_auto_hit_line(hit)
    assert "優先【高】" not in format_auto_hit_line(hit)
    assert "[A]" in format_auto_hit_line(hit)


def test_message_shows_yame_line() -> None:
    ctx = MachineContext(
        cd_dai="3301",
        machine_name=NAME,
        final_game=20,
        final_upper_payout_proxy=1700,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    msg = format_hyena_message("F-1", hits, business_date="2026-07-21")
    assert "機械割115%" in msg
    assert "ヤメ:" in msg


def test_visual_cz_and_sakura_candidates() -> None:
    ctx = MachineContext(
        cd_dai="3302",
        machine_name=NAME,
        final_game=30,
        is_shortened_proxy=False,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    ids = {h.rule_id for h in hits}
    assert "kabaneri_visual_cz" not in ids  # オーブ確認は blocked
    assert "kabaneri_visual_sakura" in ids
    assert all(h.status == "visual" for h in hits if h.rule_id.startswith("kabaneri_visual_"))
    msg = format_hyena_message("F-1", hits, business_date="2026-07-21")
    assert "1台" in msg
    assert "①液晶" in msg
    assert "見て" in msg
    assert "あれば~" in msg


def test_visual_default_kakenuke() -> None:
    ctx = MachineContext(
        cd_dai="3303",
        machine_name=NAME,
        final_game=80,
        prev_at_kakenuke_flag=True,
        is_shortened_proxy=True,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_visual_default_kakenuke" in {h.rule_id for h in hits}
