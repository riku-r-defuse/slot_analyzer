"""機種別・現場早見（ハイエナ初心者でも動ける向け）."""
from __future__ import annotations

from typing import Any, Callable

_GUIDE_TITLES: dict[str, str] = {
    "koukaku_shell": "攻殻現場早見",
    "kaguya_love_war": "かぐや現場早見",
    "kabaneri_kaimon": "海門現場早見",
    "tokyo_revengers": "東リベ現場早見",
    "sao2_online2": "SAO2現場早見",
    "tokyo_ghoul": "グール現場早見",
    "gundam_unicorn_kakusei_drive": "UC2現場早見",
    "hokuto_tenseisyo2": "北斗現場早見",
    "million_god_kiseki": "ゴッド現場早見",
    "shinuchi_yoshimune": "吉宗現場早見",
    "karakuri_circus2": "からくり現場早見",
    "sengoku_otome5": "乙女5現場早見",
    "monkey_turn_v": "モンキー現場早見",
    "valvrave2": "ヴァルヴ2現場早見",
    "enen_fireforce2": "炎炎2現場早見",
}


def on_site_guide_title(machine_key: str) -> str:
    return _GUIDE_TITLES.get(machine_key, "現場早見")


def _line(text: str) -> str:
    return f"    · {text}"


def _hit_ids(hits: list[Any]) -> set[str]:
    return {str(getattr(h, "rule_id", "")) for h in hits}


def _any_visual(hits: list[Any]) -> bool:
    return any(getattr(h, "status", "") == "visual" for h in hits)


def _any_manual(hits: list[Any]) -> bool:
    return any(getattr(h, "manual_check", ()) for h in hits)


def _koukaku_through_guide(reg_through: int | None, diff_coins: int | None) -> str | None:
    if reg_through is None:
        return None
    if reg_through >= 4:
        return "CZ4スルー→1G〜（モード見なくてOK・甘い）"
    if reg_through == 3:
        return "CZ3スルー→230G〜"
    if reg_through == 2:
        if diff_coins is not None and diff_coins >= 500:
            return "CZ2スルー→210G〜（差枚+500+）"
        if diff_coins is not None and diff_coins >= -500:
            return "CZ2スルー→240G〜（差枚±500）"
        return "CZ2スルー→250G〜（差枚マイナス）"
    return None


def _guide_koukaku(head: Any, hits: list[Any]) -> list[str]:
    reg = getattr(head, "reg_through_count", None)
    diff = getattr(head, "diff_coins", None)
    ids = _hit_ids(hits)
    needs_mode = bool(
        ids & {"koukaku_mode_hint_shallow", "koukaku_cz_mode_a_through_1"}
        or any(rid.startswith("koukaku_mode_") for rid in ids)
    )
    if not needs_mode and reg is None and not _koukaku_through_guide(reg, diff):
        return []
    lines: list[str] = [
        _line("①スルー数 ②左停7回でモード ③当たり1Gヤメ"),
    ]
    through = _koukaku_through_guide(reg, diff)
    if through:
        lines.append(_line(through))
    if needs_mode or (reg is not None and reg <= 1):
        lines.append(
            _line("左停7回: アオイ=D / 素子=C+,B+ / CZ1は D,C+→1G / B+→150G〜")
        )
    lines.append(_line("ヤメ: 次回CZ/AT後1G"))
    return lines


def _guide_kaguya(head: Any, hits: list[Any]) -> list[str]:
    if not _any_visual(hits) and not _any_manual(hits):
        return []
    ids = _hit_ids(hits)
    reg = getattr(head, "kaguya_reg_through", None)
    cz = getattr(head, "kaguya_cz_through", None)
    fg = getattr(head, "final_game", None)
    lines: list[str] = [
        _line("①左下チャンス目 ②衣装 ③終G補正（30回でCZ確定）"),
    ]
    if fg is not None:
        hist = f" REG{reg}/CZ{cz}" if reg is not None and cz is not None else ""
        lines.append(_line(f"終G{fg}{hist}は参考。探偵=B+浅め / 体操着=C+やや浅め"))
    elif reg is not None and cz is not None:
        lines.append(_line(f"Hist REG{reg}/CZ{cz} → 要回数と照合"))
    if any(rid.startswith("kaguya_z130") for rid in ids):
        lines.append(_line("130帯: 15回〜強 / 10回+スルー普通 / 167超ヤメ"))
    lines.append(_line("ヤメ: CZ非当選167G / 当選後失敗・REG・BIG後1G"))
    return lines


def _guide_kabaneri(head: Any, hits: list[Any]) -> list[str]:
    visual_lcd = _any_visual(hits) and any(
        str(getattr(h, "rule_id", "")).startswith(("kabaneri_visual_", "kabaneri_cz"))
        for h in hits
    )
    partial_lcd = any(
        str(getattr(h, "rule_id", "")).startswith("kabaneri_")
        and getattr(h, "manual_check", ())
        for h in hits
    )
    if not visual_lcd and not partial_lcd:
        return []
    return [
        _line("順番: ①オーブ ②城/桜/デフォルト ③景之は帯で判断"),
        _line("オーブ: 左上赤=無名 / 右上緑=生駒 / 下青=美馬 → 点灯中は消灯まで"),
        _line("背景: 城=即拾い / 桜=非短縮で甘い / デフォルト=短縮時だけ矛盾狙い"),
        _line("景之: 上位後1500〜=次STまで / 1000〜=次ST寄り / 500-999=弱め・トントンで帰る"),
    ]


def _guide_revengers(head: Any, hits: list[Any]) -> list[str]:
    if not _any_visual(hits):
        return []
    nmk = getattr(head, "last_nmk_status", None)
    lines: list[str] = [
        _line("順番: ①右下周期pt ②リベンジ判定(AT後51G) ③サブ液晶タッチ"),
        _line("周期pt: AT後150pt(緑なら10pt) / RB後90pt / リセット160pt"),
        _line("リベンジ: 駆け抜け→継続 / 天上天下・差枚+→ノイズ消えまで / 他→即ヤメ"),
        _line("サブ液晶: 一虎赤=周期どこからでも / 稀咲紫=特殊+周期 / ドラケン赤=75%+"),
    ]
    if nmk and str(nmk).upper() in {"AT", "ART"}:
        lines.append(_line("今台: AT直後 → 周期ptとリベンジを優先"))
    elif nmk and str(nmk).upper() in {"REG", "RB", "BIG"}:
        lines.append(_line("今台: RB直後 → 周期pt90pt〜"))
    lines.append(_line("ヤメ: 周期到達まで。出たらAT/RB後1G（弱い示唆なしはトントンで可）"))
    return lines


def _guide_sao2(head: Any, hits: list[Any]) -> list[str]:
    ids = _hit_ids(hits)
    hikikaeshi = bool(ids & {"sao2_hikikaeshi_low_g", "sao2_hikikaeshi_hist_proxy"}) or _any_manual(
        hits
    )
    fg = getattr(head, "final_game", None)
    lines: list[str] = []
    if hikikaeshi and (fg is None or fg <= 50):
        lines.extend(
            [
                _line("順番: ①AT後50G以内か ②液晶の50G直撃か ③上位後ならより甘い"),
                _line("引き戻し: AT後50G以内は毎回見る。直撃なら成立"),
                _line("機械割目安: 上位AT後~135% / それ以外~120%"),
                _line("ヤメ: CZかATが出たら即1G"),
            ]
        )
        return lines
    if hits:
        return [
            _line("順番: ①最終Gが天井帯か ②スルー数を見る ③当たったら1Gでヤメ"),
            _line("天井目安: 0スルー350G〜 / スルー多いほど浅い"),
            _line("ヤメ: AT/CZ当選後1G"),
        ]
    return []


def _guide_ghoul(head: Any, hits: list[Any]) -> list[str]:
    if not hits:
        return []
    ren = getattr(head, "prev_at_ren_proxy", None)
    reg = getattr(head, "reg_through_count", None)
    lines: list[str] = [
        _line("順番: ①喰pt(連荘) ②REGスルー ③近くの解放/大吸収があれば加点"),
        _line("目安: 単発後はスルー12〜 / 2連後は14〜（解放まで）"),
        _line("ヤメ: CZまたはAT後1G"),
    ]
    if ren is not None and reg is not None:
        if ren <= 1:
            lines.append(_line(f"今台: 単発後×REG{reg}スルー → 12〜が目安"))
        else:
            lines.append(_line(f"今台: {ren}連後×REG{reg}スルー → 14〜が目安"))
    return lines


def _guide_uc2(head: Any, hits: list[Any]) -> list[str]:
    ids = _hit_ids(hits)
    if not ids & {"uc2_upper_at_hint_shallow", "uc2_max_lcd"} and not _any_manual(hits) and not hits:
        return []
    lines: list[str] = [
        _line("順番: ①CZスルー数 ②上位後ならMAX表示 ③当たったら1Gでヤメ"),
    ]
    if ids & {"uc2_upper_at_hint_shallow", "uc2_max_lcd"}:
        lines.append(_line("MAX: 上位後1400+は液晶下部MAX必須。無いなら打たない"))
        lines.append(_line("MAXあり: リプ1からCZまで（甘い）"))
    reg = getattr(head, "reg_through_count", None)
    if reg is not None and reg >= 6:
        lines.append(_line(f"今台: CZ{reg}スルー → 最優先（G不問）"))
    elif reg is not None and reg >= 4:
        lines.append(_line(f"今台: CZ{reg}スルー → 400G〜"))
    if "uc2_cz_hamari_550" in ids:
        lines.append(_line("ハマり: 550G〜は実Gを目で確認"))
    lines.append(_line("ヤメ: CZまたはAT後1G"))
    return lines


def _guide_hokuto(head: Any, hits: list[Any]) -> list[str]:
    if not hits:
        return []
    fg = getattr(head, "final_game", None)
    lines: list[str] = [
        _line("順番: ①最終G ②液晶のあべし ③モード/持ち越しは分かれば加点"),
        _line("あべし目安: だいたい最終G×2"),
        _line("ヤメ: AT当選後1G"),
    ]
    if fg is not None:
        lines.append(_line(f"今台: 最終G{fg} → あべし目安{fg * 2}前後"))
    return lines


def _guide_god(head: Any, hits: list[Any]) -> list[str]:
    if not hits:
        return []
    fg = getattr(head, "final_game", None)
    lines: list[str] = [
        _line("順番: ①最終Gが天井帯か ②差枚/履歴があれば打ち始めを浅く ③当たったら1G"),
        _line("天井目安: 560G〜手堅い / 500-559はやや攻め"),
        _line("精密が要る時: V・1G連・赤7はネット不可 → `/hyena` で入力"),
        _line("ヤメ: AT当選後1G"),
    ]
    if fg is not None:
        lines.append(_line(f"今台: 最終G{fg}"))
    return lines


def _guide_yoshimune(head: Any, hits: list[Any]) -> list[str]:
    if not hits:
        return []
    reg = getattr(head, "reg_through_count", None)
    diff = getattr(head, "diff_coins", None)
    lines: list[str] = [
        _line("順番: ①優先帯(S→D) ②差枚/前回ゾーン ③当たったら1G（月下は継続）"),
        _line("強い: 深マイナス / CZ3 / AT6スルー → 浅いGから可"),
        _line("普通: スルー1-5やゾーン帯 → 通知の打ち始めGを守る"),
        _line("ヤメ: AT後1G。月下ノ花道中だけフォロー継続"),
    ]
    if reg is not None and reg >= 6:
        lines.append(_line(f"今台: ATスルー{reg} → 70G〜が本命"))
    elif reg is not None and reg >= 3:
        lines.append(_line(f"今台: CZスルー{reg} → 80G〜寄り"))
    if diff is not None and diff <= -4501:
        lines.append(_line(f"今台: 差枚{diff} → 深マイナスの強い帯"))
    return lines


def _guide_karakuri(head: Any, hits: list[Any]) -> list[str]:
    if not hits:
        return []
    reg = getattr(head, "reg_through_count", None)
    fg = getattr(head, "final_game", None)
    lines: list[str] = [
        _line("順番: ①REGスルー4〜なら即 ②なければ天井G ③当たったら1G"),
        _line("強い: スルー4〜（G不問） / 手堅い: CZ間590G〜 / AT間1140G〜"),
        _line("ヤメ: CZまたはAT後1G"),
    ]
    if reg is not None and reg >= 4:
        lines.append(_line(f"今台: スルー{reg} → 最優先"))
    elif fg is not None and fg >= 1140:
        lines.append(_line(f"今台: 最終G{fg} → AT間天井"))
    elif fg is not None and fg >= 590:
        lines.append(_line(f"今台: 最終G{fg} → CZ間天井寄り"))
    return lines


def _guide_otome5(head: Any, hits: list[Any]) -> list[str]:
    if not hits:
        return []
    fg = getattr(head, "final_game", None)
    peak = getattr(head, "day_peak_diff_coins", None)
    upper = getattr(head, "upper_entry_count_proxy", None)
    lines: list[str] = [
        _line("順番: ①1周期帯か ②上位後なら浅く ③周期抜けorAT後1Gでヤメ"),
        _line("強い: 上位後20G〜 / 普通: 70G〜250G未満（履歴不問）"),
        _line("天井: AT間650G〜 / リセット後100G〜"),
        _line("ヤメ: 周期抜けたら帰る。AT出ても1G"),
    ]
    if upper or (peak is not None and peak >= 2000):
        lines.append(_line("今台: 上位後シグナルあり → 20G〜可"))
    elif fg is not None and 70 <= fg < 250:
        lines.append(_line(f"今台: 最終G{fg} → 1周期70G〜帯"))
    elif fg is not None and fg >= 650:
        lines.append(_line(f"今台: 最終G{fg} → AT間天井"))
    return lines


def _guide_monkey(head: Any, hits: list[Any]) -> list[str]:
    if not hits:
        return []
    fg = getattr(head, "final_game", None)
    lines: list[str] = [
        _line("順番: ①380G天井か ②ヘルメット等があればもっと浅い ③AT後1G"),
        _line("自動通知は380Gのみ。キラ/青島/強レアは液晶で【S】に格上げ"),
        _line("ヤメ: AT後1G（終了画面の2G目）。リセするなら1周期抜けで帰る"),
    ]
    if "monkey_ceiling_380" in _hit_ids(hits) and fg is not None:
        lines.append(_line(f"今台: 最終G{fg} → 天井帯。ヘルメット見て浅くできるか確認"))
    return lines


def _guide_valvrave2(head: Any, hits: list[Any]) -> list[str]:
    _ = head, hits
    return [
        _line("順番: ①今周期マギウス/マーク2 ②2周期のpt ③失敗したら即ヤメ"),
        _line("強い: マギウスorマーク2 → 次回CZまで"),
        _line("普通: 2周期100pt未満+マギウスあり → 100ptゾーン抜けまで"),
        _line("ヤメ: CZ失敗・REG単発・BIG単発は即 / ATは70G"),
        _line("自動通知なし（液晶のみ）"),
    ]


def _guide_enen2(head: Any, hits: list[Any]) -> list[str]:
    if not hits:
        return []
    fg = getattr(head, "final_game", None)
    reset = getattr(head, "is_reset", None) is True
    reg = getattr(head, "reg_through_count", None)
    ids = _hit_ids(hits)
    lines: list[str] = [
        _line("順番: ①罠/RBスルー数 ②足りなければ天井G ③終わったらヤメ"),
        _line("強い: スルー5=次回ボーナスまで / スルー4=G不問"),
        _line("普通: スルー3×1200G / スルー2×1300G / ボーナス間600G"),
        _line("ヤメ: 罠終わり→88G確認 / 潜伏終わり→即 / SP後は通常ヤメ"),
    ]
    if "enen2_rb5" in ids or (reg is not None and reg >= 5):
        lines.append(_line(f"今台: スルー{reg} → 強い。次回ボーナスまで"))
    elif "enen2_rb4" in ids or (reg is not None and reg == 4):
        lines.append(_line(f"今台: スルー{reg} → 強い。G不問"))
    elif reset and fg is not None:
        lines.append(_line(f"今台: リセ最終G{fg}"))
    elif fg is not None and fg >= 600:
        lines.append(_line(f"今台: 最終G{fg} → ボーナス間天井寄り"))
    return lines


_GUIDE_FN: dict[str, Callable[[Any, list[Any]], list[str]]] = {
    "koukaku_shell": _guide_koukaku,
    "kaguya_love_war": _guide_kaguya,
    "kabaneri_kaimon": _guide_kabaneri,
    "tokyo_revengers": _guide_revengers,
    "sao2_online2": _guide_sao2,
    "tokyo_ghoul": _guide_ghoul,
    "gundam_unicorn_kakusei_drive": _guide_uc2,
    "hokuto_tenseisyo2": _guide_hokuto,
    "million_god_kiseki": _guide_god,
    "shinuchi_yoshimune": _guide_yoshimune,
    "karakuri_circus2": _guide_karakuri,
    "sengoku_otome5": _guide_otome5,
    "monkey_turn_v": _guide_monkey,
    "valvrave2": _guide_valvrave2,
    "enen_fireforce2": _guide_enen2,
}


def format_on_site_guide(head: Any, hits: list[Any]) -> list[str]:
    """機種別現場早見行（空なら非表示）."""
    machine_key = getattr(head, "machine_key", "") or ""
    fn = _GUIDE_FN.get(machine_key)
    if fn is None:
        return []
    return fn(head, hits)
