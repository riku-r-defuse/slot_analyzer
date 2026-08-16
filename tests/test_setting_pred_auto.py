from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from slot_analyzer.setting_pred_auto import apply_auto_draft, apply_auto_verify, draft_shop


def test_auto_draft_and_verify(tmp_path: Path, monkeypatch) -> None:
    import slot_analyzer.setting_pred as sp
    import slot_analyzer.setting_pred_auto as spa

    monkeypatch.setattr(sp, "PRED_DIR", tmp_path)
    monkeypatch.setattr(spa, "CSV_DIR", tmp_path)

    d = date(2026, 7, 24)  # Friday
    rows = []
    for i, day in enumerate([date(2026, 7, 17), date(2026, 7, 18), date(2026, 7, 23)]):
        for tail in range(10):
            for n in range(5):
                rows.append(
                    {
                        "shop_key": "super_dome_shinhorikawa",
                        "date": day.isoformat(),
                        "cd_dai": f"{tail}{n:03d}"[-4:].zfill(4),
                        "machine_name": "L北斗",
                        "setting_score": 80 if tail == 7 else 50,
                        "diff_coins": 800 if tail == 7 else -100,
                        "dai_tail": str(tail),
                        "weekday": "金" if day.weekday() == 4 else "木",
                        "confidence": "high",
                        "high_setting_score": 1 if tail == 7 else 0,
                    }
                )
    # target day results for verify
    for n in range(3):
        rows.append(
            {
                "shop_key": "super_dome_shinhorikawa",
                "date": d.isoformat(),
                "cd_dai": f"070{n}",
                "machine_name": "L北斗",
                "setting_score": 75,
                "diff_coins": 600,
                "dai_tail": "7",
                "weekday": "金",
                "confidence": "high",
                "high_setting_score": 1,
            }
        )
    df = pd.DataFrame(rows)
    for shop in (
        "super_dome_shinhorikawa",
        "entertainment_omega_teramachi",
        "amuse_kawaramachi_marutamachi",
    ):
        out = tmp_path / f"{shop}_ptown_machine_daily_enriched.csv"
        df.assign(shop_key=shop).to_csv(out, index=False)

    path, payload = apply_auto_draft(d, force=True)
    assert path.exists()
    main = payload["shops"]["super_dome_shinhorikawa"]
    assert main["hypothesis"]
    assert main["confidence"] in {"A", "B", "C"}

    path2, payload2 = apply_auto_verify(d, force=True)
    assert payload2 is not None
    grade = payload2["shops"]["super_dome_shinhorikawa"]["verification"]["grade"]
    assert grade in {"o", "delta", "x", "skip_correct"}
