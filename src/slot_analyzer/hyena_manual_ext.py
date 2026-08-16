"""手入力拡張: 強履歴36表 / ガイア / ループ37G."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from slot_analyzer.hyena_eval import HyenaHit, MachineContext, _build_hit, _when_matches
from slot_analyzer.hyena_manual import ManualInput, _payout, _zone_g

HISTORY_CATEGORY_LABELS: dict[str, str] = {
    "yugu_a": "1400-1699+天井",
    "yugu_b": "1400-1699",
    "yugu_c": "1100-1399/1700+",
    "yugu_d": "200-1099+天井",
    "reigu_a": "200-1099",
    "reigu_b": "1100-1399/1700++天井",
}

HISTORY_CATEGORY_SHORT: dict[str, str] = {
    "yugu_a": "優遇A",
    "yugu_b": "優遇B",
    "yugu_c": "優遇C",
    "yugu_d": "優遇D",
    "reigu_a": "冷遇A",
    "reigu_b": "冷遇B",
}

HISTORY_CATEGORY_KEYS = frozenset(HISTORY_CATEGORY_LABELS)


def derive_history_category(
    payout: int | None,
    zone: int | None,
    categories: dict[str, Any],
) -> str | None:
    if payout is None and zone is None:
        return None
    ceiling_def = categories.get("ceiling_definition") or {}
    ceiling_zone = int(ceiling_def.get("zone_gte", 1480))
    ceiling = zone is not None and zone >= ceiling_zone
    for name, spec in categories.items():
        if name == "ceiling_definition" or not isinstance(spec, dict):
            continue
        if spec.get("ceiling") is not None and bool(spec["ceiling"]) != ceiling:
            continue
        if payout is None:
            return name
        if "payout_min" in spec:
            pmax = int(spec.get("payout_max", 99999))
            if payout < int(spec["payout_min"]) or payout > pmax:
                continue
            return name
        bands = spec.get("payout_any") or []
        if bands:
            matched = any(
                int(b["payout_min"]) <= payout <= int(b.get("payout_max", 99999))
                for b in bands
            )
            if not matched:
                continue
            return name
    return None


def _combo_priority(threshold: int) -> str:
    if threshold <= 40:
        return "high"
    if threshold <= 200:
        return "medium"
    return "medium"


def _combo_payout_pct(
    machine_cfg: dict[str, Any],
    prev_cat: str,
    prev_prev_cat: str,
) -> float | None:
    table = machine_cfg.get("history_combo_payout") or {}
    row = table.get(prev_cat) or {}
    raw = row.get(prev_prev_cat)
    if raw is None:
        return None
    return float(raw)


def _combo_label(
    prev_cat: str,
    prev_prev_cat: str,
    threshold: int,
    *,
    payout_pct: float | None = None,
) -> str:
    prev_label = HISTORY_CATEGORY_SHORT.get(prev_cat, prev_cat)
    prev_prev_label = HISTORY_CATEGORY_SHORT.get(prev_prev_cat, prev_prev_cat)
    # 取り込み済みコンボは 【S】（運用Bで104%台も自動通知可）
    tier = "【S】" if payout_pct is not None else ""
    return (
        f"{tier}ゴッド {prev_label}×{prev_prev_label} → {threshold}G〜"
    )


def evaluate_history_combo_auto(
    ctx: MachineContext,
    machine_cfg: dict[str, Any],
    *,
    machine_key: str,
) -> HyenaHit | None:
    """Histの前回×前々回proxyからマトリクスを評価（赤7は目視前提で自動通知可）。

    history_combo_payout に載っている本命コンボだけ通知する。
    前々回proxyが無い場合は None（notify_rules の冷遇A想定フォールバックに任せる）。
    """
    matrix = machine_cfg.get("history_combo_matrix") or {}
    categories = machine_cfg.get("history_categories") or {}
    payout_table = machine_cfg.get("history_combo_payout") or {}
    if not matrix or not categories or not payout_table:
        return None
    if ctx.prev_prev_at_payout_proxy is None and ctx.prev_prev_at_zone_g_proxy is None:
        return None

    prev_cat = derive_history_category(
        ctx.prev_at_payout_proxy, ctx.prev_at_zone_g_proxy, categories
    )
    prev_prev_cat = derive_history_category(
        ctx.prev_prev_at_payout_proxy,
        ctx.prev_prev_at_zone_g_proxy,
        categories,
    )
    if prev_cat is None or prev_prev_cat is None:
        return None
    if prev_prev_cat not in (payout_table.get(prev_cat) or {}):
        return None

    threshold_raw = (matrix.get(prev_cat) or {}).get(prev_prev_cat)
    if threshold_raw is None:
        return None
    threshold = int(threshold_raw)
    if ctx.final_game is None or ctx.final_game < threshold:
        return None

    payout_pct = float(payout_table[prev_cat][prev_prev_cat])
    rule_id = f"hist_auto_{prev_cat}_x_{prev_prev_cat}"
    pseudo: dict[str, Any] = {
        "id": rule_id,
        "status": "ready",
        "priority": _combo_priority(threshold),
        "discord_label": _combo_label(
            prev_cat, prev_prev_cat, threshold, payout_pct=payout_pct
        ),
        "payout_pct": payout_pct,
        "payout_hint": "104%ライン",
        "yame": "AT当選後1Gヤメ",
        "reason": "Hist前回×前々回（赤7は目視確認）",
        "manual_check": ["前回赤7契機でないこと（目視）"],
    }
    return replace(_build_hit(pseudo, ctx), status="ready", machine_key=machine_key)


def _eval_history_combo_matrix(
    ctx: MachineContext,
    manual: ManualInput,
    machine_cfg: dict[str, Any],
) -> HyenaHit | None:
    if manual.prev_at_trigger_aka7 is True:
        return None
    if manual.prev_at_trigger_aka7 is None:
        return None

    matrix = machine_cfg.get("history_combo_matrix") or {}
    categories = machine_cfg.get("history_categories") or {}
    payout = _payout(ctx, manual)
    zone = _zone_g(ctx, manual)
    prev_cat = derive_history_category(payout, zone, categories)
    if prev_cat is None:
        return None

    prev_prev_cat = manual.prev_prev_category
    if prev_prev_cat is None:
        prev_prev_cat = derive_history_category(
            ctx.prev_prev_at_payout_proxy,
            ctx.prev_prev_at_zone_g_proxy,
            categories,
        )
    if prev_prev_cat is None or prev_prev_cat not in HISTORY_CATEGORY_KEYS:
        return None

    row = matrix.get(prev_cat) or {}
    threshold_raw = row.get(prev_prev_cat)
    if threshold_raw is None:
        return None
    threshold = int(threshold_raw)
    if ctx.final_game is None or ctx.final_game < threshold:
        return None

    payout_pct = _combo_payout_pct(machine_cfg, prev_cat, prev_prev_cat)
    rule_id = f"hist_{prev_cat}_x_{prev_prev_cat}"
    pseudo: dict[str, Any] = {
        "id": rule_id,
        "status": "manual",
        "priority": _combo_priority(threshold),
        "discord_label": _combo_label(
            prev_cat,
            prev_prev_cat,
            threshold,
            payout_pct=payout_pct,
        ),
        "payout_hint": "104%ライン",
        "yame": "AT当選後1Gヤメ",
        "reason": "赤7除外・ツール表104%ライン",
    }
    if payout_pct is not None:
        pseudo["payout_pct"] = payout_pct
    return replace(_build_hit(pseudo, ctx), status="manual")


def _eval_history_combo(
    rule: dict[str, Any],
    ctx: MachineContext,
    manual: ManualInput,
    categories: dict[str, Any],
) -> HyenaHit | None:
    """legacy manual_combo_rules（後方互換）."""
    if manual.prev_prev_category is None:
        return None
    payout = _payout(ctx, manual)
    zone = _zone_g(ctx, manual)
    prev_cat = derive_history_category(payout, zone, categories)
    if prev_cat is None:
        return None
    if prev_cat != rule.get("prev_category"):
        return None
    if manual.prev_prev_category != rule.get("prev_prev_category"):
        return None
    threshold = int(rule.get("final_game_gte", 0))
    if ctx.final_game is None or ctx.final_game < threshold:
        return None
    pseudo = {
        "id": rule["id"],
        "status": "manual",
        "priority": rule.get("priority", "high"),
        "discord_label": rule.get("discord_label", rule["id"]),
        "payout_hint": "104%ライン",
    }
    return replace(_build_hit(pseudo, ctx), status="manual")


def _eval_loop_partial(
    rule: dict[str, Any],
    ctx: MachineContext,
    manual: ManualInput,
) -> HyenaHit | None:
    if manual.first_hit_within_37 is None:
        return None
    zone = _zone_g(ctx, manual)
    if zone is None:
        return None
    zmin = rule.get("zone_min")
    zmax = rule.get("zone_max")
    if zmin is not None and zone < int(zmin):
        return None
    if zmax is not None and zone > int(zmax):
        return None
    if "first_hit_lte" in rule:
        if not manual.first_hit_within_37:
            return None
        limit = int(rule["first_hit_lte"])
        if manual.games_since_first_hit is not None and manual.games_since_first_hit > limit:
            return None
    if rule.get("first_hit_gt") is not None:
        if manual.first_hit_within_37:
            return None
    merged = dict(rule.get("when") or {})
    if not _when_matches(merged, ctx):
        return None
    pseudo = {
        "id": rule["id"],
        "status": "manual",
        "priority": rule.get("priority", "medium"),
        "discord_label": rule.get("discord_label", rule["id"]),
        "payout_hint": "104%ライン",
    }
    return replace(_build_hit(pseudo, ctx), status="manual")


def evaluate_manual_extensions(
    ctx: MachineContext,
    manual: ManualInput,
    machine_cfg: dict[str, Any],
    *,
    machine_key: str,
) -> list[HyenaHit]:
    hits: list[HyenaHit] = []
    categories = machine_cfg.get("history_categories") or {}

    matrix_hit = _eval_history_combo_matrix(ctx, manual, machine_cfg)
    if matrix_hit:
        hits.append(replace(matrix_hit, machine_key=machine_key))

    for rule in machine_cfg.get("manual_combo_rules") or []:
        hit = _eval_history_combo(rule, ctx, manual, categories)
        if hit:
            hits.append(replace(hit, machine_key=machine_key))

    for rule in machine_cfg.get("manual_partial_rules") or []:
        hit = _eval_loop_partial(rule, ctx, manual)
        if hit:
            hits.append(replace(hit, machine_key=machine_key, rule_id=str(rule.get("id", ""))))

    if machine_key == "tokyo_revengers":
        from slot_analyzer.hyena_manual_revengers import evaluate_revengers_manual

        hits.extend(evaluate_revengers_manual(ctx, manual, machine_cfg, machine_key=machine_key))
    return hits
