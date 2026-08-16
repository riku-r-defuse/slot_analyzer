from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

DEFAULT_RULES_PATH = (
    Path(__file__).resolve().parents[2] / "config" / "hyena_rules.yaml"
)
DEFAULT_COOLDOWN_MINUTES = 30


@lru_cache(maxsize=1)
def load_hyena_rules(path: str | None = None) -> dict[str, Any]:
    rules_path = Path(path) if path else DEFAULT_RULES_PATH
    with rules_path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return raw


def clear_hyena_rules_cache() -> None:
    load_hyena_rules.cache_clear()


def cooldown_minutes(rules: dict[str, Any] | None = None) -> int:
    cfg = rules or load_hyena_rules()
    meta = cfg.get("meta") or {}
    poll = meta.get("poll") or {}
    value = poll.get("cooldown_minutes", meta.get("cooldown_minutes"))
    if value is None:
        return DEFAULT_COOLDOWN_MINUTES
    return max(1, int(value))


def machine_keys(rules: dict[str, Any] | None = None) -> list[str]:
    cfg = rules or load_hyena_rules()
    return sorted((cfg.get("machines") or {}).keys())


def get_machine_cfg(
    machine_key: str,
    *,
    rules: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    cfg = rules or load_hyena_rules()
    machine = (cfg.get("machines") or {}).get(machine_key)
    return machine if isinstance(machine, dict) else None
