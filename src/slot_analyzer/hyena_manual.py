"""ハイエナ手入力（液晶確認）→ blocked ルール解放."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from slot_analyzer.hyena_eval import (
    HyenaHit,
    MachineContext,
    _build_hit,
    _in_band,
    _proxy_in_range,
    _when_matches,
    priority_rank,
)
from slot_analyzer.hyena_payout_display import format_machine_block, format_rule_line
from slot_analyzer.hyena_rules import load_hyena_rules


@dataclass(frozen=True)
class ManualInput:
    """店頭で確認した液晶・履歴情報."""

    prev_menu_symbol_v: bool | None = None
    chain_1g_announce: bool | None = None
    prev_at_trigger_aka7: bool | None = None
    prev_at_payout: int | None = None
    prev_at_zone_g: int | None = None
    chain_diff_cross_2400: bool | None = None
    # Phase A: 強履歴36表 / ガイア / ループ37G
    prev_prev_category: str | None = None
    after_gaea_stage_exit: bool | None = None
    gaea_bell_count: int | None = None
    gaea_prev_symbol: str | None = None
    first_hit_within_37: bool | None = None
    games_since_first_hit: int | None = None
    # 東リベ: 周期pt / リベンジ / サブ液晶
    cycle_pt: int | None = None
    cycle_exit: str | None = None
    green_stage_change: bool | None = None
    cycle_noise: bool | None = None
    cycle_in_first: bool | None = None
    revenge_context: str | None = None
    sub_lcd: str | None = None


def _payout(ctx: MachineContext, manual: ManualInput) -> int | None:
    if manual.prev_at_payout is not None:
        return manual.prev_at_payout
    return ctx.prev_at_payout_proxy


def _zone_g(ctx: MachineContext, manual: ManualInput) -> int | None:
    if manual.prev_at_zone_g is not None:
        return manual.prev_at_zone_g
    return ctx.prev_at_zone_g_proxy


_METADATA_WHEN_KEYS = frozenset(
    {
        "play_mode",
        "ev_over",
        "ev_pct",
        "ev_yen",
        "ev_yen_at_5g",
        "floor_payout_pct",
        "payout_pct",
        "note",
    }
)


def _blocked_when_matches(
    when: dict[str, Any],
    ctx: MachineContext,
    manual: ManualInput,
) -> bool:
    for key in when:
        if key in _METADATA_WHEN_KEYS:
            continue
    symbol = when.get("prev_menu_symbol")
    if symbol is not None:
        if symbol == "V" and manual.prev_menu_symbol_v is not True:
            return False
        if symbol == "aka7" and manual.prev_at_trigger_aka7 is not True:
            return False

    trigger = when.get("prev_at_trigger")
    if trigger == "aka7":
        if manual.prev_at_trigger_aka7 is not True:
            return False

    payout = _payout(ctx, manual)
    if "prev_at_payout_min" in when:
        if payout is None or payout < int(when["prev_at_payout_min"]):
            return False
    if "prev_at_payout_max" in when:
        if payout is None or payout > int(when["prev_at_payout_max"]):
            return False

    zone = _zone_g(ctx, manual)
    if "prev_at_zone_gte" in when:
        if zone is None or zone < int(when["prev_at_zone_gte"]):
            return False

    if "chain_1g_announce" in when:
        expected = bool(when["chain_1g_announce"])
        if manual.chain_1g_announce is None or manual.chain_1g_announce != expected:
            return False

    if when.get("chain_diff_cross_2400") is False:
        crossed = manual.chain_diff_cross_2400
        if crossed is None:
            crossed = False
        if crossed:
            return False

    if when.get("after_gaea_stage_exit") is True:
        if manual.after_gaea_stage_exit is not True:
            return False

    if "gaea_bell_count" in when:
        expected = int(when["gaea_bell_count"])
        if manual.gaea_bell_count is None or manual.gaea_bell_count != expected:
            return False

    if "prev_symbol_any" in when:
        allowed = {str(x) for x in when["prev_symbol_any"]}
        sym = manual.gaea_prev_symbol
        if sym is None or sym not in allowed:
            return False

    return _when_matches(when, ctx)


def _rule_final_game_ok(rule: dict[str, Any], ctx: MachineContext) -> bool:
    merged = dict(rule.get("when") or {})
    if "final_game_gte" in rule:
        merged.setdefault("final_game_gte", rule["final_game_gte"])
    if "final_game_lt" in rule:
        merged.setdefault("final_game_lt", rule["final_game_lt"])
    return _when_matches(merged, ctx)


def _eval_blocked_rule(
    rule: dict[str, Any],
    ctx: MachineContext,
    manual: ManualInput,
) -> HyenaHit | None:
    if not _rule_final_game_ok(rule, ctx):
        return None
    when = dict(rule.get("when") or {})
    when_any = rule.get("when_any") or []
    if when_any:
        if not any(_blocked_when_matches(w, ctx, manual) for w in when_any):
            return None
    elif not _blocked_when_matches(when, ctx, manual):
        return None
    hit = _build_hit({**rule, "status": "manual", "priority": rule.get("priority", "high")}, ctx)
    return replace(hit, status="manual")


def _eval_blocked_group(
    group: dict[str, Any],
    ctx: MachineContext,
    manual: ManualInput,
) -> HyenaHit | None:
    if manual.prev_at_trigger_aka7 is True:
        return None
    if manual.prev_at_trigger_aka7 is None:
        return None
    zone = _zone_g(ctx, manual)
    payout = _payout(ctx, manual)
    group_id = str(group.get("id", ""))
    for band in group.get("bands") or []:
        value = zone if "zone_min" in band or "zone_max" in band else payout
        if value is None:
            continue
        if not _in_band(value, band):
            continue
        threshold = int(band.get("final_game_gte", 0))
        if ctx.final_game is None or ctx.final_game < threshold:
            continue
        pseudo = {
            "id": group_id,
            "status": "manual",
            "priority": "high",
            "discord_label": f"ゴッド 非赤7×履歴帯 → 最終G>={threshold}",
            "payout_hint": "104%ライン",
        }
        return replace(_build_hit(pseudo, ctx), machine_key="", status="manual")
    return None


def evaluate_manual(
    ctx: MachineContext,
    manual: ManualInput,
    *,
    machine_key: str | None = None,
    rules: dict[str, Any] | None = None,
) -> list[HyenaHit]:
    cfg = rules or load_hyena_rules()
    machines: dict[str, Any] = cfg.get("machines") or {}
    hits: list[HyenaHit] = []

    for mk, machine_cfg in machines.items():
        if machine_key and mk != machine_key:
            continue
        for rule in machine_cfg.get("blocked_rules") or []:
            hit = _eval_blocked_rule(rule, ctx, manual)
            if hit:
                hits.append(replace(hit, machine_key=mk))
        for group in machine_cfg.get("blocked_rule_groups") or []:
            hit = _eval_blocked_group(group, ctx, manual)
            if hit:
                hits.append(replace(hit, machine_key=mk, rule_id=str(group.get("id", ""))))
        hits.extend(
            __import__(
                "slot_analyzer.hyena_manual_ext",
                fromlist=["evaluate_manual_extensions"],
            ).evaluate_manual_extensions(ctx, manual, machine_cfg, machine_key=mk)
        )
    return hits


def format_manual_result(
    shop_name: str,
    cd_dai: str,
    hits: list[HyenaHit],
    *,
    manual: ManualInput,
    business_date: str | None = None,
) -> str:
    lines = [
        f"**{shop_name}** 手入力確認 → 台{cd_dai}",
        f"日付: `{business_date}` / V=`{_yes_no(manual.prev_menu_symbol_v)}` "
        f"/ 1G=`{_yes_no(manual.chain_1g_announce)}` "
        f"/ 赤7=`{_yes_no(manual.prev_at_trigger_aka7)}`",
        f"前々回=`{_category_label(manual.prev_prev_category)}` "
        f"/ ガイア=`{_gaea_label(manual)}` "
        f"/ 初当たり=`{_first_hit_label(manual)}`",
    ]
    from slot_analyzer.hyena_manual_revengers import revengers_manual_label

    rev_label = revengers_manual_label(manual)
    if rev_label != "未入力":
        lines.append(f"東リベ現場=`{rev_label}`")
    lines.append("")
    if not hits:
        lines.append("精密候補: **なし**（条件不一致 or 情報不足）")
        return "\n".join(lines)
    ranked = sorted(hits, key=lambda h: priority_rank(h.priority))
    machine_key = ranked[0].machine_key if ranked else ""
    lines.append(f"精密候補: **{len(ranked)}** 件 / 台{cd_dai}")
    lines.append("")
    if machine_key and ranked:
        block = format_machine_block(ranked, max_rules=10)
        # 先頭の ▼ 行は手入力ヘッダと被るので除く
        for line in block[1:]:
            lines.append(line)
    else:
        for hit in ranked[:10]:
            lines.append(format_rule_line(hit))
    return "\n".join(lines)


def _yes_no(value: bool | None) -> str:
    if value is True:
        return "あり"
    if value is False:
        return "なし"
    return "未入力"


HISTORY_CATEGORY_KEYS = frozenset(
    {"yugu_a", "yugu_b", "yugu_c", "yugu_d", "reigu_a", "reigu_b"}
)


def parse_manual_flags(
    *,
    v: str | None = None,
    announce_1g: str | None = None,
    aka7: str | None = None,
    prev_prev: str | None = None,
    gaea: str | None = None,
    gaea_symbol: str | None = None,
    first_hit: str | None = None,
    first_hit_g: int | None = None,
    cycle_pt: int | None = None,
    cycle_exit: str | None = None,
    green_stage: str | None = None,
    cycle_noise: str | None = None,
    cycle_in_first: str | None = None,
    revenge: str | None = None,
    sub_lcd: str | None = None,
) -> ManualInput:
    from slot_analyzer.hyena_manual_revengers import parse_revengers_manual

    gaea_exit, gaea_bell, gaea_sym = _parse_gaea(gaea, gaea_symbol)
    within_37 = _parse_first_hit(first_hit, first_hit_g)
    rev = parse_revengers_manual(
        cycle_pt=cycle_pt,
        cycle_exit=cycle_exit,
        green_stage=green_stage,
        cycle_noise=cycle_noise,
        cycle_in_first=cycle_in_first,
        revenge=revenge,
        sub_lcd=sub_lcd,
    )
    return ManualInput(
        prev_menu_symbol_v=_parse_tri(v),
        chain_1g_announce=_parse_tri(announce_1g),
        prev_at_trigger_aka7=_parse_tri(aka7),
        prev_prev_category=_parse_prev_prev(prev_prev),
        after_gaea_stage_exit=gaea_exit,
        gaea_bell_count=gaea_bell,
        gaea_prev_symbol=gaea_sym,
        first_hit_within_37=within_37,
        games_since_first_hit=first_hit_g,
        cycle_pt=rev.get("cycle_pt"),
        cycle_exit=rev.get("cycle_exit"),
        green_stage_change=rev.get("green_stage_change"),
        cycle_noise=rev.get("cycle_noise"),
        cycle_in_first=rev.get("cycle_in_first"),
        revenge_context=rev.get("revenge_context"),
        sub_lcd=rev.get("sub_lcd"),
    )


def _category_label(value: str | None) -> str:
    if value is None:
        return "未入力"
    from slot_analyzer.hyena_manual_ext import HISTORY_CATEGORY_LABELS

    return HISTORY_CATEGORY_LABELS.get(value, value)


def _gaea_label(manual: ManualInput) -> str:
    if manual.after_gaea_stage_exit is not True:
        if manual.after_gaea_stage_exit is False:
            return "なし"
        return "未入力"
    bell = manual.gaea_bell_count
    if bell == 2:
        return "抜け→2ベル"
    if bell == 1:
        sym = manual.gaea_prev_symbol or "?"
        return f"抜け→1ベル({sym})"
    return "抜け"


def _first_hit_label(manual: ManualInput) -> str:
    if manual.first_hit_within_37 is True:
        g = manual.games_since_first_hit
        return f"37以内({g}G)" if g is not None else "37以内"
    if manual.first_hit_within_37 is False:
        g = manual.games_since_first_hit
        return f"38+({g}G)" if g is not None else "38+"
    return "未入力"


def _parse_prev_prev(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip().lower()
    aliases = {
        "yugu_a": "yugu_a",
        "a": "yugu_a",
        "1400天井": "yugu_a",
        "yugu_b": "yugu_b",
        "b": "yugu_b",
        "1400": "yugu_b",
        "yugu_c": "yugu_c",
        "c": "yugu_c",
        "yugu_d": "yugu_d",
        "d": "yugu_d",
        "reigu_a": "reigu_a",
        "励舞": "reigu_a",
        "200": "reigu_a",
        "reigu_b": "reigu_b",
    }
    return aliases.get(text, text if text in HISTORY_CATEGORY_KEYS else None)


def _parse_gaea(
    gaea: str | None,
    gaea_symbol: str | None,
) -> tuple[bool | None, int | None, str | None]:
    if gaea is None:
        return None, None, None
    text = gaea.strip().lower()
    if text in {"0", "no", "none", "なし", "skip", "none"}:
        return False, None, None
    if text in {"2", "bell2", "2bell"}:
        return True, 2, None
    if text in {"1", "bell1", "1bell"}:
        sym = _normalize_gaea_symbol(gaea_symbol)
        return True, 1, sym
    if text in {"yes", "exit", "抜け"}:
        return True, None, _normalize_gaea_symbol(gaea_symbol)
    return None, None, None


def _normalize_gaea_symbol(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip()
    mapping = {
        "v": "V",
        "0": "zero",
        "zero": "zero",
        "赤7": "red7",
        "red7": "red7",
        "aka7": "red7",
        "god": "GOD",
    }
    return mapping.get(text.lower(), text)


def _parse_first_hit(
    first_hit: str | None,
    first_hit_g: int | None,
) -> bool | None:
    if first_hit_g is not None:
        return first_hit_g <= 36
    if first_hit is None:
        return None
    text = first_hit.strip().lower()
    if text in {"within", "37", "37内", "37以内", "yes", "y", "1"}:
        return True
    if text in {"over", "38", "38+", "38以上", "no", "n", "0"}:
        return False
    return None


def _parse_tri(raw: str | None) -> bool | None:
    if raw is None:
        return None
    text = raw.strip().lower()
    if text in {"1", "y", "yes", "true", "on", "あり", "有", "v"}:
        return True
    if text in {"0", "n", "no", "false", "off", "なし", "無", "skip", "none"}:
        return False
    return None
