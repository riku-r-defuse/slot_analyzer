# -*- coding: utf-8 -*-
from __future__ import annotations

from datetime import date

from slot_analyzer.parsers.twitter_visit_parser import (
    is_visit_announcement,
    parse_business_date,
    parse_tweet_to_event,
    parse_x_profile_html,
)


def test_skip_newmachine_only_greeting() -> None:
    text = (
        "✨本日４日(火)✨\n\n🆕新台入替🆕\nご来店お待ちしております✨\n#新台入替"
    )
    assert not is_visit_announcement(text)


def test_parse_cheer_visit() -> None:
    text = (
        "✨７月３０日(木)✨\n\n💙ＰＳ応援女子・青組来店中‼️\n@ohen_joshi\n"
        "皆様のご来店を心よりお待ちしております‼️"
    )
    event = parse_tweet_to_event(
        shop_key="big_dipper_kyoto_ekimae",
        text=text,
        announced=date(2026, 7, 30),
    )
    assert event is not None
    assert event.business_date == date(2026, 7, 30)
    assert event.visitor_name == "PS応援女子"
    assert event.event_type == "visitor"
    assert event.source == "twitter"


def test_parse_tomorrow_guest() -> None:
    text = (
        "🌈明日②⑦日(月)🌈\n✨イメージガール✨\n♥️櫻木ゆきさん来店♥️\n@sakuragiyuki0"
    )
    event = parse_tweet_to_event(
        shop_key="big_dipper_kyoto_ekimae",
        text=text,
        announced=date(2026, 7, 26),
    )
    assert event is not None
    assert event.business_date == date(2026, 7, 27)
    assert event.visitor_name == "櫻木ゆき"


def test_parse_syuzai_day() -> None:
    text = (
        "🌈🌈３日🌈🌈\n🌈🌈ＢＤ３７ 🌈🌈\nタイガーハイパー『超』\n　🐯来店取材🐯"
    )
    event = parse_tweet_to_event(
        shop_key="big_dipper_kyoto_ekimae",
        text=text,
        announced=date(2026, 8, 3),
    )
    assert event is not None
    assert event.business_date == date(2026, 8, 3)
    assert event.event_type == "syuzai"
    assert event.visitor_name == "タイガーハイパー『超』"


def test_tomorrow_without_announced_skipped() -> None:
    text = "🌈明日②⑦日(月)🌈\n♥️櫻木ゆきさん来店♥️"
    assert (
        parse_tweet_to_event(
            shop_key="big_dipper_kyoto_ekimae",
            text=text,
            announced=None,
        )
        is None
    )


def test_parse_circled_month_day() -> None:
    text = "🌈🌈本日⑦月②⑦日🌈🌈\n💖櫻木ゆきさん💖来店中‼️\n@sakuragiyuki0"
    assert parse_business_date(text, announced=date(2026, 7, 27)) == date(2026, 7, 27)


def test_parse_x_profile_html_fixture() -> None:
    html = (
        'created_at_ms:1785149426000,full_text:'
        '"🌈明日②⑦日(月)🌈\\n♥️櫻木ゆきさん来店♥️\\n@sakuragiyuki0"'
    )
    events = parse_x_profile_html(html, shop_key="big_dipper_kyoto_ekimae")
    assert len(events) == 1
    assert events[0].visitor_name == "櫻木ゆき"
