from __future__ import annotations

from datetime import date
from pathlib import Path

from slot_analyzer.parsers.papimo_parser import (
    parse_dai_detail_record_for_date,
    parse_dai_detail_records,
    parse_machine_index_entries,
    parse_reference_date,
    parse_sort_daily_records,
)

PROBE_DIR = Path(__file__).resolve().parents[1] / "_probe_detail"


def test_parse_machine_index_entries() -> None:
    html = (PROBE_DIR / "papimo_omega.html").read_text(encoding="utf-8")
    entries = parse_machine_index_entries(html, rate_suffix="1-21.73-1504624")
    assert len(entries) >= 10
    first = entries[0]
    assert first.machine_id.isdigit()
    assert first.machine_name
    assert first.rate_suffix == "1-21.73-1504624"


def test_parse_sort_daily_records() -> None:
    html = (PROBE_DIR / "papimo_sort_karakuri.html").read_text(encoding="utf-8")
    reference_date = parse_reference_date(html, fallback=date(2026, 7, 13))
    records = parse_sort_daily_records(
        html,
        shop_key="entertainment_omega_teramachi",
        machine_name="からくりサーカス",
        cd_kisyu="1504624",
        bai=21.73,
        reference_date=reference_date,
        day_offsets=(0, 1, 2),
    )
    assert records
    first = records[0]
    assert first.cd_dai.isdigit()
    assert first.toku_count is not None
    assert first.business_date <= reference_date


def test_parse_sort_stat_daily_records_dipper() -> None:
    html = (PROBE_DIR / "papimo_sort_dipper_stat.html").read_text(encoding="utf-8")
    reference_date = parse_reference_date(html, fallback=date(2026, 8, 5))
    # sort-data が無いページは parse_sort_daily_records では空
    assert (
        parse_sort_daily_records(
            html,
            shop_key="big_dipper_kyoto_ekimae",
            machine_name="スマスロ とある魔術の禁書目録2",
            cd_kisyu="226060012",
            bai=21.73,
            reference_date=reference_date,
            day_offsets=(0,),
        )
        == []
    )
    from slot_analyzer.parsers.papimo_parser import parse_sort_stat_daily_records

    records = parse_sort_stat_daily_records(
        html,
        shop_key="big_dipper_kyoto_ekimae",
        machine_name="スマスロ とある魔術の禁書目録2",
        cd_kisyu="226060012",
        bai=21.73,
        business_date=reference_date,
    )
    assert len(records) == 2
    assert records[0].cd_dai == "0201"
    assert records[0].toku_count == 14
    assert records[0].estimated_total_g == 3041
    assert records[0].diff_coins == 328
    assert records[1].cd_dai == "0202"
    assert records[1].estimated_total_g == 1871
    assert records[1].diff_coins == 3499


def test_parse_dai_detail_records() -> None:
    html = (PROBE_DIR / "papimo_dai_1041.html").read_text(encoding="utf-8")
    reference_date = parse_reference_date(html, fallback=date(2026, 7, 13))
    records = parse_dai_detail_records(
        html,
        shop_key="entertainment_omega_teramachi",
        cd_dai="1041",
        bai=21.73,
        reference_date=reference_date,
        day_offsets=(0, 1, 2),
    )
    assert len(records) == 3
    today = next(record for record in records if record.business_date == reference_date)
    assert today.total_g is not None
    assert today.bb_count is not None or today.reg_count is not None


def test_parse_dai_detail_record_skips_empty_today_row() -> None:
    html = """
    <table class="data">
      <thead><tr>
        <th></th><th>BB回数</th><th>RB回数</th><th>総スタート</th>
      </tr></thead>
      <tbody>
        <tr><td>本日</td><td>-</td><td>-</td><td>-</td></tr>
        <tr><td>1日前</td><td>10</td><td>2</td><td>1500</td></tr>
      </tbody>
    </table>
    """
    record = parse_dai_detail_record_for_date(
        html,
        shop_key="entertainment_omega_teramachi",
        cd_dai="1041",
        bai=21.73,
        business_date=date(2026, 8, 16),
    )
    assert record is None


def test_parse_dai_detail_record_for_date() -> None:
    html = (PROBE_DIR / "papimo_dai_1041.html").read_text(encoding="utf-8")
    record = parse_dai_detail_record_for_date(
        html,
        shop_key="entertainment_omega_teramachi",
        cd_dai="1041",
        bai=21.73,
        business_date=date(2026, 7, 13),
    )
    assert record is not None
    assert record.business_date == date(2026, 7, 13)
    assert record.bb_count == 36
    assert record.total_g == 3677
