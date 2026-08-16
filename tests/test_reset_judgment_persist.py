from __future__ import annotations

from datetime import date

import pandas as pd

from slot_analyzer.hyena_reset import annotate_reset_columns, clear_install_date_cache


def test_annotate_reset_columns_adds_persistable_fields() -> None:
    clear_install_date_cache()
    df = pd.DataFrame(
        [
            {
                "shop_key": "super_dome_shinhorikawa",
                "date": date(2026, 8, 11),
                "cd_dai": "1001",
                "cd_kisyu": "x",
                "machine_name": "L東京喰種",
                "total_g": 100,
                "final_game": 200,
                "fg_new": 1,
                "days_since_first": 5,
                "install_date": None,
                "first_hit_game_proxy": None,
                "first_cz_hit_game_proxy": None,
                "first_at_hit_game_proxy": None,
                "first_reg_hit_game_proxy": None,
            }
        ]
    )
    out = annotate_reset_columns(df)
    assert int(out.iloc[0]["is_reset"]) == 1
    assert out.iloc[0]["reset_confidence"]
    assert "reset_reasons" in out.columns
    assert "reset_rule_id" in out.columns
