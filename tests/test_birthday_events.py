from __future__ import annotations

from datetime import date

from slot_analyzer.birthday_events import (
    build_birthday_tags,
    date_matches_month_day,
    find_birthday_matches,
)
from slot_analyzer.metadata import BirthdayDefinition


def _valvrave_definition() -> BirthdayDefinition:
    return BirthdayDefinition(
        id="valvrave_lieselotte",
        character="リーゼロッテ・W・ドルシア",
        month_day="07-11",
        cd_kisyu=("99120336",),
        machine_keywords=("革命機", "ヴァルヴレイヴ", "VVV"),
        tags=("character_birthday", "valvrave"),
        note="リーゼロッテ誕生日",
    )


def test_date_matches_month_day() -> None:
    assert date_matches_month_day(date(2026, 7, 11), "07-11") is True
    assert date_matches_month_day(date(2026, 7, 10), "07-11") is False


def test_find_birthday_match_for_vvv2() -> None:
    matches = find_birthday_matches(
        business_date="2026-07-11",
        machine_name="L革命機ｳﾞｧﾙｳﾞﾚｲｳﾞ2",
        cd_kisyu="99120336",
        definitions=[_valvrave_definition()],
    )
    assert len(matches) == 1
    assert matches[0].id == "valvrave_lieselotte"


def test_find_birthday_no_match_other_machine() -> None:
    matches = find_birthday_matches(
        business_date="2026-07-11",
        machine_name="L北斗 転生の章2",
        cd_kisyu="99120343",
        definitions=[_valvrave_definition()],
    )
    assert matches == []


def test_build_birthday_tags() -> None:
    tags = build_birthday_tags(_valvrave_definition())
    assert "birthday:valvrave_lieselotte" in tags
    assert "character_birthday" in tags


def test_load_birthday_definitions_count() -> None:
    from slot_analyzer.metadata import load_birthday_definitions

    definitions = load_birthday_definitions()
    assert len(definitions) >= 20


def test_tokyo_ghoul_kaneki_match() -> None:
    from slot_analyzer.metadata import load_birthday_definitions

    matches = find_birthday_matches(
        business_date="2026-12-20",
        machine_name="L東京喰種",
        cd_kisyu="99120279",
        definitions=load_birthday_definitions(),
    )
    assert any(match.id == "tokyo_ghoul_kaneki" for match in matches)
