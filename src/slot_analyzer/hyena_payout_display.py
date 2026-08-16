"""機械割（期待値%）の通知表示."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace
from typing import Any, Iterable

_PCT_IN_LABEL = re.compile(r"（\s*[\d.]+\s*%[^）]*）")
_TIER_IN_LABEL = re.compile(r"【([SABCDE])】")
_VISUAL_TIER_IN_LABEL = re.compile(r"【要目視[/]?([SABCDE])?】")
_PRIORITY_JP = {"high": "高", "medium": "中", "low": "低"}
_TIER_RANK = {"S": 0, "A": 1, "B": 2, "C": 3, "D": 4, "E": 5}

# 機種ごとに通知へ載せるフィールド（それ以外はノイズ）
_CORE = frozenset(
    {
        "final_game",
        "total_g",
        "diff_coins",
        "prev_at_payout_proxy",
        "prev_at_zone_g_proxy",
        "prev_at_ren_proxy",
        "prev_prev_at_payout_proxy",
        "prev_prev_at_zone_g_proxy",
        "prev_prev_prev_at_payout_proxy",
        "prev_prev_prev_at_zone_g_proxy",
    }
)
_THROUGH = frozenset({"reg_through_count", "last_nmk_status"})
_KABANERI = frozenset(
    {
        "kokuen_absorb_count",
        "is_shortened_proxy",
        "final_upper_payout_proxy",
        "cycle_1_reached_proxy",
        "cycle_2_reached_proxy",
        "upper_entry_count_proxy",
        "prev_at_kakenuke_flag",
    }
)
_KAGUYA = frozenset({"kaguya_reg_through", "kaguya_cz_through"})
_OTOME = frozenset({"upper_entry_count_proxy"})

_MACHINE_FIELDS: dict[str, frozenset[str]] = {
    "million_god_kiseki": _CORE,
    "hokuto_tenseisyo2": _CORE,
    "sao2_online2": (_CORE | _THROUGH) - frozenset({"prev_at_ren_proxy"}),
    "karakuri_circus2": _CORE | _THROUGH,
    "tokyo_ghoul": _CORE | _THROUGH,
    "gundam_unicorn_kakusei_drive": _CORE | _THROUGH,
    "shinuchi_yoshimune": _CORE | _THROUGH,
    "koukaku_shell": _CORE | _THROUGH,
    "kabaneri_kaimon": _CORE | _THROUGH | _KABANERI,
    "sengoku_otome5": _CORE | _THROUGH | _OTOME,
    "sengoku_collection6": _CORE | frozenset({"day_trough_diff_coins"}),
    "bigdream": _CORE | _THROUGH | frozenset({"ball_gap_g_proxy"}),
    "street_fighter6": _CORE | _THROUGH | frozenset({"day_peak_diff_coins"}),
    "kaguya_love_war": frozenset({"final_game", "diff_coins"}) | _KAGUYA,
    "tokyo_revengers": _CORE | _THROUGH,
    "monkey_turn_v": _CORE | _THROUGH,
    "enen_fireforce2": _CORE | _THROUGH,
    "biohazard_re3": _CORE | _THROUGH | _OTOME,
    "god_eater_resurrection": _CORE,
    "monogatari": _CORE,
}

_SHORT_NAME: dict[str, str] = {
    "million_god_kiseki": "ゴッド",
    "hokuto_tenseisyo2": "北斗",
    "sao2_online2": "SAO2",
    "karakuri_circus2": "からくり",
    "tokyo_ghoul": "グール",
    "gundam_unicorn_kakusei_drive": "UC2",
    "kabaneri_kaimon": "海門",
    "sengoku_otome5": "乙女5",
    "sengoku_collection6": "戦国6",
    "shinuchi_yoshimune": "吉宗",
    "koukaku_shell": "攻殻",
    "kaguya_love_war": "かぐや",
    "tokyo_revengers": "東リベ",
    "monkey_turn_v": "モンキー",
    "enen_fireforce2": "炎炎2",
    "biohazard_re3": "バイオRE3",
    "bigdream": "ビッグドリーム",
    "street_fighter6": "スト6",
    "god_eater_resurrection": "GE",
    "monogatari": "化物語",
}

# 液晶確認が本命の機種 → 通知でも要目視を先に出す
_VISUAL_FIRST_MACHINES = frozenset(
    {
        "kabaneri_kaimon",
        "tokyo_revengers",
        "koukaku_shell",
        "kaguya_love_war",
    }
)


def extract_tier_from_label(label: str) -> str | None:
    match = _VISUAL_TIER_IN_LABEL.search(label)
    if match and match.group(1):
        return match.group(1)
    match = _TIER_IN_LABEL.search(label)
    return match.group(1) if match else None


def strip_tier_from_label(label: str) -> str:
    label = _VISUAL_TIER_IN_LABEL.sub("", label)
    return _TIER_IN_LABEL.sub("", label).strip()


def tier_rank_from_label(label: str) -> int:
    tier = extract_tier_from_label(label)
    if tier is None:
        return 9
    return _TIER_RANK.get(tier, 9)


# 運用Bの既定しきい値（Discord本通知・停止）
DEFAULT_MIN_PAYOUT = 108.0
# 【S】のみ min_payout 未満でも通す下限（上位後など）。【A】104%は切る
TIER_S_FLOOR_PAYOUT = 104.0
# 旧名互換
TIER_SA_FLOOR_PAYOUT = TIER_S_FLOOR_PAYOUT


def is_high_ev_hit(
    hit: Any,
    *,
    min_payout: float = DEFAULT_MIN_PAYOUT,
    include_high_priority: bool = False,
) -> bool:
    """厚い期待値判定（運用Bと同じ actionable 基準）."""
    del include_high_priority  # 互換のため残す
    return is_actionable_hyena_hit(hit, min_payout=min_payout)


def is_actionable_hyena_hit(
    hit: Any,
    *,
    min_payout: float = DEFAULT_MIN_PAYOUT,
) -> bool:
    """運用B: 通知してよい厚い台だけ.

    - 機械割 min_payout（既定108%）以上
    - 【S】のみ 104% 以上なら通す（上位後など）。【A】104%は切る
    - 機械割不明は 【S】のみ
    - 要目視は通知しない
    """
    if getattr(hit, "status", "") == "visual":
        return False
    pct = getattr(hit, "payout_pct", None)
    tier = extract_tier_from_label(str(getattr(hit, "label", "") or ""))
    if pct is not None and float(pct) >= float(min_payout):
        return True
    if tier == "S":
        if pct is None:
            return True
        return float(pct) >= TIER_S_FLOOR_PAYOUT
    return False


def is_thick_approach_hit(
    hit: Any,
    *,
    min_payout: float = DEFAULT_MIN_PAYOUT,
) -> bool:
    """接近通知用: 機械割 min_payout（既定108%）以上のみ。S例外なし・要目視なし."""
    if getattr(hit, "status", "") == "visual":
        return False
    pct = getattr(hit, "payout_pct", None)
    return pct is not None and float(pct) >= float(min_payout)


def approach_window_for_hit(hit: Any, *, base: int = 100, wide: int = 180) -> int:
    """高% / S帯は接近ウィンドウを広げて移動時間を稼ぐ."""
    pct = getattr(hit, "payout_pct", None)
    tier = extract_tier_from_label(str(getattr(hit, "label", "") or ""))
    if tier == "S" or (pct is not None and float(pct) >= 115.0):
        return wide
    if tier == "A" or (pct is not None and float(pct) >= DEFAULT_MIN_PAYOUT):
        return max(base, 150)
    return base


def hit_display_sort_key(hit: Any, *, include_dai: bool = False) -> tuple:
    """自動→要目視 → 優先帯(S→E) → 機械割降順."""
    visual_rank = 1 if getattr(hit, "status", "") == "visual" else 0
    pct = hit.payout_pct if hit.payout_pct is not None else -1.0
    key = (visual_rank, tier_rank_from_label(str(getattr(hit, "label", "") or "")), -pct)
    if include_dai:
        return (*key, str(getattr(hit, "cd_dai", "")))
    return key


_PRIORITY_BADGE_JP = {"high": "A", "medium": "B", "low": "C"}
_STRIP_CHECK_MARKER = re.compile(r"^[①②③④⑤⑥⑦⑧⑨⑩]\s*")
_DETAIL_INDENT = "    "
_GENERIC_REASONS = frozenset(
    {
        "着いたら液晶を確認。見えなければスルーでOK",
        "条件付き候補。通知の確認項目を見てから打つ",
        "ネット条件だけで打ってよい帯",
        "手入力の条件が揃えば打ってよい帯",
    }
)
_MAX_GUIDE_LINES = 4
_DEFAULT_MAX_RULES = 2
# 通知の「早見」ブロック（現場チートシート）。慣れたらオフでよい
_SHOW_ON_SITE_GUIDE = False


def format_priority_badge(hit: Any) -> str:
    """短い帯表示（見てB / S など）.

    S>A>B>C>D>E = 優先度（Sが本命）。
    「見て」付き = 液晶確認しないと打つか決められない。
    """
    tier = extract_tier_from_label(hit.label)
    visual = getattr(hit, "status", "") == "visual"
    if tier:
        return f"見て{tier}" if visual else tier
    if visual:
        return "見て"
    priority = str(getattr(hit, "priority", "") or "")
    return _PRIORITY_BADGE_JP.get(priority, "―")


def format_priority_display(hit: Any) -> str:
    """後方互換: format_priority_badge と同じ。"""
    return format_priority_badge(hit)


def payout_fields_from_rule(rule: dict[str, Any]) -> tuple[float | None, str | None]:
    """ルール YAML から数値%と自動通知用ヒントを抽出."""
    pct: float | None = None
    if rule.get("ev_pct") is not None:
        pct = float(rule["ev_pct"])
    elif rule.get("payout_pct") is not None:
        pct = float(rule["payout_pct"])
    elif rule.get("ev_over") is not None:
        pct = round(float(rule["ev_over"]) * 100, 1)

    explicit_hint = rule.get("payout_hint")
    if explicit_hint:
        return pct, str(explicit_hint)
    if pct is not None:
        return pct, None

    rule_id = str(rule.get("id", ""))
    label = str(rule.get("discord_label") or rule.get("description") or "")
    assume = str(rule.get("assume") or "")

    if "final_g_conservative" in rule_id or "final_g_standard" in rule_id:
        return None, "104%ライン"
    if "v_unverified" in assume or "V確認" in label:
        return None, "104%・V要確認"
    if "reset_106" in rule_id or "106" in label:
        return None, "106%ライン"
    if "reset_104" in rule_id or "104" in label or "conservative" in rule_id:
        return None, "104%ライン"
    if "120" in label or "135" in label or "hikikaeshi" in rule_id:
        return None, "120%+"
    if rule.get("status") == "partial":
        return None, "104%ライン"
    return None, None


def strip_pct_from_label(label: str) -> str:
    return _PCT_IN_LABEL.sub("", label).strip()


def format_auto_payout_tag(hit: Any) -> str:
    """watch 自動通知: 機械割は実数優先で表示."""
    # 要目視は「あればこの%」なので確定っぽくしない
    if getattr(hit, "status", "") == "visual":
        if hit.payout_pct is not None:
            return f"あれば~{hit.payout_pct:g}%"
        if hit.payout_hint:
            return f"あれば~{hit.payout_hint}"
        return "要確認"
    if hit.payout_pct is not None:
        return f"機械割{hit.payout_pct:g}%"
    if hit.payout_hint:
        return f"機械割{hit.payout_hint}"
    if hit.status == "partial" or hit.manual_check:
        return "機械割104%ライン"
    return "機械割―"


def format_precision_payout_badge(hit: Any) -> str:
    """/hyena 精密結果: 機械割を先頭に大きく."""
    if hit.payout_pct is not None:
        return f"【{hit.payout_pct:g}%】"
    if hit.payout_hint:
        return f"【{hit.payout_hint}】"
    if hit.status == "manual":
        return "【104%ライン】"
    return ""


def short_machine_name(hit: Any) -> str:
    key = getattr(hit, "machine_key", "") or ""
    if key in _SHORT_NAME:
        return _SHORT_NAME[key]
    name = getattr(hit, "machine_name", "") or ""
    for needle, short in (
        ("ミリオンゴッド", "ゴッド"),
        ("ﾐﾘｵﾝｺﾞｯﾄﾞ", "ゴッド"),
        ("神々の軌跡", "ゴッド"),
        ("北斗", "北斗"),
        ("ソードアート", "SAO2"),
        ("からくり", "からくり"),
        ("東京喰種", "グール"),
        ("ユニコーン", "UC2"),
        ("カバネリ", "海門"),
        ("海門", "海門"),
        ("乙女5", "乙女5"),
        ("吉宗", "吉宗"),
        ("攻殻", "攻殻"),
        ("かぐや", "かぐや"),
    ):
        if needle in name:
            return short
    return name[:12] if name else "不明"


def _allowed_fields(machine_key: str) -> frozenset[str]:
    return _MACHINE_FIELDS.get(machine_key) or (_CORE | _THROUGH)


def format_current_g(final_game: Any) -> str | None:
    """天井判定用の現在G（最終スタート）を現場向け表記にする."""
    if final_game is None:
        return None
    try:
        return f"現在G {int(final_game)}"
    except (TypeError, ValueError):
        return None


def format_hit_stats(hit: Any, *, include_final_game: bool = True) -> str:
    """機種に必要なステータスだけを / 区切りで返す.

    final_game は現場の「今のG」（最終スタート）。
    total_g は当日累計なので累計Gと書く。
    """
    allowed = _allowed_fields(getattr(hit, "machine_key", "") or "")
    parts: list[str] = []
    if include_final_game and "final_game" in allowed and hit.final_game is not None:
        g = format_current_g(hit.final_game)
        if g:
            parts.append(g)
    if "total_g" in allowed and getattr(hit, "total_g", None) is not None:
        parts.append(f"累計G {hit.total_g}")
    if "diff_coins" in allowed and hit.diff_coins is not None:
        parts.append(f"差枚{hit.diff_coins}")
    if "prev_at_payout_proxy" in allowed and hit.prev_at_payout_proxy is not None:
        parts.append(f"前回AT出玉~{hit.prev_at_payout_proxy}")
    if "prev_at_zone_g_proxy" in allowed and hit.prev_at_zone_g_proxy is not None:
        parts.append(f"前回当選G~{hit.prev_at_zone_g_proxy}")
    if (
        "prev_prev_at_payout_proxy" in allowed
        and getattr(hit, "prev_prev_at_payout_proxy", None) is not None
    ):
        parts.append(f"前々回出玉~{hit.prev_prev_at_payout_proxy}")
    if (
        "prev_prev_at_zone_g_proxy" in allowed
        and getattr(hit, "prev_prev_at_zone_g_proxy", None) is not None
    ):
        parts.append(f"前々回当選G~{hit.prev_prev_at_zone_g_proxy}")
    if (
        "prev_prev_prev_at_zone_g_proxy" in allowed
        and getattr(hit, "prev_prev_prev_at_zone_g_proxy", None) is not None
    ):
        parts.append(f"3回前当選G~{hit.prev_prev_prev_at_zone_g_proxy}")
    if (
        "day_trough_diff_coins" in allowed
        and getattr(hit, "day_trough_diff_coins", None) is not None
        and hit.diff_coins is not None
    ):
        recovered = int(hit.diff_coins) - int(hit.day_trough_diff_coins)
        if recovered < 0:
            recovered = 0
        parts.append(f"凹み回復{recovered}枚")
    if (
        "day_peak_diff_coins" in allowed
        and getattr(hit, "day_peak_diff_coins", None) is not None
    ):
        parts.append(f"ピーク差枚{hit.day_peak_diff_coins}")
    if (
        "ball_gap_g_proxy" in allowed
        and getattr(hit, "ball_gap_g_proxy", None) is not None
    ):
        parts.append(f"ボール間~{hit.ball_gap_g_proxy}G")
    if "prev_at_ren_proxy" in allowed and getattr(hit, "prev_at_ren_proxy", None) is not None:
        parts.append(f"連荘{hit.prev_at_ren_proxy}")
    if "reg_through_count" in allowed and getattr(hit, "reg_through_count", None) is not None:
        parts.append(f"REGスルー{hit.reg_through_count}")
    if "kaguya_reg_through" in allowed and getattr(hit, "kaguya_reg_through", None) is not None:
        parts.append(f"かぐやREG{hit.kaguya_reg_through}")
    if "kaguya_cz_through" in allowed and getattr(hit, "kaguya_cz_through", None) is not None:
        parts.append(f"かぐやCZ{hit.kaguya_cz_through}")
    if "kokuen_absorb_count" in allowed and getattr(hit, "kokuen_absorb_count", None):
        count = int(hit.kokuen_absorb_count)
        if count > 0:
            parts.append(f"黒煙吸収{count}")
    if "is_shortened_proxy" in allowed and getattr(hit, "is_shortened_proxy", None) is True:
        parts.append("短縮")
    if (
        "final_upper_payout_proxy" in allowed
        and getattr(hit, "final_upper_payout_proxy", None) is not None
    ):
        upper = int(hit.final_upper_payout_proxy)
        if upper > 0:
            parts.append(f"最終上位後~{upper}")
    if "cycle_1_reached_proxy" in allowed and getattr(hit, "cycle_1_reached_proxy", None) is True:
        parts.append("1周期到達")
    if "cycle_2_reached_proxy" in allowed and getattr(hit, "cycle_2_reached_proxy", None) is True:
        parts.append("2周期到達")
    if "upper_entry_count_proxy" in allowed and getattr(hit, "upper_entry_count_proxy", None):
        count = int(hit.upper_entry_count_proxy)
        if count > 0:
            if getattr(hit, "machine_key", None) == "biohazard_re3":
                parts.append("上位AT後proxy")
            else:
                parts.append(f"上位突入{count}")
    if "prev_at_kakenuke_flag" in allowed and getattr(hit, "prev_at_kakenuke_flag", None) is True:
        parts.append("駆け抜け")
    if "last_nmk_status" in allowed and getattr(hit, "last_nmk_status", None):
        parts.append(f"直近{hit.last_nmk_status}")
    return " / ".join(parts)


def format_auto_hit_line(hit: Any) -> str:
    """後方互換: 1ヒット1行（グループ化しない経路向け）."""
    stat = format_hit_stats(hit)
    short = short_machine_name(hit)
    badge = format_priority_badge(hit)
    payout_part = format_auto_payout_tag(hit)
    label = humanize_rule_label(hit)
    return (
        f"- [{badge}] {payout_part} | 台{hit.cd_dai} {short}: "
        f"{stat} → {label}"
    )


_MACHINE_MAX_RULES: dict[str, int] = {
    "tokyo_revengers": 4,
    "kabaneri_kaimon": 3,
    "koukaku_shell": 3,
}


def format_reason_line(hit: Any) -> str | None:
    """初心者向け・なぜ打つかの一言."""
    reason = getattr(hit, "reason", None)
    if not reason:
        return None
    text = str(reason).strip()
    if not text or text in _GENERIC_REASONS:
        return None
    return f"{_DETAIL_INDENT}理由: {text}"


def _clean_manual_check_text(text: str) -> str:
    return _STRIP_CHECK_MARKER.sub("", str(text)).strip()


def format_manual_check_lines(hit: Any, *, max_lines: int | None = None) -> list[str]:
    """現場確認チェックリスト（番号付き）."""
    checks = list(hit.manual_check or ())
    if max_lines is not None:
        checks = checks[:max_lines]
    if not checks:
        return []
    prefix = "見る" if getattr(hit, "status", "") == "visual" else "確認"
    lines: list[str] = []
    for i, check in enumerate(checks, 1):
        text = _clean_manual_check_text(check)
        if len(checks) == 1:
            lines.append(f"{_DETAIL_INDENT}{prefix}: {text}")
        else:
            lines.append(f"{_DETAIL_INDENT}{prefix}{i}: {text}")
    machine = getattr(hit, "machine_key", "") or ""
    if getattr(hit, "status", "") == "visual" and machine == "tokyo_revengers":
        dai = getattr(hit, "cd_dai", "")
        lines.append(
            f"{_DETAIL_INDENT}入力: `hyena_manual_check.py --dai {dai} "
            f"--cycle-pt 160 --exit at --green-stage no`"
        )
    return lines


_MACHINE_LABEL_PREFIX: dict[str, str] = {
    "million_god_kiseki": "ゴッド ",
    "hokuto_tenseisyo2": "北斗 ",
    "sao2_online2": "SAO2 ",
    "karakuri_circus2": "からくり ",
    "tokyo_ghoul": "グール ",
    "gundam_unicorn_kakusei_drive": "UC2 ",
    "kabaneri_kaimon": "海門 ",
    "sengoku_otome5": "乙女5 ",
    "shinuchi_yoshimune": "吉宗 ",
    "koukaku_shell": "攻殻 ",
    "kaguya_love_war": "かぐや ",
    "tokyo_revengers": "東リベ ",
    "monkey_turn_v": "モンキー ",
    "enen_fireforce2": "炎炎2 ",
}

_ASSUME_SHORT: dict[str, str] = {
    "prev_trigger_not_aka7": "非赤7仮定",
}


def humanize_rule_label(hit: Any) -> str:
    """現場向けにルール名を短くする."""
    label = strip_tier_from_label(str(hit.label or ""))
    label = re.sub(r"（\d+%[^）]*）", "", label)
    label = re.sub(r"\(\d+%[^）]*\)", "", label)
    label = label.replace("（かなり甘い）", "").replace("（非短縮）", "")
    label = label.replace("（104%over）", "").replace("（105%over）", "").replace("（110%over）", "")
    label = re.sub(r"\s+", " ", label).strip(" ・")
    prefix = _MACHINE_LABEL_PREFIX.get(getattr(hit, "machine_key", "") or "", "")
    if prefix and label.startswith(prefix):
        label = label[len(prefix) :]
    for raw, short in _ASSUME_SHORT.items():
        label = label.replace(f"（{raw}・未確認）", f"（{short}）")
        label = label.replace(raw, short)
    if label == hit.rule_id or not label.strip():
        return str(hit.rule_id).replace("_", " ")
    return label


def dedupe_hits_for_display(hits: list[Any]) -> list[Any]:
    """Hist proxy 等の重複ルールを1本にまとめる."""
    if len(hits) <= 1:
        return hits
    primary = [h for h in hits if not str(h.rule_id).endswith("_hist_proxy")]
    hist = [h for h in hits if str(h.rule_id).endswith("_hist_proxy")]
    if not primary or not hist:
        return hits
    extra_checks: list[str] = []
    for h in hist:
        extra_checks.extend(h.manual_check)
    if not extra_checks:
        return primary
    merged: list[Any] = []
    for i, h in enumerate(primary):
        if i == 0:
            checks = tuple(dict.fromkeys([*h.manual_check, *extra_checks]))
            merged.append(replace(h, manual_check=checks))
        else:
            merged.append(h)
    return merged


def format_rule_line(hit: Any) -> str:
    """グループ内のルール1行（帯・機械割・ラベル）."""
    badge = format_priority_badge(hit)
    payout_part = format_auto_payout_tag(hit)
    label = humanize_rule_label(hit)
    return f"• {badge} {payout_part}｜{label}"


def format_machine_block(hits: list[Any], *, max_rules: int | None = None) -> list[str]:
    """同一台のヒットを1ブロックにまとめる."""
    if not hits:
        return []
    hits = sorted(dedupe_hits_for_display(hits), key=hit_display_sort_key)
    head = hits[0]
    machine_key = getattr(head, "machine_key", "") or ""
    rule_limit = max_rules if max_rules is not None else _MACHINE_MAX_RULES.get(
        machine_key, _DEFAULT_MAX_RULES
    )
    short = short_machine_name(head)
    g_label = format_current_g(getattr(head, "final_game", None))
    if g_label:
        lines = [f"▼ 台{head.cd_dai} {short} · **{g_label}**"]
    else:
        lines = [f"▼ 台{head.cd_dai} {short}"]
    # 見出しに現在Gを出したので、統計行では重複させない
    stats = format_hit_stats(head, include_final_game=False)
    if stats:
        lines.append(f"  {stats}")
    summary = _kabaneri_situation_line(head) if machine_key == "kabaneri_kaimon" else None
    if summary:
        lines.append(f"  {summary}")
    from slot_analyzer.hyena_on_site_guides import format_on_site_guide

    guide = format_on_site_guide(head, hits) if _SHOW_ON_SITE_GUIDE else []
    # 早見オフ時も長文にしない：ルール行＋理由/見る(最大2)/ヤメのみ
    compact_detail = False
    auto = [h for h in hits if getattr(h, "status", "") != "visual"]
    visual = [h for h in hits if getattr(h, "status", "") == "visual"]
    # 液晶本命機種: 要目視を先に出し、枠も液晶優先
    visual_first = machine_key in _VISUAL_FIRST_MACHINES and bool(visual)
    if visual_first:
        shown_visual = visual[: min(2, rule_limit)]
        shown_auto = auto[: max(0, rule_limit - len(shown_visual))]
    else:
        shown_auto = auto[:rule_limit]
        shown_visual = visual[: max(1, rule_limit - len(shown_auto))] if visual else []
    remaining = max(0, len(hits) - len(shown_auto) - len(shown_visual))

    def _append_hit(hit: Any) -> None:
        lines.append(f"  {format_rule_line(hit)}")
        if compact_detail:
            return
        reason_line = format_reason_line(hit)
        if reason_line:
            lines.append(reason_line)
        lines.extend(format_manual_check_lines(hit, max_lines=2))
        if hit.yame:
            lines.append(f"{_DETAIL_INDENT}ヤメ: {hit.yame}")

    if visual_first:
        lines.append("  ①液晶")
        for hit in shown_visual:
            _append_hit(hit)
        if shown_auto:
            lines.append("  ②参考")
            for hit in shown_auto:
                _append_hit(hit)
    else:
        for hit in shown_auto:
            _append_hit(hit)
        if shown_visual:
            if shown_auto:
                lines.append("  ·液晶")
            for hit in shown_visual:
                _append_hit(hit)
    if remaining:
        lines.append(f"  …他{remaining}件")
    if guide:
        lines.append("  早見")
        for row in guide[:_MAX_GUIDE_LINES]:
            lines.append(row.replace("    · ", "  · ", 1))
        if not any("ヤメ" in row for row in guide):
            yame = next(
                (h.yame for h in (*shown_visual, *shown_auto) if getattr(h, "yame", None)),
                None,
            )
            if yame:
                lines.append(f"  · ヤメ: {yame}")
    return lines


def _kabaneri_situation_line(head: Any) -> str | None:
    """海門の状況を一行で言う（初心者向け）。"""
    bits: list[str] = []
    shortened = getattr(head, "is_shortened_proxy", None)
    if shortened is True:
        bits.append("いま短縮天井寄り")
    elif shortened is False:
        bits.append("いま非短縮")
    upper = getattr(head, "final_upper_payout_proxy", None)
    if upper is not None:
        bits.append(f"最終上位後~{upper}枚")
    fg = getattr(head, "final_game", None)
    if fg is not None and fg <= 50:
        bits.append("ST直後すぐ")
    if not bits:
        return None
    return "状況: " + " / ".join(bits)


def group_hits_by_machine(
    hits: Iterable[Any],
    *,
    sort_key,
) -> list[list[Any]]:
    """台番ごとにまとめ、グループ内・グループ間を sort_key で並べる."""
    by_dai: dict[str, list[Any]] = defaultdict(list)
    for hit in hits:
        by_dai[str(hit.cd_dai)].append(hit)
    groups: list[list[Any]] = []
    for dai in by_dai:
        group = sorted(by_dai[dai], key=sort_key)
        groups.append(group)
    groups.sort(key=lambda g: sort_key(g[0]))
    return groups


def format_precision_hit_line(hit: Any) -> str:
    stats = format_hit_stats(hit)
    label = humanize_rule_label(hit)
    badge = format_priority_badge(hit)
    payout_part = format_auto_payout_tag(hit)
    if stats:
        return f"- [{badge}] {payout_part} → {label} ({stats})"
    return f"- [{badge}] {payout_part} → {label}"


def merge_hit_groups(
    auto_groups: list[list[Any]],
    visual_groups: list[list[Any]],
) -> list[list[Any]]:
    """同一台番の自動/要目視を1ブロックに統合."""
    by_dai: dict[str, list[Any]] = {}
    for group in auto_groups + visual_groups:
        dai = str(group[0].cd_dai)
        by_dai.setdefault(dai, []).extend(group)
    merged: list[list[Any]] = []
    for dai in sorted(by_dai, key=lambda d: hit_display_sort_key(by_dai[d][0], include_dai=True)):
        group = sorted(by_dai[dai], key=hit_display_sort_key)
        merged.append(group)
    return merged
