from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from slot_analyzer.hyena_now_board import (
    format_now_board_message,
    load_now_board,
    save_now_board,
)


@dataclass
class _Hit:
    cd_dai: str
    rule_id: str
    machine_name: str = "テスト機種"
    machine_key: str = "million_god_kiseki"
    label: str = "【S】テスト 108%"
    payout_pct: float | None = 110
    priority: str = "high"
    final_game: int | None = 500
    diff_coins: int | None = -3000
    status: str = "ready"


@dataclass
class _View:
    cd_dai: str


def test_save_and_load_now_board(tmp_path, monkeypatch) -> None:
    import slot_analyzer.hyena_now_board as mod

    monkeypatch.setattr(mod, "STATE_DIR", tmp_path)
    hits = [
        _Hit("0100", "rule_a", payout_pct=110),
        _Hit("0100", "rule_b", payout_pct=115),  # 同一台は高い方だけ
        _Hit("0200", "rule_c", payout_pct=108, final_game=1200),
        _Hit("0300", "rule_v", payout_pct=120, status="visual"),  # 要目視は除外
        _Hit("0400", "rule_thin", payout_pct=104, label="【B】薄い"),  # 薄いは除外
    ]
    save_now_board(
        "test_shop",
        date(2026, 7, 31),
        hits=hits,
        idle_instant=[_View("0100")],
        idle_early=[],
        idle_strong=[_View("0999")],
        min_payout=108.0,
    )
    board = load_now_board("test_shop")
    assert board is not None
    dais = {h["cd_dai"]: h for h in board["hits"]}
    assert set(dais) == {"0100", "0200"}
    assert dais["0100"]["payout_pct"] == 115
    assert dais["0100"]["idle"] == "instant"
    assert dais["0200"]["idle"] is None


def test_format_now_board_message_sections(tmp_path, monkeypatch) -> None:
    import slot_analyzer.hyena_now_board as mod

    monkeypatch.setattr(mod, "STATE_DIR", tmp_path)
    save_now_board(
        "test_shop",
        date(2026, 7, 31),
        hits=[
            _Hit("0100", "rule_a", payout_pct=115, final_game=30),
            _Hit("0200", "rule_c", payout_pct=108, final_game=900),
        ],
        idle_instant=[_View("0100")],
        idle_early=[],
        idle_strong=[],
        min_payout=108.0,
    )
    board = load_now_board("test_shop")
    msg = format_now_board_message("テスト店", board)
    assert "空き×厚い" in msg
    assert "台0100" in msg
    assert "現在G 30" in msg
    assert "稼働中" in msg
    assert "台0200" in msg


def test_format_now_board_stale_and_missing() -> None:
    msg = format_now_board_message("テスト店", None)
    assert "データなし" in msg

    old = (datetime.now() - timedelta(minutes=30)).isoformat(timespec="seconds")
    board = {"updated_at": old, "hits": []}
    msg = format_now_board_message("テスト店", board)
    assert "古い" in msg
    assert "厚い候補なし" in msg
