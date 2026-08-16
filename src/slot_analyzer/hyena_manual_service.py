"""手入力確認の実行（CLI / Discord Bot 共通）."""
from __future__ import annotations

from datetime import date

from slot_analyzer.config import load_config
from slot_analyzer.discord_notify import send_discord_message
from slot_analyzer.hyena_fetch import resolve_machine_key
from slot_analyzer.hyena_eval import MachineContext
from slot_analyzer.hyena_manual import ManualInput, evaluate_manual, format_manual_result
from slot_analyzer.hyena_pending import PendingCandidate, load_pending_candidate
from slot_analyzer.hyena_reset import detect_is_reset_for_notify


def _normalize_dai(cd_dai: str) -> str:
    text = cd_dai.strip()
    if text.isdigit():
        return text.zfill(4)
    return text


def resolve_context(
    shop_key: str,
    cd_dai: str,
    business_date: date | None = None,
) -> tuple[MachineContext, str, str] | None:
    """Pending → SQLite の順で台コンテキストを復元."""
    biz = business_date or date.today()
    cd_dai = _normalize_dai(cd_dai)
    pending = load_pending_candidate(shop_key, cd_dai, biz)
    if pending:
        return pending.to_context(), pending.machine_key, pending.business_date

    cached = load_cached_details(shop_key, [cd_dai], biz)
    record = cached.get(cd_dai)
    if record is None and cd_dai.lstrip("0") != cd_dai:
        cached = load_cached_details(shop_key, [cd_dai.lstrip("0")], biz)
        record = cached.get(cd_dai.lstrip("0"))
    if record is None:
        return None
    ctx = MachineContext(
        cd_dai=cd_dai,
        machine_name=record.machine_name,
        final_game=record.final_game,
        diff_coins=record.diff_coins,
        fg_new=record.fg_new,
        is_reset=detect_is_reset_for_notify(
            shop_key,
            cd_dai,
            record.business_date,
            total_g=record.total_g,
            fg_new=record.fg_new,
            cd_kisyu=record.cd_kisyu,
            machine_name=record.machine_name,
            days_since_first=getattr(record, "days_since_first", None),
            install_date=getattr(record, "install_date", None),
            first_hit_game=getattr(record, "first_hit_game_proxy", None),
            first_cz_hit_game=getattr(record, "first_cz_hit_game_proxy", None),
            first_at_hit_game=getattr(record, "first_at_hit_game_proxy", None),
            first_reg_hit_game=getattr(record, "first_reg_hit_game_proxy", None),
        ),
        cd_kisyu=record.cd_kisyu,
        prev_at_payout_proxy=record.prev_at_payout_proxy,
        prev_at_zone_g_proxy=record.prev_at_zone_g_proxy,
        prev_at_ren_proxy=record.prev_at_ren_proxy,
        prev_prev_at_payout_proxy=getattr(record, "prev_prev_at_payout_proxy", None),
        prev_prev_at_zone_g_proxy=getattr(record, "prev_prev_at_zone_g_proxy", None),
        prev_prev_prev_at_payout_proxy=getattr(record, "prev_prev_prev_at_payout_proxy", None),
        prev_prev_prev_at_zone_g_proxy=getattr(record, "prev_prev_prev_at_zone_g_proxy", None),
        reg_through_count=getattr(record, "reg_through_count", None),
        last_nmk_status=getattr(record, "last_nmk_status", None),
        prev_at_kakenuke_flag=getattr(record, "prev_at_kakenuke_flag", None),
        upper_entry_count_proxy=getattr(record, "upper_entry_count_proxy", None),
        kokuen_absorb_count=getattr(record, "kokuen_absorb_count", None),
        is_shortened_proxy=getattr(record, "is_shortened_proxy", None),
        final_upper_payout_proxy=getattr(record, "final_upper_payout_proxy", None),
        cycle_1_reached_proxy=getattr(record, "cycle_1_reached_proxy", None),
        cycle_2_reached_proxy=getattr(record, "cycle_2_reached_proxy", None),
    )
    machine_key = resolve_machine_key(
        cd_kisyu=record.cd_kisyu,
        machine_name=record.machine_name,
    ) or "million_god_kiseki"
    return ctx, machine_key, record.business_date.isoformat()


def run_manual_check(
    shop_key: str,
    cd_dai: str,
    manual: ManualInput,
    *,
    business_date: date | None = None,
    discord_channel: str | None = None,
    notify: bool = True,
) -> tuple[list, str]:
    config = load_config()
    shop = config.shops.get(shop_key)
    if shop is None:
        raise ValueError(f"Unknown shop: {shop_key}")

    resolved = resolve_context(shop_key, cd_dai, business_date)
    if resolved is None:
        raise ValueError(f"台{cd_dai} のデータが見つかりません（pending/SQLite）")

    ctx, machine_key, biz_str = resolved
    hits = evaluate_manual(ctx, manual, machine_key=machine_key)
    message = format_manual_result(
        shop.name,
        cd_dai,
        hits,
        manual=manual,
        business_date=biz_str,
    )
    if notify and discord_channel:
        send_discord_message(message, channel=discord_channel)
    return hits, message
