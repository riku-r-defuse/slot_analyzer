from __future__ import annotations

from datetime import date

from slot_analyzer.hyena_fetch import latest_detail_by_dai
from slot_analyzer.parsers.ptown_detail_parser import MachineDetailRecord


def _rec(cd_dai: str, biz: date) -> MachineDetailRecord:
    return MachineDetailRecord(
        shop_key="super_dome_shinhorikawa",
        business_date=biz,
        cd_dai=cd_dai,
        cd_kisyu="99120358",
        machine_name="繝溘Μ繧ｪ繝ｳ繧ｴ繝・ラ",
        bai=4.0,
        total_g=100,
        bb_count=0,
        reg_count=0,
        bonus_count=0,
        diff_coins=0,
        final_game=50,
        max_payout=None,
        cd_dai_prev=None,
        cd_dai_next=None,
        fg_new=0,
        machine_type="slot",
    )


def test_latest_detail_by_dai_prefers_target_date() -> None:
    records = [
        _rec("685", date(2026, 7, 16)),
        _rec("685", date(2026, 7, 17)),
    ]
    picked = latest_detail_by_dai(records, prefer_date=date(2026, 7, 17))
    assert picked["685"].business_date == date(2026, 7, 17)


def test_latest_detail_by_dai_falls_back_to_max_date() -> None:
    records = [
        _rec("685", date(2026, 7, 15)),
        _rec("685", date(2026, 7, 16)),
    ]
    picked = latest_detail_by_dai(records, prefer_date=date(2026, 7, 17))
    assert picked["685"].business_date == date(2026, 7, 16)
