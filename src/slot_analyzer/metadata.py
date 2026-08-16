from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.config import CONFIG_DIR


@dataclass(frozen=True)
class EventTag:
    shop_key: str
    date: str
    tag: str
    note: str = ""


@dataclass(frozen=True)
class IslandAssignment:
    shop_key: str
    island_id: str
    cd_dai: str
    note: str = ""


@dataclass(frozen=True)
class InstallDate:
    shop_key: str
    cd_dai: str
    install_date: str
    note: str = ""


@dataclass(frozen=True)
class BirthdayDefinition:
    id: str
    character: str
    month_day: str
    cd_kisyu: tuple[str, ...]
    machine_keywords: tuple[str, ...]
    tags: tuple[str, ...]
    note: str
    shop_key: str = "super_dome_shinhorikawa"


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def load_event_tags(path: Path | None = None) -> list[EventTag]:
    payload = _load_yaml(path or CONFIG_DIR / "events.yaml")
    tags: list[EventTag] = []
    for item in payload.get("events") or []:
        shop_key = str(item.get("shop_key", "super_dome_shinhorikawa"))
        business_date = str(item["date"])
        note = str(item.get("note", ""))
        for tag in item.get("tags") or []:
            tags.append(EventTag(shop_key=shop_key, date=business_date, tag=str(tag), note=note))
    return tags


def load_birthday_definitions(path: Path | None = None) -> list[BirthdayDefinition]:
    payload = _load_yaml(path or CONFIG_DIR / "birthdays.yaml")
    definitions: list[BirthdayDefinition] = []
    for item in payload.get("birthdays") or []:
        birthday_id = str(item.get("id", "")).strip()
        month_day = str(item.get("month_day", "")).strip()
        if not birthday_id or not month_day:
            continue
        definitions.append(
            BirthdayDefinition(
                id=birthday_id,
                character=str(item.get("character", "")),
                month_day=month_day,
                cd_kisyu=tuple(str(value) for value in item.get("cd_kisyu") or ()),
                machine_keywords=tuple(str(value) for value in item.get("machine_keywords") or ()),
                tags=tuple(str(value) for value in item.get("tags") or ()),
                note=str(item.get("note", "")),
                shop_key=str(item.get("shop_key", "super_dome_shinhorikawa")),
            )
        )
    return definitions


def load_island_assignments(path: Path | None = None) -> list[IslandAssignment]:
    payload = _load_yaml(path or CONFIG_DIR / "islands.yaml")
    assignments: list[IslandAssignment] = []
    for shop_key, shop_payload in (payload.get("shops") or {}).items():
        for island_id, island_payload in (shop_payload.get("islands") or {}).items():
            note = str(island_payload.get("note", ""))
            for cd_dai in island_payload.get("cd_dai") or []:
                assignments.append(
                    IslandAssignment(
                        shop_key=str(shop_key),
                        island_id=str(island_id),
                        cd_dai=str(cd_dai),
                        note=note,
                    )
                )
    return assignments


def load_install_dates(path: Path | None = None) -> list[InstallDate]:
    payload = _load_yaml(path or CONFIG_DIR / "install_dates.yaml")
    records: list[InstallDate] = []
    for shop_key, shop_payload in (payload.get("shops") or {}).items():
        for item in shop_payload.get("machines") or []:
            records.append(
                InstallDate(
                    shop_key=str(shop_key),
                    cd_dai=str(item["cd_dai"]),
                    install_date=str(item["install_date"]),
                    note=str(item.get("note", "")),
                )
            )
    return records
