from __future__ import annotations

from pathlib import Path

from slot_analyzer.parsers.papimo_parser import (
    parse_history_entries,
    parse_history_nmk_statuses,
    parse_reg_through_from_history,
)
from slot_analyzer.parsers.ptown_hist import extract_kabaneri_hist, extract_reg_through

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "papimo_history_hokuto.html"


def test_parse_papimo_history_statuses_newest_first() -> None:
    html = FIXTURE.read_text(encoding="utf-8")
    statuses = parse_history_nmk_statuses(html)
    assert statuses[:5] == ["BIG", "BIG", "REG", "BIG", "BIG"]


def test_papimo_reg_through_matches_hist_logic() -> None:
    html = FIXTURE.read_text(encoding="utf-8")
    proxy = parse_reg_through_from_history(html)
    assert proxy.applicable is True
    # newest is BIG → through 0
    assert proxy.through_count == 0
    assert proxy.last_nmk_status == "BIG"


def test_papimo_reg_through_counts_leading_regs() -> None:
    html = """
    <div id="tab-history-index">
      <table class="history"><tbody>
        <tr><td class="sts"><p class="reg">REG</p></td></tr>
        <tr><td class="sts"><p class="reg">REG</p></td></tr>
        <tr><td class="sts"><p class="reg">REG</p></td></tr>
        <tr><td class="sts"><p class="reg">REG</p></td></tr>
        <tr><td class="sts"><p class="big">BIG</p></td></tr>
      </tbody></table>
    </div>
    """
    proxy = parse_reg_through_from_history(html)
    assert proxy.through_count == 4
    # same as P-town Hist extractor
    hist = [
        {"bonusId": 5, "nmk_status": "REG"},
        {"bonusId": 4, "nmk_status": "REG"},
        {"bonusId": 3, "nmk_status": "REG"},
        {"bonusId": 2, "nmk_status": "REG"},
        {"bonusId": 1, "nmk_status": "BIG"},
    ]
    assert extract_reg_through(hist).through_count == 4


def test_papimo_history_entries_include_game_and_payout() -> None:
    html = FIXTURE.read_text(encoding="utf-8")
    entries = parse_history_entries(html)
    assert entries[0]["nmk_status"] == "BIG"
    assert entries[0]["game"] == 1
    assert entries[0]["sum_dedama"] == 157
    assert entries[0]["ren"] == 66
    assert entries[2]["nmk_status"] == "REG"
    assert entries[2]["ren"] == 1  # blank cnt → 単発


def test_papimo_kabaneri_absorb_from_synthetic_history() -> None:
    html = """
    <div id="tab-history-index">
      <table class="history"><tbody>
        <tr><td class="cnt">1</td><td class="start">998</td><td class="out">500</td>
            <td class="sts"><p class="big">AT</p></td></tr>
        <tr><td class="cnt">&nbsp;</td><td class="start">30</td><td class="out">80</td>
            <td class="sts"><p class="reg">REG</p></td></tr>
        <tr><td class="cnt">1</td><td class="start">580</td><td class="out">-50</td>
            <td class="sts"><p class="big">AT</p></td></tr>
      </tbody></table>
    </div>
    """
    hist = parse_history_entries(html)
    proxy = extract_kabaneri_hist(hist)
    assert proxy is not None
    assert proxy.rb_single_count == 1
    assert proxy.st_kakenuke_count == 1
    assert proxy.ceiling_hit_count == 1
    assert proxy.kokuen_absorb_count == 3
