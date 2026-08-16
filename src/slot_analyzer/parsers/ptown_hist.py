"""P'sCUBE m06 Hist[] から前回AT proxy / REG(=CZ)スルーを抽出."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AtHistProxy:
    payout: int
    zone_g: int
    ren_max: int
    chain_sets: int


_UPPER_ZONE_MIN = 6
_UPPER_ZONE_MAX = 9
_CEILING_FULL_G = 997
_CEILING_SHORT_G = 597


@dataclass(frozen=True)
class KabaneriHistProxy:
    """海門決戦向け Hist 派生値（駆け抜け / 上位突入 / 黒煙 / 景之 / 周期）。

    黒煙吸収は当日履歴から RB単発+ST駆け抜け+天井当選を合算。
    最終上位後枚数 = 連荘内「最後の6-9G」以降〜ST終了の出玉。
    周期到達 = 強制G(150/300) + 直近ST後のREG回数proxy（ポイント周期の近似）。
    履歴非公開店（オメガ等）では算出不可。
    """

    prev_at_kakenuke: bool
    upper_entry_count_last_chain: int
    kokuen_absorb_count: int
    rb_single_count: int
    st_kakenuke_count: int
    ceiling_hit_count: int
    is_shortened_proxy: bool
    final_upper_payout: int | None
    cycle_1_reached_proxy: bool
    cycle_2_reached_proxy: bool


_OTOME5_UPPER_RB_MIN = 9
_OTOME5_UPPER_RB_MAX = 20


@dataclass(frozen=True)
class Otome5HistProxy:
    """戦国乙女5向け Hist 派生値。

    ヲ猿集計: 9〜20G の RB/REG を上位AT（真強カワ）突入とみなす。
    """

    upper_at_entry_count_last_chain: int


@dataclass(frozen=True)
class KaguyaHistProxy:
    """かぐや様向け Hist 派生値（前回BIG後の REG/CZ ヒット数をスルー proxy）."""

    reg_through: int | None
    cz_through: int | None
    total_through: int | None
    applicable: bool


@dataclass(frozen=True)
class RegThroughProxy:
    """特賞履歴の nmk_status から推定した REG 連続数（＝CZスルー proxy）.

    through_count:
      - 直近が BIG/AT 系なら 0
      - 直近から遡って連続 REG 数
      - Hist に BIG/REG が無く AT/ART のみなら None（機種未対応）
    """

    through_count: int | None
    last_nmk_status: str | None
    applicable: bool


@dataclass(frozen=True)
class Bio3HistProxy:
    """バイオRE3向け Hist 派生値.

    パミ実践メモ:
      - RB(~REG) の 8G前後 = フェイトオアフォーチュン成功 → 上位AT経路
      - 前回AT当選G 901G以上 = 天井帯当選の近似（次回0スルーが軽くなる帯）
      - 上位ATは純増4.5枚寄り → 出玉2000超も上位後proxyの補助
    """

    upper_after_proxy: bool
    ceiling_win_proxy: bool
    applicable: bool


# フェイトオアフォーチュン成功のRB信号（実践メモ: 8G程度）
_BIO3_FOF_G_MIN = 6
_BIO3_FOF_G_MAX = 12
_BIO3_CEILING_ZONE_G = 901
_BIO3_UPPER_PAYOUT_MIN = 2000


_REG_STATUS = frozenset({"REG", "RB", "CZ"})
_AT_CLEAR_STATUS = frozenset({"BIG", "BB", "AT", "ART", "AT/ART", "ボーナス", "BONUS"})
# SAO2: 履歴の BB/BIG = CZ。AT/ART のみが AT。出玉は150枚スタートに注意。
_SAO2_CD_KISYU = frozenset({"226050001", "99120371"})
_SAO2_AT_CLEAR = frozenset({"AT", "ART", "AT/ART"})
_SAO2_NAME_ANY = (
    "ソードアート",
    "オンラインⅡ",
    "オンラインII",
    "ｿｰﾄﾞｱｰﾄ",
    "ｵﾝﾗｲﾝII",
    "ｵﾝﾗｲﾝⅡ",
)

# バイオRE3: Hist の REG/RB ≈ CZ、AT/ART ≈ AT（記事・実践メモ）
_BIO3_CD_KISYU = frozenset({"99120365", "226040000"})
_BIO3_NAME_ANY = (
    "バイオハザードRE",
    "ﾊﾞｲｵﾊｻﾞｰﾄﾞRE",
    "BIOHAZARDRE",
)


def is_sao2_machine(*, machine_name: str | None = None, cd_kisyu: str | None = None) -> bool:
    if str(cd_kisyu or "") in _SAO2_CD_KISYU:
        return True
    name = str(machine_name or "")
    return any(pat in name for pat in _SAO2_NAME_ANY)


def is_bio3_machine(*, machine_name: str | None = None, cd_kisyu: str | None = None) -> bool:
    if str(cd_kisyu or "") in _BIO3_CD_KISYU:
        return True
    name = str(machine_name or "").replace("：", ":").replace(" ", "").upper()
    if any(pat.upper().replace("：", ":") in name for pat in _BIO3_NAME_ANY):
        return True
    # 半角カタカナ混在
    raw = str(machine_name or "")
    return "バイオハザードRE" in raw or "ﾊﾞｲｵﾊｻﾞｰﾄﾞRE" in raw


def _ordered_hist(hist_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        hist_entries,
        key=lambda row: int(row.get("bonusId") or 0),
        reverse=True,
    )


def _norm_status(raw: Any) -> str:
    text = str(raw or "").strip().upper().replace(" ", "")
    if text in {"AT/ART", "AT／ART"}:
        return "AT/ART"
    return text


def _is_reg(status: str) -> bool:
    return status in _REG_STATUS or status.startswith("REG")


def _is_at_clear(status: str) -> bool:
    if status in _AT_CLEAR_STATUS:
        return True
    return status.startswith("BIG") or status.startswith("AT")


def _is_big(status: str) -> bool:
    return status == "BIG" or status.startswith("BIG") or status == "BB" or status.startswith("BB")


def _is_cz_status(status: str) -> bool:
    return status == "CZ" or status.startswith("CZ")


def _is_sao2_cz_or_through(status: str) -> bool:
    """SAO2: REG/RB/CZ に加え BB/BIG も CZ（スルー側）。"""
    if _is_reg(status) or _is_cz_status(status):
        return True
    return _is_big(status)


def _is_sao2_at_clear(status: str) -> bool:
    if status in _SAO2_AT_CLEAR:
        return True
    return status.startswith("AT") and not _is_big(status)


def _is_bio3_at_clear(status: str) -> bool:
    """バイオRE3: AT/ART のみ（REG/CZ は含めない）。"""
    if status in {"AT", "ART", "AT/ART"}:
        return True
    return status.startswith("AT") and not _is_big(status) and not _is_reg(status)


def _is_at_clear_for_machine(status: str, *, sao2: bool) -> bool:
    if sao2:
        return _is_sao2_at_clear(status)
    return _is_at_clear(status)

def _earliest_hit_games_for_kind(
    hist_entries: list[dict[str, Any]],
    kind: str,
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> list[int]:
    """kind: any | cz | at | reg — リセ判別で見る初当Gを種別ごとに分ける。"""
    if not hist_entries:
        return []
    sao2 = is_sao2_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
    bio3 = is_bio3_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
    games: list[int] = []
    for row in hist_entries:
        status = _norm_status(row.get("nmk_status"))
        raw_game = row.get("game")
        if raw_game is None or raw_game == "":
            continue
        try:
            game = int(raw_game)
        except (TypeError, ValueError):
            continue
        if game < 0:
            continue
        ren = int(row.get("ren") or 0)
        if kind == "reg":
            if _is_reg(status):
                games.append(game)
            continue
        if kind == "cz":
            if sao2 and _is_sao2_cz_or_through(status):
                games.append(game)
            elif bio3 and (_is_reg(status) or _is_cz_status(status)):
                # バイオRE3: REG/RB ≈ CZ
                games.append(game)
            elif not sao2 and not bio3 and _is_cz_status(status):
                games.append(game)
            continue
        if kind == "at":
            if sao2 and _is_sao2_at_clear(status) and ren <= 1:
                games.append(game)
            elif bio3 and _is_bio3_at_clear(status):
                # バイオRE3: 連荘中は ren>1 の AT/ART が並ぶ。ren<=1 だと全部落ちる
                games.append(game)
            elif not sao2 and not bio3 and _is_at_clear(status) and ren <= 1:
                games.append(game)
            continue
        # any: 従来互換（REG/RB/CZ/AT 全部）
        if sao2:
            if _is_sao2_cz_or_through(status) or (
                _is_sao2_at_clear(status) and ren <= 1
            ):
                games.append(game)
        elif bio3:
            if _is_reg(status) or _is_cz_status(status) or _is_bio3_at_clear(status):
                games.append(game)
        elif _is_reg(status) or _is_cz_status(status):
            games.append(game)
        elif _is_at_clear(status) and (ren <= 1):
            games.append(game)
    return games


def extract_earliest_hit_game_by_kind(
    hist_entries: list[dict[str, Any]],
    kind: str = "any",
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> int | None:
    """当日履歴の最早当選G。kind で CZ / AT / REG を分離できる。"""
    games = _earliest_hit_games_for_kind(
        hist_entries,
        kind,
        machine_name=machine_name,
        cd_kisyu=cd_kisyu,
    )
    if not games:
        return None
    # バイオRE3の AT: ループ中の 0-10G は天井初当ではないので除外
    if kind == "at" and is_bio3_machine(machine_name=machine_name, cd_kisyu=cd_kisyu):
        deep = [g for g in games if g > 10]
        if deep:
            return min(deep)
        return None
    return min(games)


def extract_earliest_cz_hit_game(
    hist_entries: list[dict[str, Any]],
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> int | None:
    """CZ（SAO2はBB/CZ側、バイオRE3はREG≈CZ）の最早当選G。"""
    return extract_earliest_hit_game_by_kind(
        hist_entries,
        "cz",
        machine_name=machine_name,
        cd_kisyu=cd_kisyu,
    )


def extract_earliest_at_hit_game(
    hist_entries: list[dict[str, Any]],
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> int | None:
    """AT/BIG 初当の最早当選G（REG/CZ は含めない）。"""
    return extract_earliest_hit_game_by_kind(
        hist_entries,
        "at",
        machine_name=machine_name,
        cd_kisyu=cd_kisyu,
    )


def extract_earliest_reg_hit_game(
    hist_entries: list[dict[str, Any]],
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> int | None:
    """REG/RB の最早当選G。"""
    return extract_earliest_hit_game_by_kind(
        hist_entries,
        "reg",
        machine_name=machine_name,
        cd_kisyu=cd_kisyu,
    )


def extract_earliest_hit_game(
    hist_entries: list[dict[str, Any]],
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> int | None:
    """当日履歴のうち、最も早い当選G（全種別。後方互換）。

    リセ判別は extract_earliest_cz/at/reg_hit_game を優先すること。
    """
    return extract_earliest_hit_game_by_kind(
        hist_entries,
        "any",
        machine_name=machine_name,
        cd_kisyu=cd_kisyu,
    )


def extract_nth_completed_at(
    hist_entries: list[dict[str, Any]],
    n: int = 0,
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> AtHistProxy | None:
    """完了AT連荘を新しい順に数え、n番目（0=前回）の出玉・当選G proxy を返す。

    Hist は bonusId 降順（新しい順）を想定。
    図柄（V/赤7等）は含まれない。
    SAO2: BB/BIGはCZなのでAT連荘に混ぜない。
    """
    if n < 0 or not hist_entries:
        return None

    sao2 = is_sao2_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
    ordered = _ordered_hist(hist_entries)
    start = 0
    found = 0
    while start < len(ordered):
        extracted = _extract_one_completed_at(ordered, start, sao2=sao2)
        if extracted is None:
            return None
        proxy, next_start = extracted
        if found == n:
            return proxy
        found += 1
        start = next_start
    return None


def extract_last_completed_at(
    hist_entries: list[dict[str, Any]],
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> AtHistProxy | None:
    """直近の完了したAT連荘から出玉・当選G proxy を返す（= extract_nth_completed_at n=0）。"""
    return extract_nth_completed_at(
        hist_entries, 0, machine_name=machine_name, cd_kisyu=cd_kisyu
    )


def extract_prev_prev_completed_at(
    hist_entries: list[dict[str, Any]],
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> AtHistProxy | None:
    """前々回（2番目に新しい完了AT連荘）の出玉・当選G proxy。"""
    return extract_nth_completed_at(
        hist_entries, 1, machine_name=machine_name, cd_kisyu=cd_kisyu
    )


def extract_prev3_completed_at(
    hist_entries: list[dict[str, Any]],
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> AtHistProxy | None:
    """3回前（3番目に新しい完了AT連荘）の出玉・当選G proxy。"""
    return extract_nth_completed_at(
        hist_entries, 2, machine_name=machine_name, cd_kisyu=cd_kisyu
    )


def _extract_one_completed_at(
    ordered: list[dict[str, Any]],
    start: int,
    *,
    sao2: bool,
) -> tuple[AtHistProxy, int] | None:
    """ordered[start:] から最初の完了AT連荘を取り、(proxy, 次の開始index) を返す。"""
    end_idx: int | None = None
    for i in range(start, len(ordered)):
        row = ordered[i]
        if not row.get("fg_end"):
            continue
        status = _norm_status(row.get("nmk_status"))
        if sao2:
            if not _is_sao2_at_clear(status):
                continue
        elif start > 0:
            # 2件目以降は AT 完了行に限定（REG単独の fg_end をスキップ）
            if not _is_at_clear(status):
                continue
        end_idx = i
        break
    if end_idx is None:
        return None

    chain: list[dict[str, Any]] = [ordered[end_idx]]
    last_idx = end_idx
    for j in range(end_idx + 1, len(ordered)):
        row = ordered[j]
        prev_ren = int(chain[-1].get("ren") or 0)
        ren = int(row.get("ren") or 0)
        status = _norm_status(row.get("nmk_status"))
        if not _is_at_clear_for_machine(status, sao2=sao2):
            break
        if ren < prev_ren:
            chain.append(row)
            last_idx = j
        if ren == 1:
            break

    ren1 = next((row for row in chain if int(row.get("ren") or 0) == 1), chain[-1])
    payout = max(int(row.get("sum_dedama") or 0) for row in chain)
    zone_g = int(ren1.get("game") or 0)
    ren_max = max(int(row.get("ren") or 0) for row in chain)
    proxy = AtHistProxy(
        payout=payout,
        zone_g=zone_g,
        ren_max=ren_max,
        chain_sets=len(chain),
    )
    return proxy, last_idx + 1


def extract_reg_through(
    hist_entries: list[dict[str, Any]],
    *,
    machine_name: str | None = None,
    cd_kisyu: str | None = None,
) -> RegThroughProxy:
    """特賞履歴の nmk_status から現在の REG 連続（CZスルー）を数える.

    SAO2: BB/BIG=CZ なのでスルー側に数え、AT/ART だけが切れ目。
    """
    if not hist_entries:
        return RegThroughProxy(through_count=None, last_nmk_status=None, applicable=False)

    sao2 = is_sao2_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
    ordered = _ordered_hist(hist_entries)
    statuses = [_norm_status(row.get("nmk_status")) for row in ordered]
    last = statuses[0] if statuses else None

    if sao2:
        has_cz_side = any(_is_sao2_cz_or_through(s) for s in statuses if s)
        has_at = any(_is_sao2_at_clear(s) for s in statuses if s)
        if not has_cz_side and has_at:
            # ATのみで CZ/BB が無い日はスルー0として使える
            return RegThroughProxy(
                through_count=0 if has_at else None,
                last_nmk_status=last,
                applicable=True,
            )
        through = 0
        for status in statuses:
            if not status:
                continue
            if _is_sao2_cz_or_through(status):
                through += 1
                continue
            if _is_sao2_at_clear(status):
                break
            break
        return RegThroughProxy(
            through_count=through,
            last_nmk_status=last,
            applicable=True,
        )

    has_reg_or_big = any(_is_reg(s) or s == "BIG" or s.startswith("BIG") for s in statuses)
    # AT/ART しか無い機種（ゴッド等）はスルー概念を適用しない
    if not has_reg_or_big and all(
        _is_at_clear(s) and not _is_reg(s) for s in statuses if s
    ):
        return RegThroughProxy(
            through_count=None,
            last_nmk_status=last,
            applicable=False,
        )

    through = 0
    for status in statuses:
        if not status:
            continue
        if _is_reg(status):
            through += 1
            continue
        if _is_at_clear(status):
            break
        # 未知ラベルは安全側で打ち切り
        break

    return RegThroughProxy(
        through_count=through,
        last_nmk_status=last,
        applicable=True,
    )


def extract_bio3_hist(hist_entries: list[dict[str, Any]]) -> Bio3HistProxy:
    """直近完了ATが上位後 / 天井当選かを Hist から近似する."""
    if not hist_entries:
        return Bio3HistProxy(
            upper_after_proxy=False,
            ceiling_win_proxy=False,
            applicable=False,
        )

    last_at = extract_last_completed_at(hist_entries)
    if last_at is None:
        return Bio3HistProxy(
            upper_after_proxy=False,
            ceiling_win_proxy=False,
            applicable=True,
        )

    ceiling = last_at.zone_g >= _BIO3_CEILING_ZONE_G
    upper = last_at.payout >= _BIO3_UPPER_PAYOUT_MIN

    ordered = _ordered_hist(hist_entries)
    end_idx = 0
    if not ordered[0].get("fg_end"):
        end_idx = next(
            (i for i, row in enumerate(ordered) if row.get("fg_end")),
            None,
        )
        if end_idx is None:
            return Bio3HistProxy(
                upper_after_proxy=upper,
                ceiling_win_proxy=ceiling,
                applicable=True,
            )

    ren1_idx: int | None = None
    for i in range(end_idx, len(ordered)):
        row = ordered[i]
        status = _norm_status(row.get("nmk_status"))
        if i > end_idx and not _is_at_clear(status):
            break
        if not _is_at_clear(status):
            break
        if int(row.get("ren") or 0) == 1:
            ren1_idx = i
            break

    if ren1_idx is not None and not upper:
        for row in ordered[ren1_idx + 1 : ren1_idx + 8]:
            status = _norm_status(row.get("nmk_status"))
            game = int(row.get("game") or -1)
            if _is_reg(status) and _BIO3_FOF_G_MIN <= game <= _BIO3_FOF_G_MAX:
                upper = True
                break
            if _is_at_clear(status):
                break

    return Bio3HistProxy(
        upper_after_proxy=upper,
        ceiling_win_proxy=ceiling,
        applicable=True,
    )


def _build_chain_at(ordered: list[dict[str, Any]], end_idx: int) -> list[dict[str, Any]]:
    chain: list[dict[str, Any]] = [ordered[end_idx]]
    for row in ordered[end_idx + 1 :]:
        status = _norm_status(row.get("nmk_status"))
        if not _is_at_clear(status):
            break
        prev_ren = int(chain[-1].get("ren") or 0)
        ren = int(row.get("ren") or 0)
        if ren < prev_ren:
            chain.append(row)
        if ren == 1:
            break
    return chain


def _upper_entries_in_chain(chain: list[dict[str, Any]]) -> int:
    return sum(1 for row in chain if _is_upper_entry(row))


def _is_upper_entry(row: dict[str, Any]) -> bool:
    game = int(row.get("game") or 0)
    status = _norm_status(row.get("nmk_status"))
    return _UPPER_ZONE_MIN <= game <= _UPPER_ZONE_MAX and _is_at_clear(status)


def _is_otome5_upper_rb(row: dict[str, Any]) -> bool:
    game = int(row.get("game") or 0)
    status = _norm_status(row.get("nmk_status"))
    return (
        _OTOME5_UPPER_RB_MIN <= game <= _OTOME5_UPPER_RB_MAX and _is_reg(status)
    )


def extract_kaguya_hist(hist_entries: list[dict[str, Any]]) -> KaguyaHistProxy:
    """前回BIG以降の REG/CZ ヒット数（ヲ猿のスルー表 lookup 用 proxy）."""
    if not hist_entries:
        return KaguyaHistProxy(None, None, None, False)

    ordered = _ordered_hist(hist_entries)
    last = _norm_status(ordered[0].get("nmk_status"))
    if _is_big(last):
        return KaguyaHistProxy(0, 0, 0, True)

    reg = 0
    cz = 0
    saw_bonus = False
    for row in ordered:
        status = _norm_status(row.get("nmk_status"))
        if not status:
            continue
        if _is_big(status):
            break
        if _is_cz_status(status):
            cz += 1
            saw_bonus = True
            continue
        if _is_reg(status):
            reg += 1
            saw_bonus = True
            continue
        if _is_at_clear(status):
            break
        break

    if not saw_bonus:
        fallback = extract_reg_through(hist_entries)
        if not fallback.applicable:
            return KaguyaHistProxy(None, None, None, False)
        total = int(fallback.through_count or 0)
        return KaguyaHistProxy(
            reg_through=total,
            cz_through=0,
            total_through=total,
            applicable=True,
        )

    total = reg + cz
    return KaguyaHistProxy(
        reg_through=reg,
        cz_through=cz,
        total_through=total,
        applicable=True,
    )


def extract_otome5_hist(
    hist_entries: list[dict[str, Any]],
) -> Otome5HistProxy | None:
    """Hist から乙女5の上位AT突入回数（RB/REG 9〜20G）を返す.

    最終AT連荘内の ATクリア行に加え、消化中の RB/REG も同一セッションとみなす。
    """
    if not hist_entries:
        return None
    ordered = _ordered_hist(hist_entries)
    end_idx = next(
        (
            i
            for i, row in enumerate(ordered)
            if row.get("fg_end") and _is_at_clear(_norm_status(row.get("nmk_status")))
        ),
        None,
    )
    if end_idx is None:
        end_idx = next(
            (i for i, row in enumerate(ordered) if row.get("fg_end")),
            None,
        )
    if end_idx is None:
        # 当日に完了ATが無くても、RB 9-20 があればヒントとして拾う
        count = sum(1 for row in ordered if _is_otome5_upper_rb(row))
        return Otome5HistProxy(upper_at_entry_count_last_chain=count)

    session: list[dict[str, Any]] = [ordered[end_idx]]
    for row in ordered[end_idx + 1 :]:
        status = _norm_status(row.get("nmk_status"))
        if _is_reg(status):
            session.append(row)
            continue
        if not _is_at_clear(status):
            break
        session.append(row)
        if int(row.get("ren") or 0) == 1:
            break
    count = sum(1 for row in session if _is_otome5_upper_rb(row))
    return Otome5HistProxy(upper_at_entry_count_last_chain=count)


def _final_upper_payout(chain: list[dict[str, Any]]) -> int | None:
    """連荘内の最後の上位突入(6-9G)以降〜ST終了までの出玉."""
    if not chain:
        return None
    # chain[0]=新しい側, chain[-1]=ren1。時系列は逆順。
    chrono = list(reversed(chain))
    last_upper_i = None
    for i, row in enumerate(chrono):
        if _is_upper_entry(row):
            last_upper_i = i
    if last_upper_i is None:
        return None

    after = chrono[last_upper_i:]
    end_pay = max(int(row.get("sum_dedama") or 0) for row in after)
    if last_upper_i == 0:
        return end_pay
    before_pay = max(int(row.get("sum_dedama") or 0) for row in chrono[:last_upper_i])
    # sum_dedama が連荘累計なら差分、セット単位なら after の合計
    if end_pay >= before_pay:
        return end_pay - before_pay
    return sum(int(row.get("sum_dedama") or 0) for row in after)


def _stretch_reg_games(ordered: list[dict[str, Any]]) -> list[int]:
    """直近AT以降（現在の通常区間）の REG 当選G一覧（新しい順）."""
    games: list[int] = []
    for row in ordered:
        status = _norm_status(row.get("nmk_status"))
        if _is_at_clear(status):
            break
        if _is_reg(status):
            games.append(int(row.get("game") or 0))
    return games


def _cycle_reached_flags(
    *,
    final_game: int | None,
    stretch_reg_games: list[int],
) -> tuple[bool, bool]:
    """周期到達proxy.

    - 150G消化で1周期強制 / 300G消化で2周期強制
    - ポイント周期はネット不可のため、通常区間のREG回数で近似
      （REG1回≈1周期相当の保守proxy）
    """
    n_reg = len(stretch_reg_games)
    g = final_game if final_game is not None else 0
    cycle_1 = g >= 150 or n_reg >= 1
    cycle_2 = g >= 300 or n_reg >= 2
    return cycle_1, cycle_2


def _count_kakenuke_chains(hist_entries: list[dict[str, Any]]) -> int:
    if not hist_entries:
        return 0
    ordered = _ordered_hist(hist_entries)
    seen_bonus_ids: set[int] = set()
    count = 0
    for end_idx, row in enumerate(ordered):
        if not row.get("fg_end"):
            continue
        bonus_id = int(row.get("bonusId") or 0)
        if bonus_id in seen_bonus_ids:
            continue
        chain = _build_chain_at(ordered, end_idx)
        seen_bonus_ids.update(int(item.get("bonusId") or 0) for item in chain)
        payout = max(int(item.get("sum_dedama") or 0) for item in chain)
        if payout < 0:
            count += 1
    return count


def extract_kabaneri_hist(
    hist_entries: list[dict[str, Any]],
    *,
    final_game: int | None = None,
) -> KabaneriHistProxy | None:
    """Hist（当日履歴）から海門決戦向け値を算出。

    黒煙吸収 = RB単発 + ST駆け抜け(出玉マイナス) + 997G/597G以降当選。
    最終上位後枚数 = 最後の6-9Gカウント以降の出玉。
    """
    if not hist_entries:
        return None

    ordered = _ordered_hist(hist_entries)
    last_at = extract_last_completed_at(hist_entries)

    rb_single = 0
    ceiling_hit = 0
    for row in ordered:
        status = _norm_status(row.get("nmk_status"))
        ren = int(row.get("ren") or 0)
        game = int(row.get("game") or 0)
        if _is_reg(status) and ren == 1:
            rb_single += 1
        if _is_at_clear(status):
            if game >= _CEILING_FULL_G:
                ceiling_hit += 1
            elif game >= _CEILING_SHORT_G:
                ceiling_hit += 1

    st_kakenuke = _count_kakenuke_chains(hist_entries)
    absorb = rb_single + st_kakenuke + ceiling_hit

    upper_last = 0
    prev_kakenuke = False
    final_upper: int | None = None
    if last_at is not None:
        prev_kakenuke = last_at.payout < 0
        end_idx = next(
            (i for i, row in enumerate(ordered) if row.get("fg_end")),
            None,
        )
        if end_idx is not None:
            chain = _build_chain_at(ordered, end_idx)
            upper_last = _upper_entries_in_chain(chain)
            final_upper = _final_upper_payout(chain)

    is_shortened = prev_kakenuke or upper_last > 0
    stretch_regs = _stretch_reg_games(ordered)
    cycle_1, cycle_2 = _cycle_reached_flags(
        final_game=final_game,
        stretch_reg_games=stretch_regs,
    )

    return KabaneriHistProxy(
        prev_at_kakenuke=prev_kakenuke,
        upper_entry_count_last_chain=upper_last,
        kokuen_absorb_count=absorb,
        rb_single_count=rb_single,
        st_kakenuke_count=st_kakenuke,
        ceiling_hit_count=ceiling_hit,
        is_shortened_proxy=is_shortened,
        final_upper_payout=final_upper,
        cycle_1_reached_proxy=cycle_1,
        cycle_2_reached_proxy=cycle_2,
    )
