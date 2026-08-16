from __future__ import annotations

import re
from datetime import date

from slot_analyzer.metadata import BirthdayDefinition

MONTH_DAY_RE = re.compile(r"^(?P<month>\d{2})-(?P<day>\d{2})$")


def parse_month_day(value: str) -> tuple[int, int]:
    match = MONTH_DAY_RE.match(value.strip())
    if match is None:
        raise ValueError(f"Invalid month_day format: {value}")
    return int(match.group("month")), int(match.group("day"))


def date_matches_month_day(business_date: date | str, month_day: str) -> bool:
    if isinstance(business_date, str):
        business_date = date.fromisoformat(business_date)
    month, day = parse_month_day(month_day)
    return business_date.month == month and business_date.day == day


def machine_matches_definition(
    *,
    machine_name: str,
    cd_kisyu: str,
    definition: BirthdayDefinition,
) -> bool:
    if definition.cd_kisyu and cd_kisyu not in definition.cd_kisyu:
        return False
    if definition.machine_keywords:
        return any(keyword in machine_name for keyword in definition.machine_keywords)
    return bool(definition.cd_kisyu)


def find_birthday_matches(
    *,
    business_date: date | str,
    machine_name: str,
    cd_kisyu: str,
    definitions: list[BirthdayDefinition],
) -> list[BirthdayDefinition]:
    if isinstance(business_date, str):
        business_date = date.fromisoformat(business_date)
    return [
        definition
        for definition in definitions
        if date_matches_month_day(business_date, definition.month_day)
        and machine_matches_definition(
            machine_name=machine_name,
            cd_kisyu=cd_kisyu,
            definition=definition,
        )
    ]


def build_birthday_tags(definition: BirthdayDefinition) -> list[str]:
    tags = ["character_birthday", f"birthday:{definition.id}", *definition.tags]
    return list(dict.fromkeys(tags))


def birthday_label(definitions: list[BirthdayDefinition]) -> str | None:
    if not definitions:
        return None
    return " | ".join(definition.note or definition.character for definition in definitions)
