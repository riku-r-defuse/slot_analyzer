from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.config import CONFIG_DIR
from slot_analyzer.minrepo_match import machine_names_match, normalize_machine_name_for_match
from slot_analyzer.setting_score import theoretical_combined

JUGGLER_RE = re.compile(r"ジャグラー|ジャグ")
PRESETS_PATH = CONFIG_DIR / "machines" / "theoretical_presets.yaml"


@dataclass(frozen=True)
class PtownMachineRef:
    machine_name: str
    cd_kisyu: str
    bai: float


@dataclass(frozen=True)
class M05TokuMeta:
    toku_max: int | None
    sample_count: int | None
    sample_ratio: float | None


def infer_machine_type(machine_name: str) -> str:
    if JUGGLER_RE.search(machine_name):
        return "bb_rb"
    return "at"


def infer_indicators(machine_type: str) -> list[str]:
    if machine_type == "bb_rb":
        return ["combined_prob", "bb_prob", "reg_prob"]
    return ["toku_ratio", "combined_prob", "reg_prob"]


def pick_best_ptown_match(
    omega_name: str,
    candidates: list[PtownMachineRef],
) -> PtownMachineRef | None:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    target = normalize_machine_name_for_match(omega_name)
    scored: list[tuple[int, int, int, PtownMachineRef]] = []
    for candidate in candidates:
        normalized = normalize_machine_name_for_match(candidate.machine_name)
        exact = int(normalized == target)
        substring = int(normalized in target or target in normalized)
        length = len(normalized)
        scored.append((exact, substring, length, candidate))
    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return scored[0][3]


def extract_m05_toku_meta(payload: dict[str, Any]) -> M05TokuMeta:
    for table in payload.get("Dai", []):
        for offset in range(8):
            day = table.get(f"D{offset}") or {}
            toku = day.get("toku0") or {}
            toku_max = toku.get("max")
            if toku_max in (None, "", 0):
                continue
            return M05TokuMeta(
                toku_max=int(toku_max),
                sample_count=int(toku["count"]) if toku.get("count") not in (None, "") else None,
                sample_ratio=float(toku["ratio"]) if toku.get("ratio") not in (None, "") else None,
            )
    return M05TokuMeta(toku_max=None, sample_count=None, sample_ratio=None)


def _load_presets(path: Path | None = None) -> dict[str, Any]:
    preset_path = path or PRESETS_PATH
    if not preset_path.exists():
        return {}
    with preset_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _normalize_theoretical(raw: dict[Any, Any]) -> dict[int, dict[str, float]]:
    theoretical: dict[int, dict[str, float]] = {}
    for setting, values in (raw or {}).items():
        if not isinstance(values, dict):
            continue
        theoretical[int(setting)] = {str(k): float(v) for k, v in values.items()}
    return theoretical


def _match_preset(
    machine_name: str,
    presets: list[dict[str, Any]],
) -> dict[str, Any] | None:
    normalized = normalize_machine_name_for_match(machine_name)
    for preset in presets:
        for pattern in preset.get("patterns", []):
            pattern_norm = normalize_machine_name_for_match(str(pattern))
            if pattern_norm and (pattern_norm in normalized or normalized in pattern_norm):
                return preset
    return None


def _merge_setting_values(
    target: dict[int, dict[str, float]],
    source: dict[int, dict[str, float]],
    *,
    overwrite: bool = False,
    preserve_s1_toku_max: bool = False,
) -> None:
    for setting, values in source.items():
        bucket = target.setdefault(setting, {})
        for key, value in values.items():
            if preserve_s1_toku_max and setting == 1 and key == "toku_max" and bucket.get("toku_max"):
                continue
            if overwrite or key not in bucket:
                bucket[key] = value


def _ensure_combined(values: dict[str, float]) -> None:
    if "combined" in values:
        return
    bb = values.get("bb")
    reg = values.get("reg")
    if bb is not None and reg is not None:
        values["combined"] = round(theoretical_combined(bb, reg), 1)


def _derive_setting6_toku(
    *,
    setting1: dict[str, float],
    setting6: dict[str, float],
    default_ratio: float,
) -> None:
    if "toku_max" in setting6:
        return
    s1_toku = setting1.get("toku_max")
    if s1_toku is None:
        return

    s1_combined = setting1.get("combined")
    s6_combined = setting6.get("combined")
    if s1_combined and s6_combined and s1_combined > 0:
        ratio = s6_combined / s1_combined
    else:
        ratio = default_ratio
    setting6["toku_max"] = round(s1_toku * ratio)


def enrich_theoretical_values(
    payload: dict[str, Any],
    *,
    presets: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """設定1/6の理論値を補完し、theory スコアが使える形に整える。"""
    preset_data = presets if presets is not None else _load_presets()
    name = str(payload.get("name", ""))
    machine_type = str(payload.get("machine_type") or infer_machine_type(name))
    theoretical = _normalize_theoretical(payload.get("theoretical"))

    preset_key = "juggler_presets" if machine_type == "bb_rb" else "at_presets"
    matched = _match_preset(name, preset_data.get(preset_key, []))
    if matched is not None:
        if not payload.get("machine_type"):
            payload["machine_type"] = matched.get("machine_type", machine_type)
        _merge_setting_values(
            theoretical,
            _normalize_theoretical(matched.get("theoretical")),
            overwrite=True,
            preserve_s1_toku_max=True,
        )

    for values in theoretical.values():
        _ensure_combined(values)

    if machine_type == "bb_rb":
        for setting in (1, 6):
            values = theoretical.setdefault(setting, {})
            _ensure_combined(values)
    else:
        setting1 = theoretical.setdefault(1, {})
        setting6 = theoretical.setdefault(6, {})
        s1_combined = setting1.get("combined")
        s6_combined = setting6.get("combined")
        if setting1.get("toku_max") and s1_combined and s6_combined and s1_combined > 0:
            setting6["toku_max"] = round(setting1["toku_max"] * (s6_combined / s1_combined))
        elif setting1.get("toku_max") and "toku_max" not in setting6:
            default_ratio = float(preset_data.get("at_setting6_toku_ratio_default", 0.769))
            setting6["toku_max"] = round(setting1["toku_max"] * default_ratio)

    payload["theoretical"] = {
        setting: dict(sorted(values.items()))
        for setting, values in sorted(theoretical.items())
    }
    if not payload.get("indicators"):
        payload["indicators"] = infer_indicators(machine_type)
    if not payload.get("machine_type"):
        payload["machine_type"] = machine_type
    return payload


def build_minimal_spec_payload(
    *,
    cd_kisyu: str,
    name: str,
    toku_meta: M05TokuMeta,
    machine_type: str | None = None,
) -> dict[str, Any]:
    resolved_type = machine_type or infer_machine_type(name)
    theoretical: dict[int, dict[str, float]] = {}
    if toku_meta.toku_max:
        theoretical[1] = {"toku_max": float(toku_meta.toku_max)}
    payload = {
        "cd_kisyu": cd_kisyu,
        "name": name,
        "machine_type": resolved_type,
        "indicators": infer_indicators(resolved_type),
        "min_games": 2000,
        "theoretical": theoretical,
    }
    return enrich_theoretical_values(payload)


def find_ptown_candidates(
    omega_name: str,
    ptown_models: list[PtownMachineRef],
) -> list[PtownMachineRef]:
    return [model for model in ptown_models if machine_names_match(omega_name, model.machine_name)]
