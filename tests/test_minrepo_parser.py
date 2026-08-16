from __future__ import annotations

from datetime import date

from slot_analyzer.parsers.minrepo_parser import (
    parse_date_label,
    parse_highlights,
    parse_tag_page,
)


SAMPLE_HTML = """
<table>
  <tr>
    <th>日付</th><th>総差枚</th><th>平均差枚</th><th>平均G</th><th>機種・末尾</th>
  </tr>
  <tr>
    <td><a href="https://min-repo.com/3213599/">7/7(火)</a></td>
    <td>+137,350</td><td>+494</td><td>4,966</td>
    <td>◎L戦国乙女5 業火を穿つ宿焔の双刃▲戦国コレクション6▲末尾2</td>
  </tr>
  <tr>
    <td><a href="https://min-repo.com/3215600/">7/8(水)</a></td>
    <td>-</td><td>-</td><td>2,136</td><td></td>
  </tr>
  <tr>
    <td><a href="https://min-repo.com/3000000/">2025/12/19(金)</a></td>
    <td>+62,689</td><td>+276</td><td>4,780</td>
    <td>☆吉宗◎スマスロ化物語◯末尾7</td>
  </tr>
</table>
"""


def test_parse_date_label_without_year() -> None:
    parsed, weekday = parse_date_label("7/7(火)", 2026)
    assert parsed == date(2026, 7, 7)
    assert weekday == "火"


def test_parse_date_label_with_year() -> None:
    parsed, weekday = parse_date_label("2025/12/19(金)", 2026)
    assert parsed == date(2025, 12, 19)
    assert weekday == "金"


def test_parse_highlights() -> None:
    machines, tails = parse_highlights(
        "◎L戦国乙女5 業火を穿つ宿焔の双刃▲戦国コレクション6▲末尾2"
    )
    assert len(machines) == 2
    assert machines[0].rating == "◎"
    assert machines[0].name == "L戦国乙女5 業火を穿つ宿焔の双刃"
    assert machines[1].rating == "▲"
    assert tails == (2,)


def test_parse_tag_page() -> None:
    summaries = parse_tag_page(
        SAMPLE_HTML,
        shop_key="super_dome_shinhorikawa",
        page_url="https://min-repo.com/tag/test/",
        default_year=2026,
    )
    assert len(summaries) == 3
    assert summaries[0].total_diff == 137350
    assert summaries[0].avg_g == 4966
    assert summaries[1].total_diff is None
    assert summaries[2].tail_highlights == (7,)
