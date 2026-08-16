from __future__ import annotations

from pathlib import Path

from slot_analyzer.parsers.ptown_schedule_parser import (
    build_event_tags,
    extract_visitor_name,
    merge_visit_events,
    parse_informations_html,
    parse_schedule_html,
)

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "_probe_detail"


def test_parse_schedule_html() -> None:
    html = (FIXTURE_DIR / "ptown_schedule.html").read_text(encoding="utf-8")
    events = parse_schedule_html(html, shop_key="super_dome_shinhorikawa")
    assert len(events) >= 5
    titles = {event.event_title for event in events}
    assert "限界突破DOME覚醒取材" in titles
    assert "スロパチステーション来店取材" in titles
    station = next(event for event in events if "スロパチステーション" in event.event_title)
    assert station.visitor_name == "スロパチステーション"
    assert station.visitor_key == "slo_station"
    assert station.business_date.isoformat() == "2026-07-25"


def test_parse_informations_html_tomorrow() -> None:
    html = (FIXTURE_DIR / "ptown_informations.html").read_text(encoding="utf-8")
    events = parse_informations_html(html, shop_key="super_dome_shinhorikawa")
    rimuru = next(event for event in events if "りむる" in event.event_title)
    assert rimuru.announced_date is not None
    assert rimuru.announced_date.isoformat() == "2026-07-10"
    assert rimuru.business_date.isoformat() == "2026-07-11"
    assert rimuru.visitor_name == "りむるさん"


def test_build_event_tags() -> None:
    html = (FIXTURE_DIR / "ptown_schedule.html").read_text(encoding="utf-8")
    event = next(
        event
        for event in parse_schedule_html(html, shop_key="super_dome_shinhorikawa")
        if event.event_title == "スロパチステーション来店取材"
    )
    tags = build_event_tags(event)
    assert "ptown_visit" in tags
    assert "visitor:slo_station" in tags
    assert "event_type:syuzai" in tags


def test_merge_visit_events_prefers_schedule() -> None:
    html_schedule = (FIXTURE_DIR / "ptown_schedule.html").read_text(encoding="utf-8")
    schedule_events = parse_schedule_html(html_schedule, shop_key="shop")
    merged = merge_visit_events(schedule_events)
    assert len(merged) == len(schedule_events)


def test_extract_visitor_name() -> None:
    assert extract_visitor_name("スロパチステーション来店取材") == "スロパチステーション"
    assert extract_visitor_name("【明日】パチ譲ななさん実践来店") == "パチ譲ななさん"
