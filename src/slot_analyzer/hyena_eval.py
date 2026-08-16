from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from slot_analyzer.hyena_payout_display import (
    format_machine_block,
    group_hits_by_machine,
    hit_display_sort_key,
    merge_hit_groups,
    payout_fields_from_rule,
)
from slot_analyzer.hyena_rules import load_hyena_rules


@dataclass(frozen=True)
class MachineContext:
    cd_dai: str
    machine_name: str
    final_game: int | None = None
    total_g: int | None = None
    diff_coins: int | None = None
    day_peak_diff_coins: int | None = None
    day_trough_diff_coins: int | None = None
    fg_new: int | None = None
    is_reset: bool | None = None
    cd_kisyu: str | None = None
    prev_at_payout_proxy: int | None = None
    prev_at_zone_g_proxy: int | None = None
    prev_at_ren_proxy: int | None = None
    prev_prev_at_payout_proxy: int | None = None
    prev_prev_at_zone_g_proxy: int | None = None
    prev_prev_prev_at_payout_proxy: int | None = None
    prev_prev_prev_at_zone_g_proxy: int | None = None
    reg_through_count: int | None = None
    last_nmk_status: str | None = None
    prev_at_kakenuke_flag: bool | None = None
    upper_entry_count_proxy: int | None = None
    kokuen_absorb_count: int | None = None
    is_shortened_proxy: bool | None = None
    final_upper_payout_proxy: int | None = None
    cycle_1_reached_proxy: bool | None = None
    cycle_2_reached_proxy: bool | None = None
    kaguya_reg_through: int | None = None
    kaguya_cz_through: int | None = None
    kaguya_total_through: int | None = None


@dataclass(frozen=True)
class HyenaHit:
    machine_key: str
    rule_id: str
    label: str
    priority: str
    cd_dai: str
    machine_name: str
    final_game: int | None
    diff_coins: int | None
    status: str
    total_g: int | None = None
    prev_at_payout_proxy: int | None = None
    prev_at_zone_g_proxy: int | None = None
    prev_at_ren_proxy: int | None = None
    prev_prev_at_payout_proxy: int | None = None
    prev_prev_at_zone_g_proxy: int | None = None
    prev_prev_prev_at_payout_proxy: int | None = None
    prev_prev_prev_at_zone_g_proxy: int | None = None
    day_peak_diff_coins: int | None = None
    day_trough_diff_coins: int | None = None
    ball_gap_g_proxy: int | None = None
    reg_through_count: int | None = None
    last_nmk_status: str | None = None
    prev_at_kakenuke_flag: bool | None = None
    upper_entry_count_proxy: int | None = None
    kokuen_absorb_count: int | None = None
    is_shortened_proxy: bool | None = None
    final_upper_payout_proxy: int | None = None
    cycle_1_reached_proxy: bool | None = None
    cycle_2_reached_proxy: bool | None = None
    kaguya_reg_through: int | None = None
    kaguya_cz_through: int | None = None
    kaguya_total_through: int | None = None
    manual_check: tuple[str, ...] = ()
    yame: str | None = None
    payout_pct: float | None = None
    payout_hint: str | None = None
    reason: str | None = None


def _normalize_machine_text(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKC", text or "")


def _matches_machine(ctx: MachineContext, machine_cfg: dict[str, Any]) -> bool:
    code = str(ctx.cd_kisyu).strip() if ctx.cd_kisyu else ""
    if code:
        codes = {str(c).strip() for c in (machine_cfg.get("cd_kisyu_any") or []) if c}
        primary = machine_cfg.get("cd_kisyu")
        if primary:
            codes.add(str(primary).strip())
        if code in codes:
            return True
    patterns = machine_cfg.get("match_name_any") or []
    name = _normalize_machine_text(ctx.machine_name or "")
    return any(_normalize_machine_text(p) in name for p in patterns if p)


def _in_band(value: int | None, band: dict[str, Any]) -> bool:
    if value is None:
        return False
    lo = band.get("diff_min", band.get("zone_min", band.get("payout_min")))
    hi = band.get("diff_max", band.get("zone_max", band.get("payout_max")))
    if lo is not None and value < int(lo):
        return False
    return not (hi is not None and value > int(hi))


def _proxy_in_range(
    value: int | None,
    *,
    min_key: str,
    max_key: str,
    when: dict[str, Any],
) -> bool:
    if value is None:
        return min_key not in when and max_key not in when
    if min_key in when and value < int(when[min_key]):
        return False
    if max_key in when and value > int(when[max_key]):
        return False
    return True


_BALL_RESET_PAYOUT = 550


def _ball_gap_g_proxy(ctx: MachineContext) -> int | None:
    """直撃/550枚+以降の通常G累計のHist近似。見つかるまで前回Gを足す。"""
    if ctx.final_game is None or ctx.prev_at_payout_proxy is None:
        return None
    if int(ctx.prev_at_payout_proxy) >= _BALL_RESET_PAYOUT:
        return int(ctx.final_game)
    if ctx.prev_at_zone_g_proxy is None or ctx.prev_prev_at_payout_proxy is None:
        return None
    gap = int(ctx.final_game) + int(ctx.prev_at_zone_g_proxy)
    if int(ctx.prev_prev_at_payout_proxy) >= _BALL_RESET_PAYOUT:
        return gap
    if ctx.prev_prev_at_zone_g_proxy is None or ctx.prev_prev_prev_at_payout_proxy is None:
        return None
    gap += int(ctx.prev_prev_at_zone_g_proxy)
    if int(ctx.prev_prev_prev_at_payout_proxy) >= _BALL_RESET_PAYOUT:
        return gap
    return None


def _when_matches(when: dict[str, Any], ctx: MachineContext) -> bool:
    if "final_game_gte" in when:
        if ctx.final_game is None or ctx.final_game < int(when["final_game_gte"]):
            return False
    if "final_game_lt" in when:
        if ctx.final_game is None or ctx.final_game >= int(when["final_game_lt"]):
            return False
    if "final_game_lte" in when:
        if ctx.final_game is None or ctx.final_game > int(when["final_game_lte"]):
            return False
    if when.get("is_reset") is True and not ctx.is_reset:
        return False
    if when.get("prev_at_zone_g_proxy_is_null") is True and ctx.prev_at_zone_g_proxy is not None:
        return False
    if when.get("prev_at_payout_proxy_is_null") is True and ctx.prev_at_payout_proxy is not None:
        return False
    if (
        when.get("prev_prev_at_payout_proxy_is_null") is True
        and ctx.prev_prev_at_payout_proxy is not None
    ):
        return False
    if (
        when.get("prev_prev_at_zone_g_proxy_is_null") is True
        and ctx.prev_prev_at_zone_g_proxy is not None
    ):
        return False
    if "day_peak_diff_gte" in when or "day_peak_diff_lt" in when or "day_peak_diff_lte" in when:
        peak = ctx.day_peak_diff_coins
        if peak is None:
            peak = ctx.diff_coins
        if peak is None:
            return False
        if "day_peak_diff_gte" in when and peak < int(when["day_peak_diff_gte"]):
            return False
        if "day_peak_diff_lt" in when and peak >= int(when["day_peak_diff_lt"]):
            return False
        if "day_peak_diff_lte" in when and peak > int(when["day_peak_diff_lte"]):
            return False
    if "trough_recovery_lt" in when or "trough_recovery_lte" in when:
        trough = ctx.day_trough_diff_coins
        if trough is None or ctx.diff_coins is None:
            return False
        recovered = int(ctx.diff_coins) - int(trough)
        if recovered < 0:
            recovered = 0
        if "trough_recovery_lt" in when and recovered >= int(when["trough_recovery_lt"]):
            return False
        if "trough_recovery_lte" in when and recovered > int(when["trough_recovery_lte"]):
            return False
    if "ball_gap_g_min" in when or "ball_gap_g_max" in when:
        gap = _ball_gap_g_proxy(ctx)
        if gap is None:
            return False
        if "ball_gap_g_min" in when and gap < int(when["ball_gap_g_min"]):
            return False
        if "ball_gap_g_max" in when and gap > int(when["ball_gap_g_max"]):
            return False
    if "diff_coins_gte" in when:
        if ctx.diff_coins is None or ctx.diff_coins < int(when["diff_coins_gte"]):
            return False
    if "diff_coins_min" in when:
        if ctx.diff_coins is None or ctx.diff_coins < int(when["diff_coins_min"]):
            return False
    if "diff_coins_max" in when:
        if ctx.diff_coins is None or ctx.diff_coins > int(when["diff_coins_max"]):
            return False
    if not _proxy_in_range(
        ctx.prev_at_payout_proxy,
        min_key="prev_at_payout_proxy_min",
        max_key="prev_at_payout_proxy_max",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.prev_at_zone_g_proxy,
        min_key="prev_at_zone_g_proxy_min",
        max_key="prev_at_zone_g_proxy_max",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.prev_prev_at_payout_proxy,
        min_key="prev_prev_at_payout_proxy_min",
        max_key="prev_prev_at_payout_proxy_max",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.prev_prev_at_zone_g_proxy,
        min_key="prev_prev_at_zone_g_proxy_min",
        max_key="prev_prev_at_zone_g_proxy_max",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.prev_prev_prev_at_payout_proxy,
        min_key="prev_prev_prev_at_payout_proxy_min",
        max_key="prev_prev_prev_at_payout_proxy_max",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.prev_prev_prev_at_zone_g_proxy,
        min_key="prev_prev_prev_at_zone_g_proxy_min",
        max_key="prev_prev_prev_at_zone_g_proxy_max",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.prev_at_ren_proxy,
        min_key="prev_at_ren_proxy_min",
        max_key="prev_at_ren_proxy_max",
        when=when,
    ):
        return False
    if "reg_through_gte" in when:
        if ctx.reg_through_count is None or ctx.reg_through_count < int(
            when["reg_through_gte"]
        ):
            return False
    if "reg_through_lte" in when:
        if ctx.reg_through_count is None or ctx.reg_through_count > int(
            when["reg_through_lte"]
        ):
            return False
    if "last_nmk_status" in when:
        want = str(when["last_nmk_status"]).upper()
        got = (ctx.last_nmk_status or "").upper()
        if got != want:
            return False
    if "last_nmk_status_any" in when:
        wants = {
            str(x).upper().replace(" ", "")
            for x in (when["last_nmk_status_any"] or [])
            if x is not None
        }
        got = (ctx.last_nmk_status or "").upper().replace(" ", "")
        if got not in wants:
            return False
    if "prev_at_kakenuke_flag" in when:
        want = bool(when["prev_at_kakenuke_flag"])
        got = ctx.prev_at_kakenuke_flag
        if got is None:
            if want:
                return False
        elif got != want:
            return False
    if "is_shortened" in when:
        want = bool(when["is_shortened"])
        got = ctx.is_shortened_proxy
        if got is None:
            if want:
                return False
        elif got != want:
            return False
    if "cycle_1_reached" in when:
        want = bool(when["cycle_1_reached"])
        got = ctx.cycle_1_reached_proxy
        if got is None:
            if want:
                return False
        elif got != want:
            return False
    if "cycle_2_reached" in when:
        want = bool(when["cycle_2_reached"])
        got = ctx.cycle_2_reached_proxy
        if got is None:
            if want:
                return False
        elif got != want:
            return False
    if not _proxy_in_range(
        ctx.kokuen_absorb_count,
        min_key="kokuen_absorb_gte",
        max_key="kokuen_absorb_lte",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.final_upper_payout_proxy,
        min_key="final_upper_payout_min",
        max_key="final_upper_payout_max",
        when=when,
    ):
        return False
    if "upper_entry_count_gte" in when:
        if ctx.upper_entry_count_proxy is None or ctx.upper_entry_count_proxy < int(
            when["upper_entry_count_gte"]
        ):
            return False
    if not _proxy_in_range(
        ctx.kaguya_reg_through,
        min_key="kaguya_reg_through_gte",
        max_key="kaguya_reg_through_lte",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.kaguya_cz_through,
        min_key="kaguya_cz_through_gte",
        max_key="kaguya_cz_through_lte",
        when=when,
    ):
        return False
    if not _proxy_in_range(
        ctx.kaguya_total_through,
        min_key="kaguya_total_through_gte",
        max_key="kaguya_total_through_lte",
        when=when,
    ):
        return False
    return True


def _requires_met(rule: dict[str, Any], ctx: MachineContext) -> bool:
    field_map = {
        "diff_coins": ctx.diff_coins,
        "prev_at_payout_proxy": ctx.prev_at_payout_proxy,
        "prev_at_zone_g_proxy": ctx.prev_at_zone_g_proxy,
        "prev_at_ren_proxy": ctx.prev_at_ren_proxy,
        "prev_prev_at_payout_proxy": ctx.prev_prev_at_payout_proxy,
        "prev_prev_at_zone_g_proxy": ctx.prev_prev_at_zone_g_proxy,
        "prev_prev_prev_at_payout_proxy": ctx.prev_prev_prev_at_payout_proxy,
        "prev_prev_prev_at_zone_g_proxy": ctx.prev_prev_prev_at_zone_g_proxy,
        "day_peak_diff_coins": ctx.day_peak_diff_coins,
        "day_trough_diff_coins": ctx.day_trough_diff_coins,
        "reg_through_count": ctx.reg_through_count,
        "last_nmk_status": ctx.last_nmk_status,
        "kokuen_absorb_count": ctx.kokuen_absorb_count,
        "upper_entry_count_proxy": ctx.upper_entry_count_proxy,
        "is_shortened_proxy": ctx.is_shortened_proxy,
        "prev_at_kakenuke_flag": ctx.prev_at_kakenuke_flag,
        "final_upper_payout_proxy": ctx.final_upper_payout_proxy,
        "cycle_1_reached_proxy": ctx.cycle_1_reached_proxy,
        "cycle_2_reached_proxy": ctx.cycle_2_reached_proxy,
        "kaguya_reg_through": ctx.kaguya_reg_through,
        "kaguya_cz_through": ctx.kaguya_cz_through,
        "kaguya_total_through": ctx.kaguya_total_through,
    }
    for field in rule.get("requires") or []:
        if field_map.get(field) is None:
            return False
    return True


_MACHINE_DEFAULT_YAME: dict[str, str] = {
    "million_god_kiseki": "AT当選後1Gヤメ",
    "sao2_online2": "AT/CZ当選後1Gヤメ",
    "tokyo_ghoul": "CZまたはAT後1Gヤメ",
    "karakuri_circus2": "CZまたはAT後1Gヤメ",
    "gundam_unicorn_kakusei_drive": "CZまたはAT後1Gヤメ",
    "hokuto_tenseisyo2": "AT当選後1Gヤメ",
    "biohazard_re3": "AT後1Gヤメ（上位AT後は引き戻しフォロー）",
    "koukaku_shell": "次回CZ/ATが出たら1Gでヤメ",
    "kaguya_love_war": "CZ非当選167Gでヤメ / 当選後は失敗・REG・BIG後1G",
    "tokyo_revengers": "周期到達まで。出たらAT/RB後1Gヤメ",
    "shinuchi_yoshimune": "AT後1Gヤメ（月下ノ花道中はフォロー）",
    "sengoku_otome5": "周期抜けヤメ / AT後1Gヤメ",
    "monkey_turn_v": "AT後1Gヤメ（終了画面の2G目）",
    "enen_fireforce2": "罠/潜伏が終わったらヤメ（ルールのヤメ行を優先）",
    "kabaneri_kaimon": "液晶が消えたら通常ヤメ / 弱い帯はトントンで帰る",
    "okidoki_gold": "ボーナス後32G回して非当選ヤメ（天国系天井32G）",
    "okidoki_duo": "ボーナス後33Gヤメ（B以上示唆・ドキハナ発生中はフォロー）",
    "monhan_rise": "AT後1G回してヤメ（百竜ノ淵源チャレンジ後は続行）",
    "bigdream": "AT抜け後19Gヤメ（上位後は上位チャレンジフォロー）",
    "takt_op_destiny": "AT後即ヤメ（上位AT後35Gヤメ）",
    "toaru_index2": "CZ失敗/AT後、通常転落で1Gヤメ",
    "tondemo_skill": "ST後、通常転落で1Gヤメ",
    "street_fighter6": "FB敗北後1Gヤメ（AT後FBも同様）",
    "sengoku_collection6": "AT後1Gヤメ（2000枚モードは1周期当選まで）",
    "god_eater_resurrection": "ST後即ヤメ（ハンニバル敗北は100Gフォロー）",
    "monogatari": "AT後、前兆・解呪連でないことを確認してヤメ",
}

_STATUS_DEFAULT_REASON: dict[str, str] = {
    "visual": "着いたら液晶を確認。見えなければスルーでOK",
    "partial": "条件付き候補。通知の確認項目を見てから打つ",
    "ready": "ネット条件だけで打ってよい帯",
    "manual": "手入力の条件が揃えば打ってよい帯",
}


def _yame_from_rule(rule: dict[str, Any]) -> str | None:
    raw = rule.get("yame")
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        parts = [str(x).strip() for x in raw if str(x).strip()]
        return " / ".join(parts) if parts else None
    text = str(raw).strip()
    return text or None


def _reason_from_rule(rule: dict[str, Any]) -> str | None:
    """初心者向け一言（YAML reason）。blocked の除外理由は通知に出ない."""
    if str(rule.get("status") or "") == "blocked":
        return None
    raw = rule.get("why") if rule.get("why") is not None else rule.get("reason")
    if raw is not None:
        text = str(raw).strip()
        if text:
            return text
    status = str(rule.get("status") or "partial")
    return _STATUS_DEFAULT_REASON.get(status)


def _build_hit(rule: dict[str, Any], ctx: MachineContext) -> HyenaHit:
    manual = tuple(str(x) for x in (rule.get("manual_check") or []))
    payout_pct, payout_hint = payout_fields_from_rule(rule)
    return HyenaHit(
        machine_key="",
        rule_id=str(rule.get("id", "")),
        label=str(rule.get("discord_label") or rule.get("description") or rule["id"]),
        priority=str(rule.get("priority", "medium")),
        cd_dai=ctx.cd_dai,
        machine_name=ctx.machine_name,
        final_game=ctx.final_game,
        diff_coins=ctx.diff_coins,
        status=str(rule.get("status", "partial")),
        total_g=ctx.total_g,
        prev_at_payout_proxy=ctx.prev_at_payout_proxy,
        prev_at_zone_g_proxy=ctx.prev_at_zone_g_proxy,
        prev_at_ren_proxy=ctx.prev_at_ren_proxy,
        prev_prev_at_payout_proxy=ctx.prev_prev_at_payout_proxy,
        prev_prev_at_zone_g_proxy=ctx.prev_prev_at_zone_g_proxy,
        prev_prev_prev_at_payout_proxy=ctx.prev_prev_prev_at_payout_proxy,
        prev_prev_prev_at_zone_g_proxy=ctx.prev_prev_prev_at_zone_g_proxy,
        day_peak_diff_coins=ctx.day_peak_diff_coins,
        day_trough_diff_coins=ctx.day_trough_diff_coins,
        ball_gap_g_proxy=_ball_gap_g_proxy(ctx),
        reg_through_count=ctx.reg_through_count,
        last_nmk_status=ctx.last_nmk_status,
        prev_at_kakenuke_flag=ctx.prev_at_kakenuke_flag,
        upper_entry_count_proxy=ctx.upper_entry_count_proxy,
        kokuen_absorb_count=ctx.kokuen_absorb_count,
        is_shortened_proxy=ctx.is_shortened_proxy,
        final_upper_payout_proxy=ctx.final_upper_payout_proxy,
        cycle_1_reached_proxy=ctx.cycle_1_reached_proxy,
        cycle_2_reached_proxy=ctx.cycle_2_reached_proxy,
        kaguya_reg_through=ctx.kaguya_reg_through,
        kaguya_cz_through=ctx.kaguya_cz_through,
        kaguya_total_through=ctx.kaguya_total_through,
        manual_check=manual,
        yame=_yame_from_rule(rule),
        payout_pct=payout_pct,
        payout_hint=payout_hint,
        reason=_reason_from_rule(rule),
    )


def _attach_machine(hit: HyenaHit, machine_key: str) -> HyenaHit:
    """機種キー付与＋ヤメ未設定時の機種別デフォルト."""
    yame = hit.yame or _MACHINE_DEFAULT_YAME.get(machine_key)
    return replace(hit, machine_key=machine_key, yame=yame)


def _eval_notify_rule(rule: dict[str, Any], ctx: MachineContext) -> HyenaHit | None:
    status = rule.get("status", "ready")
    if status not in {"ready", "partial"}:
        return None
    if not _requires_met(rule, ctx):
        return None
    when = rule.get("when") or {}
    when_any = rule.get("when_any") or []
    if when_any:
        if when and not _when_matches(when, ctx):
            return None
        if not any(_when_clause_matches(w, ctx) for w in when_any):
            return None
    elif not _when_matches(when, ctx):
        return None
    return _build_hit(rule, ctx)


def _eval_partial_bands(rule: dict[str, Any], ctx: MachineContext) -> HyenaHit | None:
    if rule.get("status") != "partial" or not rule.get("bands"):
        return None
    if not _requires_met(rule, ctx):
        return None
    when = rule.get("when") or {}
    if when and not _when_matches(when, ctx):
        return None
    if ctx.final_game is None:
        return None
    for band in rule.get("bands") or []:
        if not _in_band(ctx.diff_coins, band):
            continue
        threshold = int(band.get("final_game_gte", 0))
        if ctx.final_game >= threshold:
            hit = _build_hit(rule, ctx)
            if rule.get("discord_label"):
                return hit
            base = str(rule.get("discord_label") or "差枚帯104%ライン")
            assume = rule.get("assume")
            assume_note = ""
            if assume == "prev_trigger_not_aka7":
                assume_note = "（非赤7仮定）"
            elif assume:
                assume_note = f"（{assume}）"
            return replace(
                hit,
                label=f"{base} 差枚{ctx.diff_coins}→{threshold}G〜{assume_note}",
                priority="high",
                payout_hint=hit.payout_hint or "104%ライン",
            )
    return None


def _eval_visual_rule(rule: dict[str, Any], ctx: MachineContext) -> HyenaHit | None:
    """液晶目視が必要な候補（ネットでは確定不可・浅G等で通知）."""
    if rule.get("status") != "visual":
        return None
    if not _requires_met(rule, ctx):
        return None
    when_any = rule.get("when_any") or []
    if when_any:
        if not any(_when_clause_matches(w, ctx) for w in when_any):
            return None
    elif not _when_clause_matches(rule.get("when") or {}, ctx):
        return None
    hit = _build_hit(rule, ctx)
    return replace(hit, status="visual")


def _when_clause_matches(when: dict[str, Any], ctx: MachineContext) -> bool:
    if not when:
        return True
    return _when_matches(when, ctx)


def _eval_partial_when(rule: dict[str, Any], ctx: MachineContext) -> HyenaHit | None:
    if rule.get("status") != "partial" or rule.get("bands"):
        return None
    if not _requires_met(rule, ctx):
        return None
    when_any = rule.get("when_any") or []
    if when_any:
        if not any(_when_clause_matches(w, ctx) for w in when_any):
            return None
    elif not _when_clause_matches(rule.get("when") or {}, ctx):
        return None
    return _build_hit(rule, ctx)


def priority_rank(priority: str) -> int:
    return {"high": 0, "medium": 1, "low": 2}.get(priority, 9)


def _hit_sort_key(hit: HyenaHit) -> tuple:
    return hit_display_sort_key(hit, include_dai=True)


def evaluate_machine(
    ctx: MachineContext,
    *,
    rules: dict[str, Any] | None = None,
    machine_key: str | None = None,
) -> list[HyenaHit]:
    cfg = rules or load_hyena_rules()
    machines: dict[str, Any] = cfg.get("machines") or {}
    hits: list[HyenaHit] = []

    for mk, machine_cfg in machines.items():
        if machine_key and mk != machine_key:
            continue
        if not _matches_machine(ctx, machine_cfg):
            continue
        for rule in machine_cfg.get("notify_rules") or []:
            if str(rule.get("id", "")).startswith("example_"):
                continue
            hit = _eval_notify_rule(rule, ctx)
            if hit:
                hits.append(_attach_machine(hit, mk))
        from slot_analyzer.hyena_manual_ext import evaluate_history_combo_auto

        auto_combo = evaluate_history_combo_auto(ctx, machine_cfg, machine_key=mk)
        if auto_combo:
            hits.append(_attach_machine(auto_combo, mk))
        for rule in machine_cfg.get("partial_rules") or []:
            hit = _eval_partial_bands(rule, ctx) or _eval_partial_when(rule, ctx)
            if hit:
                hits.append(_attach_machine(hit, mk))
        for rule in machine_cfg.get("visual_rules") or []:
            hit = _eval_visual_rule(rule, ctx)
            if hit:
                hits.append(_attach_machine(hit, mk))
    return hits


def evaluate_approaches(
    ctx: MachineContext,
    *,
    rules: dict[str, Any] | None = None,
    machine_key: str | None = None,
    window_g: int = 100,
) -> list[HyenaHit]:
    """最終Gがあと window_g 以内で条件入りそうな自動/部分ルールを返す."""
    if ctx.final_game is None or window_g <= 0:
        return []
    current = evaluate_machine(ctx, rules=rules, machine_key=machine_key)
    current_ids = {h.rule_id for h in current if h.status != "visual"}
    boosted = replace(ctx, final_game=int(ctx.final_game) + int(window_g))
    boosted_hits = evaluate_machine(boosted, rules=rules, machine_key=machine_key)
    out: list[HyenaHit] = []
    for hit in boosted_hits:
        if hit.status == "visual":
            continue
        if hit.rule_id in current_ids:
            continue
        out.append(
            replace(
                hit,
                status="approach",
                label=f"接近 {hit.label}",
                final_game=ctx.final_game,
                reason=f"あと{window_g}G以内",
            )
        )
    return out


def evaluate_high_ev_approaches(
    ctx: MachineContext,
    *,
    rules: dict[str, Any] | None = None,
    machine_key: str | None = None,
    base_window: int = 100,
    wide_window: int = 180,
    min_payout: float = 108.0,
) -> list[HyenaHit]:
    """高期待値ルールだけ、必要なら広い窓で接近検知."""
    from slot_analyzer.hyena_payout_display import (
        approach_window_for_hit,
        is_thick_approach_hit,
    )

    wide_hits = evaluate_approaches(
        ctx,
        rules=rules,
        machine_key=machine_key,
        window_g=wide_window,
    )
    out: list[HyenaHit] = []
    for hit in wide_hits:
        # label は「接近 …」付きなので、判定用に外す
        probe = replace(hit, label=hit.label.replace("接近 ", "", 1))
        if not is_thick_approach_hit(probe, min_payout=min_payout):
            continue
        need = approach_window_for_hit(probe, base=base_window, wide=wide_window)
        if need < wide_window:
            narrow = {
                h.rule_id
                for h in evaluate_approaches(
                    ctx,
                    rules=rules,
                    machine_key=machine_key,
                    window_g=need,
                )
            }
            if hit.rule_id not in narrow:
                continue
            hit = replace(hit, reason=f"あと{need}G以内")
        out.append(hit)
    return out


def format_hyena_message(
    shop_name: str,
    hits: list[HyenaHit],
    *,
    business_date: str | None = None,
    idle_dais: set[str] | None = None,
) -> str:
    auto_hits = [h for h in hits if h.status != "visual"]
    visual_hits = [h for h in hits if h.status == "visual"]
    auto_groups = group_hits_by_machine(auto_hits, sort_key=_hit_sort_key)
    visual_groups = group_hits_by_machine(visual_hits, sort_key=_hit_sort_key)
    all_groups = merge_hit_groups(auto_groups, visual_groups)
    idle_dais = {str(d) for d in (idle_dais or set())}

    lines = [
        f"**{shop_name}** `{business_date}` {__import__('datetime').datetime.now():%H:%M} · {len(all_groups)}台",
        "",
    ]

    if all_groups:
        lines.append("**候補**")
        for group in all_groups[:10]:
            block = format_machine_block(group)
            if block and str(group[0].cd_dai) in idle_dais:
                block[0] = block[0] + " · 空き候補"
            lines.extend(block)
            lines.append("")
        if len(all_groups) > 10:
            lines.append(f"…他{len(all_groups) - 10}台")
            lines.append("")

    lines.append("※見て=液晶確認 / S>A>B>C=優先(S本命) / 精密は `/hyena`")
    return "\n".join(lines)
