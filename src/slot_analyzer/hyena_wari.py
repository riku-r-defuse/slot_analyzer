"""現場入力から機械割ルールを照合する（京一などデータ非公開店向け）.

台のデータカウンタで見た値（現在G・スルー・差枚など）を入力し、
登録済みハイエナルールに照合して機械割を返す。
"""
from __future__ import annotations

from typing import Any

from slot_analyzer.hyena_eval import (
    HyenaHit,
    MachineContext,
    evaluate_approaches,
    evaluate_machine,
)
from slot_analyzer.hyena_payout_display import hit_display_sort_key
from slot_analyzer.hyena_rules import load_hyena_rules

# /wari で選べる機種（Discordの選択肢は25個まで）
MACHINE_LABELS: dict[str, str] = {
    "million_god_kiseki": "ミリオンゴッド 神々の軌跡",
    "hokuto_tenseisyo2": "北斗 転生の章2",
    "kabaneri_kaimon": "カバネリ 海門決戦",
    "sao2_online2": "ソードアート・オンラインII",
    "biohazard_re3": "バイオハザードRE:3",
    "shinuchi_yoshimune": "真打吉宗",
    "sengoku_otome5": "戦国乙女5",
    "koukaku_shell": "攻殻機動隊",
    "tokyo_ghoul": "東京喰種",
    "tokyo_revengers": "東京リベンジャーズ",
    "kaguya_love_war": "かぐや様",
    "gundam_unicorn_kakusei_drive": "ガンダムUC覚醒",
    "karakuri_circus2": "からくりサーカス2",
    "enen_fireforce2": "炎炎ノ消防隊2",
    "monkey_turn_v": "モンキーターンV",
    "valvrave2": "革命機ヴァルヴレイヴ2",
    "nangoku_sp": "南国育ちSPECIAL",
    "okidoki_gold": "沖ドキ!GOLD",
    "okidoki_duo": "沖ドキ!DUO(アンコール)",
    "monhan_rise": "モンハンライズ",
    "bigdream": "ビッグドリーム",
    "takt_op_destiny": "タクトオーパス",
    "toaru_index2": "とある魔術の禁書目録2",
    "tondemo_skill": "とんでもスキル(とんスキ)",
    "street_fighter6": "ストリートファイター6(スト6)",
}


def build_field_context(
    machine_key: str,
    *,
    final_game: int | None = None,
    diff_coins: int | None = None,
    reg_through: int | None = None,
    prev_payout: int | None = None,
    prev_g: int | None = None,
    rules: dict[str, Any] | None = None,
) -> MachineContext | None:
    """入力値から評価用コンテキストを作る（機種が無ければ None）."""
    cfg = rules or load_hyena_rules()
    mcfg = (cfg.get("machines") or {}).get(machine_key)
    if not isinstance(mcfg, dict):
        return None
    names = [str(n) for n in (mcfg.get("match_name_any") or []) if n]
    name = names[0] if names else machine_key
    return MachineContext(
        cd_dai="現場",
        machine_name=name,
        final_game=final_game,
        diff_coins=diff_coins,
        reg_through_count=reg_through,
        prev_at_payout_proxy=prev_payout,
        prev_at_zone_g_proxy=prev_g,
    )


def check_wari(
    machine_key: str,
    *,
    final_game: int | None = None,
    diff_coins: int | None = None,
    reg_through: int | None = None,
    prev_payout: int | None = None,
    prev_g: int | None = None,
    approach_window_g: int = 100,
) -> tuple[list[HyenaHit], list[HyenaHit], list[HyenaHit]]:
    """(自動ヒット, 要目視ヒット, 接近) を返す."""
    cfg = load_hyena_rules()
    ctx = build_field_context(
        machine_key,
        final_game=final_game,
        diff_coins=diff_coins,
        reg_through=reg_through,
        prev_payout=prev_payout,
        prev_g=prev_g,
        rules=cfg,
    )
    if ctx is None:
        return [], [], []
    hits = evaluate_machine(ctx, rules=cfg, machine_key=machine_key)
    auto = sorted(
        [h for h in hits if h.status != "visual"], key=hit_display_sort_key
    )
    visual = sorted(
        [h for h in hits if h.status == "visual"], key=hit_display_sort_key
    )
    approaches: list[HyenaHit] = []
    if final_game is not None:
        approaches = sorted(
            evaluate_approaches(
                ctx, rules=cfg, machine_key=machine_key, window_g=approach_window_g
            ),
            key=hit_display_sort_key,
        )
    return auto, visual, approaches


def _input_summary(
    final_game: int | None,
    diff_coins: int | None,
    reg_through: int | None,
    prev_payout: int | None,
    prev_g: int | None,
) -> str:
    parts = []
    parts.append(f"現在G {final_game}" if final_game is not None else "G未入力")
    if diff_coins is not None:
        parts.append(f"差枚{diff_coins}")
    if reg_through is not None:
        parts.append(f"スルー{reg_through}")
    if prev_payout is not None:
        parts.append(f"前回出玉{prev_payout}")
    if prev_g is not None:
        parts.append(f"前回当選G{prev_g}")
    return " / ".join(parts)


def _hit_line(h: HyenaHit) -> str:
    payout = h.payout_pct
    p_part = f"{payout:.0f}%" if isinstance(payout, (int, float)) else (h.payout_hint or "?%")
    yame = f"（ヤメ: {h.yame}）" if h.yame else ""
    return f"- {p_part} {h.label}{yame}"


def format_wari_message(
    machine_key: str,
    *,
    final_game: int | None = None,
    diff_coins: int | None = None,
    reg_through: int | None = None,
    prev_payout: int | None = None,
    prev_g: int | None = None,
    max_rows: int = 6,
) -> str:
    """スマホ向け機械割チェック結果."""
    label = MACHINE_LABELS.get(machine_key, machine_key)
    auto, visual, approaches = check_wari(
        machine_key,
        final_game=final_game,
        diff_coins=diff_coins,
        reg_through=reg_through,
        prev_payout=prev_payout,
        prev_g=prev_g,
    )
    lines = [f"**機械割チェック** {label}"]
    lines.append(
        f"入力: {_input_summary(final_game, diff_coins, reg_through, prev_payout, prev_g)}"
    )
    lines.append("")
    if auto:
        lines.append("__条件合致（この割で打てる）__")
        for h in auto[:max_rows]:
            lines.append(_hit_line(h))
    if visual:
        lines.append("__要目視（着席して液晶確認）__")
        for h in visual[: max(1, max_rows - len(auto))]:
            lines.append(_hit_line(h))
    if approaches:
        lines.append("__接近（あと~100Gで条件入り）__")
        for h in approaches[:3]:
            lines.append(_hit_line(h))
    if not auto and not visual and not approaches:
        lines.append("条件合致なし → 拾わない")
    lines.append("")
    lines.append("※未入力の項目は判定に使っていない（入れるほど正確）")
    return "\n".join(lines)
