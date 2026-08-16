# -*- coding: utf-8 -*-
"""X（旧Twitter）投稿から来店・取材イベントを抽出する（API不要・無料）。"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from slot_analyzer.parsers.ptown_schedule_parser import (
    PtownVisitEvent,
    classify_event_type,
    extract_visitor_name,
    normalize_visitor_key,
)

JST = ZoneInfo("Asia/Tokyo")

CIRCLED_DIGITS = str.maketrans(
    {
        "⓪": "0",
        "①": "1",
        "②": "2",
        "③": "3",
        "④": "4",
        "⑤": "5",
        "⑥": "6",
        "⑦": "7",
        "⑧": "8",
        "⑨": "9",
        "０": "0",
        "１": "1",
        "２": "2",
        "３": "3",
        "４": "4",
        "５": "5",
        "６": "6",
        "７": "7",
        "８": "8",
        "９": "9",
    }
)

FULL_TEXT_RE = re.compile(r'full_text:"((?:\\.|[^"\\])*)"')
CREATED_MS_RE = re.compile(r"created_at_ms:(\d{13})")

# 来店告知として残す（定型の「ご来店お待ち」だけでは除外）
VISIT_SIGNAL_RE = re.compile(
    r"(来店中|来店日|来店取材|来店♥️|来店‼️|さん来店|応援女子.{0,12}来店|"
    r"イメージガール.{0,20}来店|(?<!ご)来店(?!をお待ち)(?!を心より))"
)

MONTH_DAY_RE = re.compile(r"(?:本日)?(\d{1,2})月(\d{1,2})日")
TODAY_DAY_RE = re.compile(r"本日(\d{1,2})日")
TOMORROW_DAY_RE = re.compile(r"明日(\d{1,2})日")
BARE_DAY_RE = re.compile(r"(?:^|\n)\D{0,12}(\d{1,2})日")


def normalize_digits(text: str) -> str:
    return text.translate(CIRCLED_DIGITS)


def decode_tweet_body(raw: str) -> str:
    text = raw.replace("\\n", "\n").replace("\\/", "/").replace('\\"', '"')
    text = text.replace("\\u0026", "&")
    return text.strip()


def extract_raw_tweets(html: str) -> list[tuple[date | None, str]]:
    """x.com プロフィールHTMLから (投稿日JST, 本文) を取り出す。"""
    out: list[tuple[date | None, str]] = []
    seen: set[str] = set()
    for match in FULL_TEXT_RE.finditer(html):
        text = decode_tweet_body(match.group(1))
        if not text or text in seen:
            continue
        seen.add(text)
        window = html[max(0, match.start() - 900) : match.start()]
        ms_match = CREATED_MS_RE.search(window)
        announced: date | None = None
        if ms_match:
            announced = datetime.fromtimestamp(
                int(ms_match.group(1)) / 1000, tz=JST
            ).date()
        out.append((announced, text))
    return out


def is_visit_announcement(text: str) -> bool:
    if not VISIT_SIGNAL_RE.search(text):
        return False
    # 新台告知のみ（来店定型だけ）は除外
    if "新台" in text and not re.search(
        r"(来店中|来店日|来店取材|さん来店|応援女子)", text
    ):
        return False
    return True


def parse_business_date(text: str, *, announced: date | None) -> date | None:
    """投稿本文の日付表記から営業日を推定。"""
    norm = normalize_digits(text)
    header = norm.split("\n", 1)[0][:40]
    base = announced

    if "明日" in norm[:40]:
        m = TOMORROW_DAY_RE.search(norm[:40])
        if announced is None:
            # 投稿日が取れない「明日」は誤日付になりやすいので捨てる
            return None
        candidate = announced + timedelta(days=1)
        if m is None or int(m.group(1)) == candidate.day:
            return candidate
        day = int(m.group(1))
        try:
            return date(announced.year, announced.month, day)
        except ValueError:
            return candidate

    m = MONTH_DAY_RE.search(norm[:50])
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        year = (announced or date.today()).year
        if announced and month == 12 and announced.month == 1:
            year = announced.year - 1
        elif announced and month == 1 and announced.month == 12:
            year = announced.year + 1
        try:
            return date(year, month, day)
        except ValueError:
            return None

    if base is None:
        return None

    m = TODAY_DAY_RE.search(norm[:40])
    if m:
        day = int(m.group(1))
        try:
            return date(base.year, base.month, day)
        except ValueError:
            return None

    if "本日" in norm[:20]:
        return announced

    # 「３日」「ＢＤ３７」系: 先頭付近の ○日 のみ
    if re.search(r"(来店取材|来店中|来店日|さん来店)", norm):
        m = BARE_DAY_RE.search(norm[:30])
        if m:
            day = int(m.group(1))
            try:
                return date(base.year, base.month, day)
            except ValueError:
                return None

    return announced


def _clean_visitor_name(name: str) -> str | None:
    text = re.sub(r"[💖♥️✨💙🌈🐯\s#]+", "", name)
    text = re.sub(r"ＢＤ\d+", "", text)
    text = text.strip("　・/-")
    if not text or text in {"本日", "明日", "イメージガール", "超"}:
        return None
    if re.fullmatch(r"[\W_🐯🔥✅⚠️😀😁🎊🤖🕗]+", text):
        return None
    return text[:40]


def extract_visitor_from_tweet(text: str) -> str | None:
    norm = normalize_digits(text)
    if "応援女子" in norm:
        return "PS応援女子"

    m = re.search(
        r"([一-龥ぁ-んァ-ンー・A-Za-z0-9]{2,20}?)"
        r"(?:さん)?"
        r"(?:[\s💖♥️✨💙]*)"
        r"(?:来店中|来店日|来店)",
        norm,
    )
    if m:
        cleaned = _clean_visitor_name(m.group(1))
        if cleaned:
            return cleaned

    m = re.search(
        r"([一-龥ぁ-んァ-ンー・A-Za-z0-9『』]{2,30}?)\s*(?:🐯)?\s*来店取材",
        norm,
    )
    if m:
        cleaned = _clean_visitor_name(m.group(1))
        if cleaned:
            return cleaned

    lines = [ln.strip() for ln in norm.splitlines() if ln.strip()]
    for i, line in enumerate(lines):
        if "来店取材" not in line:
            continue
        for prev in reversed(lines[:i]):
            if "ＢＤ" in prev or re.fullmatch(r"[\d日月🌈✨]+", normalize_digits(prev)):
                continue
            cleaned = _clean_visitor_name(prev)
            if cleaned:
                return cleaned
        break

    for line in lines[:6]:
        if "来店" in line and len(line) <= 40:
            visitor = extract_visitor_name(re.sub(r"[💖♥️✨💙🌈🐯]", "", line))
            cleaned = _clean_visitor_name(visitor) if visitor else None
            if cleaned:
                return cleaned

    mentions = re.findall(r"@([A-Za-z0-9_]+)", norm)
    if mentions:
        return mentions[0]
    return None


def build_event_title(text: str, visitor: str | None) -> str:
    norm = normalize_digits(text)
    for line in norm.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.search(r"(来店|取材|応援女子)", line):
            cleaned = re.sub(r"https://\S+", "", line).strip()
            return cleaned[:60]
    if visitor:
        return f"{visitor}来店"
    return re.sub(r"\s+", " ", norm.splitlines()[0])[:60]


def parse_tweet_to_event(
    *,
    shop_key: str,
    text: str,
    announced: date | None,
) -> PtownVisitEvent | None:
    if not is_visit_announcement(text):
        return None
    business_date = parse_business_date(text, announced=announced)
    if business_date is None:
        return None
    visitor = extract_visitor_from_tweet(text)
    title = build_event_title(text, visitor)
    event_type = classify_event_type(title if "取材" in text or "取材" in title else f"{title}")
    if "取材" in text:
        event_type = "syuzai"
    elif event_type == "other" and "来店" in text:
        event_type = "visitor"
    return PtownVisitEvent(
        shop_key=shop_key,
        business_date=business_date,
        event_title=title,
        visitor_name=visitor,
        visitor_key=normalize_visitor_key(visitor or title),
        event_type=event_type,
        time_range=None,
        source="twitter",
        announced_date=announced,
        note="x_public_timeline",
    )


def parse_x_profile_html(html: str, *, shop_key: str) -> list[PtownVisitEvent]:
    events: list[PtownVisitEvent] = []
    for announced, text in extract_raw_tweets(html):
        event = parse_tweet_to_event(
            shop_key=shop_key, text=text, announced=announced
        )
        if event is not None:
            events.append(event)
    # 同一日・同一タイトルを畳む
    merged: dict[tuple[str, str], PtownVisitEvent] = {}
    for event in events:
        key = (event.business_date.isoformat(), event.event_title)
        merged[key] = event
    return sorted(
        merged.values(),
        key=lambda e: (e.business_date.isoformat(), e.event_title),
    )
