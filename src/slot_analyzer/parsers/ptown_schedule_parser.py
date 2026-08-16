from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from bs4 import BeautifulSoup, Tag

SCHEDULE_DATE_RE = re.compile(
    r"^(?P<year>\d{4})/(?P<month>\d{2})/(?P<day>\d{2})"
    r"(?:\s+(?P<time_start>\d{2}:\d{2})〜(?P<time_end>\d{2}:\d{2}))?"
)
INFORMATION_DATE_RE = re.compile(r"^(\d{4})/(\d{2})/(\d{2})$")
TOMORROW_PREFIX_RE = re.compile(r"^【明日】\s*")


@dataclass(frozen=True)
class PtownVisitEvent:
    shop_key: str
    business_date: date
    event_title: str
    visitor_name: str | None
    visitor_key: str | None
    event_type: str
    time_range: str | None
    source: str
    is_pr: bool = False
    note: str = ""
    announced_date: date | None = None


def ptown_region_from_shop_url(shop_url: str) -> str:
    match = re.search(r"/shops/([^/]+)/\d+", shop_url)
    return match.group(1) if match else "kyoto"


def build_ptown_schedule_urls(*, shop_url: str, shop_id: int) -> dict[str, str]:
    region = ptown_region_from_shop_url(shop_url)
    base = f"https://p-town.dmm.com/shops/{region}/{shop_id}"
    return {
        "schedule": f"{base}/schedule",
        "informations": f"{base}/informations",
    }


def classify_event_type(title: str) -> str:
    if "アワード" in title or "加盟店調査" in title:
        return "award"
    if "取材" in title:
        return "syuzai"
    if "来店" in title:
        return "visitor"
    return "other"


def normalize_visitor_key(visitor_name: str | None) -> str | None:
    if not visitor_name:
        return None
    text = visitor_name.strip()
    replacements = {
        "スロパチステーション": "slo_station",
        "パチ譲なな": "pachijo_nana",
        "スロパチガール": "slo_girl",
        "限界突破DOME覚醒": "genkai_dome",
        "りむる": "rimuru",
        "PS応援女子": "ps_cheer",
    }
    for key, slug in replacements.items():
        if key in text:
            return slug
    slug = re.sub(r"[^\wぁ-んァ-ン一-龥]+", "_", text).strip("_").lower()
    return slug[:40] or None


def extract_visitor_name(title: str) -> str | None:
    text = TOMORROW_PREFIX_RE.sub("", title).strip()
    patterns = (
        r"^(.+?)来店取材$",
        r"^(.+?)実践来店$",
        r"^(.+?)実践収録来店$",
        r"^(.+?)来店$",
    )
    for pattern in patterns:
        match = re.match(pattern, text)
        if match:
            visitor = match.group(1).strip()
            return visitor or None
    if "来店" in text and len(text) <= 30:
        return text.replace("来店", "").strip() or None
    return None


def build_event_tags(event: PtownVisitEvent) -> list[str]:
    tags = ["ptown_visit", f"event_type:{event.event_type}"]
    if event.visitor_key:
        tags.append(f"visitor:{event.visitor_key}")
    if event.event_type == "award":
        tags.append("ptown_award")
    if event.event_type == "syuzai":
        tags.append("ptown_syuzai")
    return tags


def _parse_schedule_date(text: str) -> tuple[date | None, str | None]:
    match = SCHEDULE_DATE_RE.match(text.strip())
    if match is None:
        return None, None
    business_date = date(
        int(match.group("year")),
        int(match.group("month")),
        int(match.group("day")),
    )
    time_range = None
    if match.group("time_start") and match.group("time_end"):
        time_range = f"{match.group('time_start')}〜{match.group('time_end')}"
    return business_date, time_range


def parse_schedule_html(
    html: str,
    *,
    shop_key: str,
) -> list[PtownVisitEvent]:
    soup = BeautifulSoup(html, "html.parser")
    events: list[PtownVisitEvent] = []
    for unit in soup.select("ul.list-units.-wrap li.unit"):
        title_node = unit.select_one("p.title")
        lead_node = unit.select_one("p.lead")
        if title_node is None or lead_node is None:
            continue
        business_date, time_range = _parse_schedule_date(title_node.get_text(strip=True))
        if business_date is None:
            continue
        event_title = lead_node.get_text(strip=True)
        if not event_title:
            continue
        note_node = unit.select_one("p.baloon")
        note = note_node.get_text(strip=True) if note_node else ""
        is_pr = unit.select_one("p.pr") is not None
        visitor_name = extract_visitor_name(event_title)
        events.append(
            PtownVisitEvent(
                shop_key=shop_key,
                business_date=business_date,
                event_title=event_title,
                visitor_name=visitor_name,
                visitor_key=normalize_visitor_key(visitor_name or event_title),
                event_type=classify_event_type(event_title),
                time_range=time_range,
                source="ptown_schedule",
                is_pr=is_pr,
                note=note,
            )
        )
    return events


def parse_informations_html(
    html: str,
    *,
    shop_key: str,
) -> list[PtownVisitEvent]:
    soup = BeautifulSoup(html, "html.parser")
    events: list[PtownVisitEvent] = []
    for item in soup.select("ul.list-shopinformation li.item"):
        date_node = item.select_one("div.date")
        title_node = item.select_one("h3.title")
        if date_node is None or title_node is None:
            continue
        announced_match = INFORMATION_DATE_RE.match(date_node.get_text(strip=True))
        if announced_match is None:
            continue
        announced_date = date(
            int(announced_match.group(1)),
            int(announced_match.group(2)),
            int(announced_match.group(3)),
        )
        raw_title = title_node.get_text(strip=True)
        if not raw_title:
            continue
        if TOMORROW_PREFIX_RE.search(raw_title):
            business_date = announced_date + timedelta(days=1)
        else:
            business_date = announced_date
        visitor_name = extract_visitor_name(raw_title)
        event_title = TOMORROW_PREFIX_RE.sub("", raw_title).strip()
        events.append(
            PtownVisitEvent(
                shop_key=shop_key,
                business_date=business_date,
                event_title=event_title,
                visitor_name=visitor_name,
                visitor_key=normalize_visitor_key(visitor_name or event_title),
                event_type=classify_event_type(event_title),
                time_range=None,
                source="ptown_information",
                announced_date=announced_date,
            )
        )
    return events


def merge_visit_events(events: list[PtownVisitEvent]) -> list[PtownVisitEvent]:
    merged: dict[tuple[str, str, str], PtownVisitEvent] = {}
    for event in events:
        key = (event.shop_key, event.business_date.isoformat(), event.event_title)
        existing = merged.get(key)
        if existing is None:
            merged[key] = event
            continue
        if existing.source == "ptown_schedule":
            continue
        merged[key] = event
    return sorted(
        merged.values(),
        key=lambda item: (item.business_date.isoformat(), item.event_title),
    )
