from __future__ import annotations

from slot_analyzer.hyena_rules import load_hyena_rules
from slot_analyzer.hyena_wari import (
    MACHINE_LABELS,
    check_wari,
    format_wari_message,
)


def test_machine_labels_all_in_rules() -> None:
    keys = set((load_hyena_rules().get("machines") or {}).keys())
    missing = [k for k in MACHINE_LABELS if k not in keys]
    assert missing == []


def test_check_wari_god_deep_ceiling() -> None:
    auto, visual, _ = check_wari(
        "million_god_kiseki",
        final_game=1140,
        diff_coins=-4285,
    )
    assert auto, "深いG数で自動ヒットが出るはず"
    payouts = [h.payout_pct for h in auto if h.payout_pct]
    assert payouts and max(payouts) >= 108


def test_check_wari_no_input_no_crash() -> None:
    auto, visual, approaches = check_wari("million_god_kiseki")
    assert approaches == []  # G未入力なら接近なし
    msg = format_wari_message("million_god_kiseki")
    assert "G未入力" in msg


def test_format_wari_message_no_hit() -> None:
    msg = format_wari_message(
        "million_god_kiseki",
        final_game=10,
        diff_coins=0,
    )
    assert "機械割チェック" in msg
    assert "現在G 10" in msg


def test_check_wari_unknown_machine() -> None:
    auto, visual, approaches = check_wari("unknown_machine_key")
    assert auto == [] and visual == [] and approaches == []
