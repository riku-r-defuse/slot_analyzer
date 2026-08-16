from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Iterable
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

RATING_SYMBOLS = ("☆", "◎", "◯", "▲")
DATE_LABEL_RE = re.compile(
    r"^(?:(?P<year>\d{4})/)?(?P<month>\d{1,2})/(?P<day>\d{1,2})\((?P<weekday>[月火水木金土日])\)$"
)
MACHINE_SPLIT_RE = re.compile(r"(?=[☆◎◯▲])|(?<=末尾\d)")
TAIL_RE = re.compile(r"^末尾(?P<digit>\d)$")


@dataclass(frozen=True)
class MachineHighlight:
    rating: str
    name: str


@dataclass(frozen=True)
class TailHighlight:
    digit: int


@dataclass(frozen=True)
class DailySummary:
    shop_key: str
    date_label: str
    date: date
    weekday: str
    detail_url: str
    total_diff: int | None
    avg_diff: int | None
    avg_g: int | None
    highlights_raw: str
    machine_highlights: tuple[MachineHighlight, ...]
    tail_highlights: tuple[int, ...]


def parse_date_label(label: str, default_year: int) -> tuple[date, str]:
    match = DATE_LABEL_RE.match(label.strip())
    if not match:
        raise ValueError(f"Unsupported date label: {label}")

    year = int(match.group("year") or default_year)
    month = int(match.group("month"))
    day = int(match.group("day"))
    weekday = match.group("weekday")
    return date(year, month, day), weekday


def parse_int_value(raw: str) -> int | None:
    text = raw.strip().replace(",", "")
    if not text or text == "-":
        return None
    sign = 1
    if text.startswith("+"):
        text = text[1:]
    elif text.startswith("-"):
        sign = -1
        text = text[1:]
    return sign * int(text)


def parse_highlights(raw: str) -> tuple[tuple[MachineHighlight, ...], tuple[int, ...]]:
    if not raw.strip():
        return (), ()

    machines: list[MachineHighlight] = []
    tails: list[int] = []

    for chunk in MACHINE_SPLIT_RE.split(raw.strip()):
        piece = chunk.strip()
        if not piece:
            continue

        rating = ""
        if piece[0] in RATING_SYMBOLS:
            rating = piece[0]
            piece = piece[1:].strip()

        tail_match = TAIL_RE.match(piece)
        if tail_match:
            tails.append(int(tail_match.group("digit")))
            continue

        if piece:
            machines.append(MachineHighlight(rating=rating, name=piece))

    return tuple(machines), tuple(tails)


def parse_daily_row(
    row: Tag,
    *,
    shop_key: str,
    base_url: str,
    default_year: int,
) -> DailySummary | None:
    cells = row.find_all(["td", "th"])
    if len(cells) < 4:
        return None

    link = cells[0].find("a")
    if link is None or not link.get("href"):
        return None

    date_label = link.get_text(strip=True)
    parsed_date, weekday = parse_date_label(date_label, default_year)

    highlights_raw = cells[4].get_text(strip=True) if len(cells) >= 5 else ""
    machines, tails = parse_highlights(highlights_raw)

    return DailySummary(
        shop_key=shop_key,
        date_label=date_label,
        date=parsed_date,
        weekday=weekday,
        detail_url=urljoin(base_url, link["href"]),
        total_diff=parse_int_value(cells[1].get_text()),
        avg_diff=parse_int_value(cells[2].get_text()),
        avg_g=parse_int_value(cells[3].get_text()),
        highlights_raw=highlights_raw,
        machine_highlights=machines,
        tail_highlights=tails,
    )


def parse_daily_table(
    table: Tag,
    *,
    shop_key: str,
    base_url: str,
    default_year: int,
) -> list[DailySummary]:
    if "日付" not in table.get_text():
        return []

    rows = table.find_all("tr")[1:]
    summaries: list[DailySummary] = []
    for row in rows:
        summary = parse_daily_row(
            row,
            shop_key=shop_key,
            base_url=base_url,
            default_year=default_year,
        )
        if summary is not None:
            summaries.append(summary)
    return summaries


def parse_tag_page(
    html: str,
    *,
    shop_key: str,
    page_url: str,
    default_year: int,
) -> list[DailySummary]:
    soup = BeautifulSoup(html, "lxml")
    summaries: list[DailySummary] = []
    seen_urls: set[str] = set()

    for table in soup.find_all("table"):
        for summary in parse_daily_table(
            table,
            shop_key=shop_key,
            base_url=page_url,
            default_year=default_year,
        ):
            if summary.detail_url in seen_urls:
                continue
            seen_urls.add(summary.detail_url)
            summaries.append(summary)

    return summaries


def find_last_page_number(html: str) -> int:
    soup = BeautifulSoup(html, "lxml")
    nav = soup.select_one(".wp-pagenavi")
    if nav is None:
        return 1

    pages = []
    for anchor in nav.find_all("a"):
        text = anchor.get_text(strip=True)
        if text.isdigit():
            pages.append(int(text))
    return max(pages) if pages else 1


def iter_page_urls(tag_url: str, last_page: int) -> Iterable[str]:
    normalized = tag_url if tag_url.endswith("/") else f"{tag_url}/"
    yield normalized
    for page in range(2, last_page + 1):
        yield f"{normalized}page/{page}/"
