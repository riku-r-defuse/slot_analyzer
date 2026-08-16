from __future__ import annotations

import re
import unicodedata

from slot_analyzer.parsers.minrepo_parser import RATING_SYMBOLS

_MACHINE_PREFIX_RE = re.compile(
    r"^(?:スマスロ|パチスロ|A-SLOT\+|LB|L)\s*",
    re.IGNORECASE,
)
_RATING_PRIORITY = {"◎": 0, "☆": 1, "◯": 2, "▲": 3}


def normalize_machine_name_for_match(name: str) -> str:
    text = unicodedata.normalize("NFKC", name.strip())
    text = _MACHINE_PREFIX_RE.sub("", text)
    for character in (" ", "　", "・", "-", "－", "!", "！"):
        text = text.replace(character, "")
    return text.casefold()


def machine_names_match(ptown_name: str, highlight_name: str) -> bool:
    if not ptown_name or not highlight_name:
        return False
    if highlight_name in ptown_name or ptown_name in highlight_name:
        return True
    normalized_ptown = normalize_machine_name_for_match(ptown_name)
    normalized_highlight = normalize_machine_name_for_match(highlight_name)
    if not normalized_ptown or not normalized_highlight:
        return False
    return (
        normalized_ptown in normalized_highlight
        or normalized_highlight in normalized_ptown
    )


def find_minrepo_rating(
    machine_name: str,
    highlights: list[tuple[str, str]],
) -> str | None:
    matches = [
        (rating, highlight_name)
        for rating, highlight_name in highlights
        if machine_names_match(machine_name, highlight_name)
    ]
    if not matches:
        return None
    matches.sort(key=lambda item: _RATING_PRIORITY.get(item[0], 99))
    return matches[0][0]


def rating_sort_key(rating: str) -> int:
    if rating in RATING_SYMBOLS:
        return RATING_SYMBOLS.index(rating)
    if rating == "なし":
        return len(RATING_SYMBOLS)
    return len(RATING_SYMBOLS) + 1
