from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, timedelta

from bs4 import BeautifulSoup

from slot_analyzer.machine_type import classify_machine_type
from slot_analyzer.parsers.ptown_detail_parser import MachineDetailRecord
from slot_analyzer.parsers.ptown_hist import (
    extract_bio3_hist,
    extract_earliest_at_hit_game,
    extract_earliest_cz_hit_game,
    extract_earliest_hit_game,
    extract_earliest_reg_hit_game,
    extract_kabaneri_hist,
    extract_kaguya_hist,
    extract_last_completed_at,
    extract_otome5_hist,
    extract_prev_prev_completed_at,
    extract_prev3_completed_at,
    extract_reg_through,
)
from slot_analyzer.parsers.ptown_parser import MachineDailyRecord, MachineModel

INDEX_SORT_RE = re.compile(r"/hit/index_sort/(\d+)/([^/]+)/?")
REFERENCE_DATE_RE = re.compile(r"データ更新日時：\s*(\d{4})/(\d{2})/(\d{2})")
DAY_OFFSETS = {"本日": 0, "1日前": 1, "2日前": 2}
RECENT_DAY_DEPTH = 3


def _is_otome5_name(machine_name: str | None, cd_kisyu: str | None) -> bool:
    if str(cd_kisyu or "") in {"226050000"}:
        return True
    name = machine_name or ""
    return "戦国乙女5" in name or "業火を穿つ宿焔" in name or "宿焔の双刃" in name


def _is_kaguya_name(machine_name: str | None, cd_kisyu: str | None) -> bool:
    if str(cd_kisyu or "") in {"224080002"}:
        return True
    return "かぐや" in (machine_name or "")


def _is_kabaneri_name(machine_name: str | None, cd_kisyu: str | None) -> bool:
    if str(cd_kisyu or "") in {"99120354", "226020000"}:
        return True
    name = machine_name or ""
    return "カバネリ" in name or "海門" in name


def _is_bio3_name(machine_name: str | None, cd_kisyu: str | None) -> bool:
    if str(cd_kisyu or "") in {"99120365", "226040000"}:
        return True
    name = machine_name or ""
    return "バイオハザードRE" in name or "ﾊﾞｲｵﾊｻﾞｰﾄﾞRE" in name


@dataclass(frozen=True)
class PapimoMachineEntry:
    machine_id: str
    machine_name: str
    rate_suffix: str


def _parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    text = value.strip().replace(",", "")
    if not text or text == "-":
        return None
    return int(text)


def _normalize_machine_name(text: str) -> str:
    return re.sub(r"^\d+台", "", text).strip()


def parse_reference_date(html: str, *, fallback: date | None = None) -> date:
    match = REFERENCE_DATE_RE.search(html)
    if match:
        return date(int(match[1]), int(match[2]), int(match[3]))
    return fallback or date.today()


def parse_max_pages(html: str) -> int:
    soup = BeautifulSoup(html, "lxml")
    raw = soup.select_one("#max_page")
    if raw and raw.get("value", "").isdigit():
        return max(1, int(raw["value"]))
    return 1


def parse_machine_index_entries(html: str, *, rate_suffix: str) -> list[PapimoMachineEntry]:
    soup = BeautifulSoup(html, "lxml")
    entries: list[PapimoMachineEntry] = []
    seen: set[str] = set()
    for link in soup.select("a[href*='index_sort/']"):
        href = link.get("href", "")
        match = INDEX_SORT_RE.search(href)
        if not match or match[2] != rate_suffix:
            continue
        machine_id = match[1]
        if machine_id in seen:
            continue
        seen.add(machine_id)
        name_node = link.select_one("p.name")
        raw_name = name_node.get_text(" ", strip=True) if name_node else link.get_text(" ", strip=True)
        entries.append(
            PapimoMachineEntry(
                machine_id=machine_id,
                machine_name=_normalize_machine_name(raw_name),
                rate_suffix=rate_suffix,
            )
        )
    return entries


def parse_machine_models(
    html: str,
    *,
    rate_suffix: str,
    bai: float,
) -> list[MachineModel]:
    models: list[MachineModel] = []
    for entry in parse_machine_index_entries(html, rate_suffix=rate_suffix):
        models.append(
            MachineModel(
                machine_name=entry.machine_name,
                cd_kisyu=entry.machine_id,
                bai=bai,
                table_numbers=(),
            )
        )
    return models


def parse_sort_daily_records(
    html: str,
    *,
    shop_key: str,
    machine_name: str,
    cd_kisyu: str,
    bai: float,
    reference_date: date,
    day_offsets: tuple[int, ...] = (0, 1, 2),
) -> list[MachineDailyRecord]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table.sort-data")
    if table is not None:
        records: list[MachineDailyRecord] = []
        for row in table.select("tbody tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
            if len(cells) < 2:
                continue
            cd_dai = cells[0]
            if not cd_dai.isdigit():
                continue
            for offset in day_offsets:
                value_index = offset + 1
                if value_index >= len(cells):
                    continue
                toku_count = _parse_int(cells[value_index])
                records.append(
                    MachineDailyRecord(
                        shop_key=shop_key,
                        business_date=reference_date - timedelta(days=offset),
                        cd_dai=cd_dai,
                        cd_kisyu=cd_kisyu,
                        machine_name=machine_name,
                        bai=bai,
                        toku_count=toku_count,
                        toku_ratio=None,
                        toku_max=None,
                        estimated_total_g=None,
                        machine_type=classify_machine_type(toku_count=toku_count),
                    )
                )
        return records

    # sort-data が無い形式は呼び出し側で parse_sort_stat_daily_records を使う
    return []


def parse_sort_stat_daily_records(
    html: str,
    *,
    shop_key: str,
    machine_name: str,
    cd_kisyu: str,
    bai: float,
    business_date: date,
) -> list[MachineDailyRecord]:
    """table.sort（台番/BB/RB/総スタート…）形式の1日分一覧を取る。"""
    soup = BeautifulSoup(html, "lxml")
    table = None
    for candidate in soup.select("table.sort"):
        headers = [
            th.get_text(" ", strip=True).replace(" ", "").replace("　", "")
            for th in candidate.find_all("th")
        ]
        joined = "".join(headers)
        if "台番" in joined and ("総スタート" in joined or "BB回数" in joined or "ＢＢ回数" in joined):
            table = candidate
            break
    if table is None:
        return []

    headers = [
        th.get_text(" ", strip=True).replace(" ", "").replace("　", "")
        for th in table.find_all("th")
    ]
    header_map = {header: index for index, header in enumerate(headers)}

    def _cell(cells: list[str], *names: str) -> str | None:
        for name in names:
            idx = header_map.get(name)
            if idx is not None and idx < len(cells):
                return cells[idx]
        return None

    records: list[MachineDailyRecord] = []
    for row in table.select("tbody tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
        if not cells:
            continue
        cd_dai = cells[0]
        if not cd_dai.isdigit():
            continue
        bb_count = _parse_int(_cell(cells, "BB回数", "ＢＢ回数") or "")
        reg_count = _parse_int(_cell(cells, "RB回数") or "")
        total_g = _parse_int(_cell(cells, "総スタート") or "")
        diff_coins = _parse_int(_cell(cells, "持ちメダル") or "")
        toku_count = bb_count
        if toku_count is None and reg_count is not None:
            toku_count = reg_count
        records.append(
            MachineDailyRecord(
                shop_key=shop_key,
                business_date=business_date,
                cd_dai=cd_dai,
                cd_kisyu=cd_kisyu,
                machine_name=machine_name,
                bai=bai,
                toku_count=toku_count,
                toku_ratio=None,
                toku_max=None,
                estimated_total_g=total_g,
                machine_type=classify_machine_type(
                    toku_count=toku_count,
                    bb_count=bb_count,
                    bonus_count=(
                        (bb_count or 0) + (reg_count or 0)
                        if bb_count is not None or reg_count is not None
                        else None
                    ),
                ),
                diff_coins=diff_coins,
            )
        )
    return records


def _parse_data_table_row_values(
    row,
    *,
    headers: list[str],
    column_map: dict[str, str],
) -> dict[str, object]:
    cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
    if not cells:
        return {}

    values: dict[str, object] = {}
    for index, header in enumerate(headers[1:], start=1):
        key = column_map.get(header)
        if key is None or index >= len(cells):
            continue
        raw = cells[index]
        if key in {"bb_count", "reg_count", "total_g", "final_game", "max_payout"}:
            values[key] = _parse_int(raw)
        else:
            values[key] = raw or None
    return values


def _data_table_column_map() -> dict[str, str]:
    return {
        "BB回数": "bb_count",
        "RB回数": "reg_count",
        "合成確率": "combined_prob",
        "総スタート": "total_g",
        "最終スタート": "final_game",
        "最大出メダル": "max_payout",
    }


def parse_dai_detail_record_for_date(
    html: str,
    *,
    shop_key: str,
    cd_dai: str,
    bai: float,
    business_date: date,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
    row_label: str = "本日",
) -> MachineDetailRecord | None:
    """日付付き view URL から特定営業日の詳細1件を取り出す。"""
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table.data")
    if table is None:
        return None

    resolved_name = machine_name or _extract_machine_name(html) or ""
    resolved_kisyu = cd_kisyu or _extract_machine_id(html) or ""
    headers = [th.get_text(" ", strip=True).replace(" ", "") for th in table.find_all("th")]
    column_map = _data_table_column_map()

    for row in table.select("tbody tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
        if not cells or cells[0] != row_label:
            continue

        values = _parse_data_table_row_values(row, headers=headers, column_map=column_map)
        bb_count = values.get("bb_count")  # type: ignore[assignment]
        reg_count = values.get("reg_count")  # type: ignore[assignment]
        bonus_count = None
        if isinstance(bb_count, int) or isinstance(reg_count, int):
            bonus_count = (bb_count or 0) + (reg_count or 0)

        record = MachineDetailRecord(
            shop_key=shop_key,
            business_date=business_date,
            cd_dai=cd_dai,
            cd_kisyu=resolved_kisyu,
            machine_name=resolved_name,
            bai=bai,
            total_g=values.get("total_g"),  # type: ignore[arg-type]
            bb_count=bb_count,  # type: ignore[arg-type]
            reg_count=reg_count,  # type: ignore[arg-type]
            bonus_count=bonus_count,
            combined_prob=values.get("combined_prob"),  # type: ignore[arg-type]
            final_game=values.get("final_game"),  # type: ignore[arg-type]
            max_payout=values.get("max_payout"),  # type: ignore[arg-type]
            machine_type=classify_machine_type(
                bb_count=bb_count if isinstance(bb_count, int) else None,
                bonus_count=bonus_count,
            ),
        )
        # 空の「本日」行をその日付の詳細として保存しない（未公開なら後で取り直す）
        if (
            record.total_g is None
            and record.bb_count is None
            and record.reg_count is None
        ):
            return None
        if row_label == "本日":
            return _with_reg_through(record, html)
        return record
    return None


def parse_dai_daily_record_for_date(
    html: str,
    *,
    shop_key: str,
    cd_dai: str,
    bai: float,
    business_date: date,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
    row_label: str = "本日",
) -> MachineDailyRecord | None:
    """日付付き view URL から特定営業日の一覧1件を取り出す（BB回数を初当たり数として扱う）。"""
    detail = parse_dai_detail_record_for_date(
        html,
        shop_key=shop_key,
        cd_dai=cd_dai,
        bai=bai,
        business_date=business_date,
        machine_name=machine_name,
        cd_kisyu=cd_kisyu,
        row_label=row_label,
    )
    if detail is None:
        return None

    toku_count = detail.bb_count
    return MachineDailyRecord(
        shop_key=shop_key,
        business_date=business_date,
        cd_dai=cd_dai,
        cd_kisyu=detail.cd_kisyu,
        machine_name=detail.machine_name,
        bai=bai,
        toku_count=toku_count,
        toku_ratio=None,
        toku_max=None,
        estimated_total_g=None,
        machine_type=classify_machine_type(toku_count=toku_count),
    )


def _extract_machine_id(html: str) -> str | None:
    match = INDEX_SORT_RE.search(html)
    return match.group(1) if match else None


def parse_history_nmk_statuses(html: str) -> list[str]:
    """当日の大当り履歴 table.history からステータスを新しい順で返す.

    例: ['BIG', 'BIG', 'REG', ...]
    ホールが履歴非公開のとき / データ無しのときは空リスト。
    """
    return [str(row["nmk_status"]) for row in parse_history_entries(html)]


def _parse_history_int(raw: str | None) -> int | None:
    if raw is None:
        return None
    text = raw.strip().replace(",", "").replace("\xa0", "").replace("&nbsp;", "")
    if not text or text == "-":
        return None
    # 出メダルが ▲50 / -50 / △ 表記でも数値化
    text = text.replace("▲", "-").replace("△", "").replace("−", "-")
    if text.replace("-", "", 1).isdigit() or (
        text.startswith("-") and text[1:].replace(".", "", 1).isdigit()
    ):
        try:
            return int(float(text))
        except ValueError:
            return None
    return None


def parse_history_entries(html: str) -> list[dict]:
    """PAPIMO 当日大当り履歴 → P-town Hist 互換エントリ（新しい順）.

    列: 回数(ren) / スタート(game) / 出メダル(sum_dedama) / ステータス
    """
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("#tab-history-index table.history, table.history")
    if table is None:
        return []

    rows_out: list[dict] = []
    for index, row in enumerate(table.select("tbody tr")):
        sts_node = row.select_one("td.sts p.big, td.sts p.reg, td.sts p, td.sts")
        if sts_node is None:
            continue
        status = sts_node.get_text(" ", strip=True).upper().replace(" ", "")
        if not status:
            continue

        cnt_node = row.select_one("td.cnt")
        start_node = row.select_one("td.start")
        out_node = row.select_one("td.out")
        ren = _parse_history_int(cnt_node.get_text(" ", strip=True) if cnt_node else None)
        game = _parse_history_int(start_node.get_text(" ", strip=True) if start_node else None)
        payout = _parse_history_int(out_node.get_text(" ", strip=True) if out_node else None)

        # REG で回数空欄 → 単発扱い（ren=1）
        if ren is None and status.startswith("REG"):
            ren = 1
        if ren is None:
            ren = 1

        is_at = (
            status in {"BIG", "BB", "AT", "ART", "AT/ART", "ボーナス", "BONUS"}
            or status.startswith("BIG")
            or status.startswith("AT")
        )
        rows_out.append(
            {
                "bonusId": 10_000 - index,
                "nmk_status": status,
                "ren": ren,
                "game": game or 0,
                "sum_dedama": payout if payout is not None else 0,
                # AT/BIG のみ連荘終点。REG はチェーンに混ぜない
                "fg_end": bool(is_at),
            }
        )
    return rows_out


def parse_reg_through_from_history(html: str):
    """PAPIMO 大当り履歴 → RegThroughProxy（P-town Hist と同じ判定）."""
    return extract_reg_through(parse_history_entries(html))


def _with_hist_proxies(record: MachineDetailRecord, html: str) -> MachineDetailRecord:
    hist = parse_history_entries(html)
    if not hist:
        return record

    updates: dict = {}
    reg_through = extract_reg_through(
        hist,
        machine_name=record.machine_name,
        cd_kisyu=record.cd_kisyu,
    )
    if reg_through.applicable:
        updates["reg_through_count"] = reg_through.through_count
        updates["last_nmk_status"] = reg_through.last_nmk_status

    prev_at = extract_last_completed_at(
        hist,
        machine_name=record.machine_name,
        cd_kisyu=record.cd_kisyu,
    )
    if prev_at is not None:
        updates["prev_at_payout_proxy"] = prev_at.payout
        updates["prev_at_zone_g_proxy"] = prev_at.zone_g
        updates["prev_at_ren_proxy"] = prev_at.ren_max

    prev_prev = extract_prev_prev_completed_at(
        hist,
        machine_name=record.machine_name,
        cd_kisyu=record.cd_kisyu,
    )
    if prev_prev is not None:
        updates["prev_prev_at_payout_proxy"] = prev_prev.payout
        updates["prev_prev_at_zone_g_proxy"] = prev_prev.zone_g

    prev3 = extract_prev3_completed_at(
        hist,
        machine_name=record.machine_name,
        cd_kisyu=record.cd_kisyu,
    )
    if prev3 is not None:
        updates["prev_prev_prev_at_payout_proxy"] = prev3.payout
        updates["prev_prev_prev_at_zone_g_proxy"] = prev3.zone_g

    earliest = extract_earliest_hit_game(
        hist,
        machine_name=record.machine_name,
        cd_kisyu=record.cd_kisyu,
    )
    if earliest is not None:
        updates["first_hit_game_proxy"] = earliest
    cz = extract_earliest_cz_hit_game(
        hist,
        machine_name=record.machine_name,
        cd_kisyu=record.cd_kisyu,
    )
    if cz is not None:
        updates["first_cz_hit_game_proxy"] = cz
    first_at = extract_earliest_at_hit_game(
        hist,
        machine_name=record.machine_name,
        cd_kisyu=record.cd_kisyu,
    )
    if first_at is not None:
        updates["first_at_hit_game_proxy"] = first_at
    first_reg = extract_earliest_reg_hit_game(
        hist,
        machine_name=record.machine_name,
        cd_kisyu=record.cd_kisyu,
    )
    if first_reg is not None:
        updates["first_reg_hit_game_proxy"] = first_reg

    kab = None
    otome = None
    kaguya = None
    bio3 = None
    if _is_otome5_name(record.machine_name, record.cd_kisyu):
        otome = extract_otome5_hist(hist)
    elif _is_kaguya_name(record.machine_name, record.cd_kisyu):
        kaguya = extract_kaguya_hist(hist)
    elif _is_kabaneri_name(record.machine_name, record.cd_kisyu):
        kab = extract_kabaneri_hist(hist, final_game=record.final_game)
    elif _is_bio3_name(record.machine_name, record.cd_kisyu):
        bio3 = extract_bio3_hist(hist)
    if otome is not None:
        updates["upper_entry_count_proxy"] = otome.upper_at_entry_count_last_chain
    elif kaguya is not None and kaguya.applicable:
        updates["kaguya_reg_through"] = kaguya.reg_through
        updates["kaguya_cz_through"] = kaguya.cz_through
        updates["kaguya_total_through"] = kaguya.total_through
    elif kab is not None:
        updates["prev_at_kakenuke_flag"] = kab.prev_at_kakenuke
        updates["upper_entry_count_proxy"] = kab.upper_entry_count_last_chain
        updates["kokuen_absorb_count"] = kab.kokuen_absorb_count
        updates["is_shortened_proxy"] = kab.is_shortened_proxy
        updates["final_upper_payout_proxy"] = kab.final_upper_payout
        updates["cycle_1_reached_proxy"] = kab.cycle_1_reached_proxy
        updates["cycle_2_reached_proxy"] = kab.cycle_2_reached_proxy
    elif bio3 is not None and bio3.applicable:
        updates["upper_entry_count_proxy"] = 1 if bio3.upper_after_proxy else 0

    if not updates:
        return record
    return replace(record, **updates)


def _with_reg_through(record: MachineDetailRecord, html: str) -> MachineDetailRecord:
    """後方互換: 履歴があれば全 proxy を付与."""
    return _with_hist_proxies(record, html)


def _extract_machine_name(html: str) -> str | None:
    soup = BeautifulSoup(html, "lxml")
    name_node = soup.select_one("div.panel-machine p.name")
    if name_node:
        return _normalize_machine_name(name_node.get_text(" ", strip=True))
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if " - " in title:
        part = title.split(" - ", 1)[1]
        return _normalize_machine_name(part.split(" - ", 1)[0])
    return None


def parse_dai_detail_records(
    html: str,
    *,
    shop_key: str,
    cd_dai: str,
    bai: float,
    reference_date: date,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
    day_offsets: tuple[int, ...] = (0, 1, 2),
) -> list[MachineDetailRecord]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table.data")
    if table is None:
        return []

    resolved_name = machine_name or _extract_machine_name(html) or ""
    resolved_kisyu = cd_kisyu or _extract_machine_id(html) or ""
    headers = [th.get_text(" ", strip=True).replace(" ", "") for th in table.find_all("th")]
    column_map = {
        "BB回数": "bb_count",
        "RB回数": "reg_count",
        "合成確率": "combined_prob",
        "総スタート": "total_g",
        "最終スタート": "final_game",
        "最大出メダル": "max_payout",
    }

    records: list[MachineDetailRecord] = []
    for row in table.select("tbody tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
        if not cells:
            continue
        label = cells[0]
        offset = DAY_OFFSETS.get(label)
        if offset is None or offset not in day_offsets:
            continue

        values: dict[str, object] = {}
        for index, header in enumerate(headers[1:], start=1):
            key = column_map.get(header)
            if key is None or index >= len(cells):
                continue
            raw = cells[index]
            if key in {"bb_count", "reg_count", "total_g", "final_game", "max_payout"}:
                values[key] = _parse_int(raw)
            else:
                values[key] = raw or None

        bb_count = values.get("bb_count")  # type: ignore[assignment]
        reg_count = values.get("reg_count")  # type: ignore[assignment]
        bonus_count = None
        if isinstance(bb_count, int) or isinstance(reg_count, int):
            bonus_count = (bb_count or 0) + (reg_count or 0)

        records.append(
            MachineDetailRecord(
                shop_key=shop_key,
                business_date=reference_date - timedelta(days=offset),
                cd_dai=cd_dai,
                cd_kisyu=resolved_kisyu,
                machine_name=resolved_name,
                bai=bai,
                total_g=values.get("total_g"),  # type: ignore[arg-type]
                bb_count=bb_count,  # type: ignore[arg-type]
                reg_count=reg_count,  # type: ignore[arg-type]
                bonus_count=bonus_count,
                combined_prob=values.get("combined_prob"),  # type: ignore[arg-type]
                final_game=values.get("final_game"),  # type: ignore[arg-type]
                max_payout=values.get("max_payout"),  # type: ignore[arg-type]
                machine_type=classify_machine_type(
                    bb_count=bb_count if isinstance(bb_count, int) else None,
                    bonus_count=bonus_count,
                ),
            )
        )
    # 当日の大当り履歴は「本日」行だけに付与
    if 0 in day_offsets:
        records = [
            _with_reg_through(rec, html) if (reference_date - rec.business_date).days == 0 else rec
            for rec in records
        ]
    return records
