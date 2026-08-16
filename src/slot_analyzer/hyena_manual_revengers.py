"""東リベ手入力: 周期pt / リベンジ / サブ液晶."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from slot_analyzer.hyena_eval import HyenaHit, MachineContext, _build_hit, _when_matches
from slot_analyzer.hyena_manual import ManualInput

REVENGE_CONTEXTS = frozenset({"kakenuke", "tenjou", "revenge_ch", "normal"})
CYCLE_EXITS = frozenset({"at", "rb", "reset"})
SUB_LCD_KEYS = frozenset(
    {
        "itigo_red",
        "kisaki_purple",
        "kisaki_blue",
        "maiki_red",
        "draken_red",
        "budou_red",
        "chidori_red",
        "mode_b_plus",
    }
)


def _manual_bool_ok(want: bool, got: bool | None) -> bool:
    if got is None:
        return False
    return got == want


def _manual_fields_match(fields: dict[str, Any], manual: ManualInput) -> bool:
    if "cycle_pt_gte" in fields:
        if manual.cycle_pt is None or manual.cycle_pt < int(fields["cycle_pt_gte"]):
            return False
    if "cycle_pt_lte" in fields:
        if manual.cycle_pt is None or manual.cycle_pt > int(fields["cycle_pt_lte"]):
            return False
    if "cycle_exit" in fields:
        if manual.cycle_exit != str(fields["cycle_exit"]):
            return False
    if "green_stage_change" in fields:
        if not _manual_bool_ok(bool(fields["green_stage_change"]), manual.green_stage_change):
            return False
    if "cycle_noise" in fields:
        if not _manual_bool_ok(bool(fields["cycle_noise"]), manual.cycle_noise):
            return False
    if "cycle_in_first" in fields:
        if not _manual_bool_ok(bool(fields["cycle_in_first"]), manual.cycle_in_first):
            return False
    if "revenge_context" in fields:
        if manual.revenge_context != str(fields["revenge_context"]):
            return False
    if "sub_lcd" in fields:
        if manual.sub_lcd != str(fields["sub_lcd"]):
            return False
    allowed = fields.get("sub_lcd_any") or []
    if allowed:
        if manual.sub_lcd is None or manual.sub_lcd not in {str(x) for x in allowed}:
            return False
    return True


def _has_any_revengers_manual(manual: ManualInput) -> bool:
    return any(
        [
            manual.cycle_pt is not None,
            manual.cycle_exit is not None,
            manual.green_stage_change is not None,
            manual.cycle_noise is not None,
            manual.cycle_in_first is not None,
            manual.revenge_context is not None,
            manual.sub_lcd is not None,
        ]
    )


def evaluate_revengers_manual(
    ctx: MachineContext,
    manual: ManualInput,
    machine_cfg: dict[str, Any],
    *,
    machine_key: str,
) -> list[HyenaHit]:
    if not _has_any_revengers_manual(manual):
        return []
    hits: list[HyenaHit] = []
    for rule in machine_cfg.get("manual_partial_rules") or []:
        if rule.get("status") != "manual":
            continue
        when = dict(rule.get("when") or {})
        if not _when_matches(when, ctx):
            continue
        fields = rule.get("manual_fields") or {}
        if fields and not _manual_fields_match(fields, manual):
            continue
        if not fields and not _has_any_revengers_manual(manual):
            continue
        pseudo = {
            "id": rule["id"],
            "status": "manual",
            "priority": rule.get("priority", "high"),
            "discord_label": rule.get("discord_label", rule["id"]),
            "payout_pct": rule.get("payout_pct"),
            "payout_hint": rule.get("payout_hint"),
            "yame": rule.get("yame"),
        }
        hits.append(
            replace(_build_hit(pseudo, ctx), machine_key=machine_key, status="manual")
        )
    return hits


def parse_revengers_manual(
    *,
    cycle_pt: int | None = None,
    cycle_exit: str | None = None,
    green_stage: str | None = None,
    cycle_noise: str | None = None,
    cycle_in_first: str | None = None,
    revenge: str | None = None,
    sub_lcd: str | None = None,
) -> dict[str, Any]:
    """CLI/Discord 引数 → ManualInput 用フィールド."""
    exit_norm = _normalize_cycle_exit(cycle_exit)
    revenge_norm = _normalize_revenge(revenge)
    sub_norm = _normalize_sub_lcd(sub_lcd)
    return {
        "cycle_pt": cycle_pt,
        "cycle_exit": exit_norm,
        "green_stage_change": _parse_tri(green_stage),
        "cycle_noise": _parse_tri(cycle_noise),
        "cycle_in_first": _parse_tri(cycle_in_first),
        "revenge_context": revenge_norm,
        "sub_lcd": sub_norm,
    }


def _parse_tri(raw: str | None) -> bool | None:
    if raw is None:
        return None
    text = raw.strip().lower()
    if text in {"1", "y", "yes", "true", "on", "あり", "有"}:
        return True
    if text in {"0", "n", "no", "false", "off", "なし", "無", "skip", "none"}:
        return False
    return None


def _normalize_cycle_exit(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip().lower()
    aliases = {"at": "at", "rb": "rb", "reg": "rb", "reset": "reset", "リセット": "reset"}
    return aliases.get(text, text if text in CYCLE_EXITS else None)


def _normalize_revenge(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip().lower()
    aliases = {
        "kakenuke": "kakenuke",
        "駆け抜け": "kakenuke",
        "tenjou": "tenjou",
        "天上天下": "tenjou",
        "revenge_ch": "revenge_ch",
        "revenge": "revenge_ch",
        "リベンジch": "revenge_ch",
        "normal": "normal",
        "通常": "normal",
    }
    return aliases.get(text, text if text in REVENGE_CONTEXTS else None)


def _normalize_sub_lcd(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip().lower()
    aliases = {
        "itigo_red": "itigo_red",
        "一虎赤": "itigo_red",
        "kisaki_purple": "kisaki_purple",
        "稀咲紫": "kisaki_purple",
        "kisaki_blue": "kisaki_blue",
        "稀咲青": "kisaki_blue",
        "maiki_red": "maiki_red",
        "マイキー赤": "maiki_red",
        "draken_red": "draken_red",
        "ドラケン赤": "draken_red",
        "budou_red": "budou_red",
        "武道赤": "budou_red",
        "chidori_red": "chidori_red",
        "千冬赤": "chidori_red",
        "mode_b_plus": "mode_b_plus",
        "b以上": "mode_b_plus",
    }
    return aliases.get(text, text if text in SUB_LCD_KEYS else None)


def revengers_manual_label(manual: ManualInput) -> str:
    parts: list[str] = []
    if manual.cycle_pt is not None:
        parts.append(f"周期pt={manual.cycle_pt}")
    if manual.cycle_exit:
        parts.append(f"契機={manual.cycle_exit}")
    if manual.green_stage_change is True:
        parts.append("緑ステ=あり")
    if manual.cycle_noise is True:
        parts.append("ノイズ=あり")
    if manual.cycle_in_first is True:
        parts.append("1周期内")
    elif manual.cycle_in_first is False:
        parts.append("周期抜け")
    if manual.revenge_context:
        parts.append(f"リベンジ={manual.revenge_context}")
    if manual.sub_lcd:
        parts.append(f"サブ液晶={manual.sub_lcd}")
    return " / ".join(parts) if parts else "未入力"
