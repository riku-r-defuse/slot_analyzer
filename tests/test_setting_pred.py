from __future__ import annotations

from datetime import date
from pathlib import Path

from slot_analyzer.setting_pred import (
    ensure_day,
    parse_pick,
    set_shop_prediction,
    set_verification,
    summarize,
    iter_day_files,
)


def test_setting_pred_roundtrip(tmp_path: Path, monkeypatch) -> None:
    import slot_analyzer.setting_pred as sp

    monkeypatch.setattr(sp, "PRED_DIR", tmp_path)
    d = date(2026, 7, 25)
    path, payload, created = ensure_day(d)
    assert created
    assert path.exists()
    assert "super_dome_shinhorikawa" in payload["shops"]

    set_shop_prediction(
        payload,
        "super_dome_shinhorikawa",
        hypothesis="7末偏重",
        confidence="B",
        action="play",
        picks=[parse_pick("北斗:0601:スコア高")],
        replace_picks=True,
    )
    payload["play_day"] = True
    sp.save_day(payload)

    loaded = sp.load_day(d)
    assert loaded is not None
    shop = loaded["shops"]["super_dome_shinhorikawa"]
    assert shop["hypothesis"] == "7末偏重"
    assert shop["picks"][0]["dai"] == "0601"

    set_verification(loaded, "super_dome_shinhorikawa", grade="○", notes="一致")
    sp.save_day(loaded)
    again = sp.load_day(d)
    assert again["shops"]["super_dome_shinhorikawa"]["verification"]["grade"] == "o"

    summary = summarize(iter_day_files())
    assert summary["days"] == 1
    assert summary["overall"].o == 1
    assert summary["overall"].hit_rate == 1.0
