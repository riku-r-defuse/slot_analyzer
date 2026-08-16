from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.config import CONFIG_DIR
from slot_analyzer.minrepo_match import machine_names_match


PAPIMO_MAP_PATH = CONFIG_DIR / "papimo_kisyu_map.yaml"


@dataclass(frozen=True)
class MachineSpec:
    cd_kisyu: str
    name: str
    machine_type: str
    indicators: tuple[str, ...]
    min_games: int
    theoretical: dict[int, dict[str, float]]


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def load_machine_specs(config_dir: Path | None = None) -> dict[str, MachineSpec]:
    root = config_dir or (CONFIG_DIR / "machines")
    specs: dict[str, MachineSpec] = {}
    if not root.exists():
        return specs

    for path in sorted(root.glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        payload = _load_yaml(path)
        cd_kisyu = str(payload.get("cd_kisyu", "")).strip()
        if not cd_kisyu:
            continue
        theoretical_raw = payload.get("theoretical") or {}
        theoretical: dict[int, dict[str, float]] = {}
        for setting, values in theoretical_raw.items():
            theoretical[int(setting)] = {str(k): float(v) for k, v in values.items()}
        specs[cd_kisyu] = MachineSpec(
            cd_kisyu=cd_kisyu,
            name=str(payload.get("name", "")),
            machine_type=str(payload.get("machine_type", "unknown")),
            indicators=tuple(str(v) for v in payload.get("indicators") or ()),
            min_games=int(payload.get("min_games", 2000)),
            theoretical=theoretical,
        )
    return specs


def find_spec_by_machine_name(
    machine_name: str,
    specs: dict[str, MachineSpec] | None = None,
) -> MachineSpec | None:
    catalog = specs if specs is not None else load_machine_specs()
    for spec in catalog.values():
        if machine_names_match(machine_name, spec.name):
            return spec
    return None


def load_papimo_kisyu_map(config_path: Path | None = None) -> dict[str, str]:
    path = config_path or PAPIMO_MAP_PATH
    if not path.exists():
        return {}
    payload = _load_yaml(path)
    raw = payload.get("papimo_cd_kisyu_to_pscube_cd_kisyu") or {}
    return {str(papimo_id): str(pscube_id) for papimo_id, pscube_id in raw.items()}


def find_spec_by_papimo_cd_kisyu(
    papimo_cd_kisyu: str,
    specs: dict[str, MachineSpec] | None = None,
    papimo_map: dict[str, str] | None = None,
) -> MachineSpec | None:
    catalog = specs if specs is not None else load_machine_specs()
    papimo_id = str(papimo_cd_kisyu)
    if papimo_id in catalog:
        return catalog[papimo_id]
    mapping = papimo_map if papimo_map is not None else load_papimo_kisyu_map()
    pscube_id = mapping.get(papimo_id)
    if pscube_id and pscube_id in catalog:
        return catalog[pscube_id]
    return None


def find_spec_for_record(
    *,
    machine_name: str,
    papimo_cd_kisyu: str | None = None,
    specs: dict[str, MachineSpec] | None = None,
    papimo_map: dict[str, str] | None = None,
) -> MachineSpec | None:
    if papimo_cd_kisyu:
        spec = find_spec_by_papimo_cd_kisyu(
            papimo_cd_kisyu,
            specs=specs,
            papimo_map=papimo_map,
        )
        if spec is not None:
            return spec
    return find_spec_by_machine_name(machine_name, specs=specs)


def resolve_toku_max(spec: MachineSpec | None, *, setting: int = 6) -> int | None:
    if spec is None:
        return None
    value = spec.theoretical.get(setting, {}).get("toku_max")
    if value is None:
        return None
    return int(value)


def resolve_toku_max_for_ratio(spec: MachineSpec | None) -> int | None:
    """ぱちタウン m05 の toku0.max（設定1基準）を優先して返す。"""
    if spec is None:
        return None
    for setting in (1, 6):
        value = resolve_toku_max(spec, setting=setting)
        if value is not None:
            return value
    return None
