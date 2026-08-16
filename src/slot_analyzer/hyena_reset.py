"""据置・新台（リセット）判定 — ハイエナ／設定研究共用.

信頼度:
- high: 導入日 / fg_new など自動採用してよい
- medium: 機種別の自動材料（初見日など）。必要なら採用
- low: 総回転が少ない・前日深ハマり候補など。自動 is_reset には使わない
- none: 根拠なし

根拠は記事仕様だけに閉じず、パチタウン列（fg_new / Hist初当G / 初見日）を優先して足す。
CZ / AT / REG の初当Gは別 proxy（first_*_hit_game_proxy）で判別する。
機種別の履歴シグネチャ（初当G帯）は confirmed_by があるときだけ medium 以上。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from typing import Any
import unicodedata

import pandas as pd
import yaml

from slot_analyzer.config import CONFIG_DIR
from slot_analyzer.metadata import load_install_dates

RESET_RULES_PATH = CONFIG_DIR / "hyena" / "reset_detection.yaml"

_CONF_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _fold_text(value: str | None) -> str:
    """半角カナ等を揃えて機種名マッチする。"""
    return unicodedata.normalize("NFKC", str(value or "")).casefold()



@dataclass(frozen=True)
class ResetVerdict:
    is_reset: bool
    confidence: str  # high | medium | low | none
    reasons: tuple[str, ...]
    machine_rule_id: str | None = None

    @property
    def auto_ok(self) -> bool:
        return self.is_reset


@lru_cache(maxsize=1)
def _install_date_index() -> dict[tuple[str, str], str]:
    index: dict[tuple[str, str], str] = {}
    for row in load_install_dates():
        index[(row.shop_key, row.cd_dai)] = row.install_date
    return index


@lru_cache(maxsize=1)
def _load_reset_rules() -> dict[str, Any]:
    if not RESET_RULES_PATH.exists():
        return {
            "defaults": {
                "auto_reset_min_confidence": "high",
                "use_low_total_g_as_auto": False,
                "low_total_g_max": 220,
                "auto_signals": [],
            },
            "machines": [],
        }
    raw = yaml.safe_load(RESET_RULES_PATH.read_text(encoding="utf-8")) or {}
    return raw if isinstance(raw, dict) else {}


def clear_install_date_cache() -> None:
    _install_date_index.cache_clear()
    _load_reset_rules.cache_clear()
    _notify_tier_main_ids.cache_clear()


@lru_cache(maxsize=1)
def _notify_tier_main_ids() -> frozenset[str]:
    raw = _load_reset_rules()
    return frozenset(str(x) for x in (raw.get("notify_tier_main") or []) if x)


def notify_tier_for_machine(
    *,
    machine_key: str | None = None,
    machine_rule: dict[str, Any] | None = None,
) -> str:
    """Discord通知向け Tier。main=リセ確定OK / sub=据えルート固定。"""
    if machine_rule and machine_rule.get("notify_tier"):
        return str(machine_rule["notify_tier"])
    mid = machine_key or (str(machine_rule.get("id")) if machine_rule else None)
    if mid and mid in _notify_tier_main_ids():
        return "main"
    default = (_load_reset_rules().get("defaults") or {}).get("notify_tier_default")
    return str(default or "sub")


def is_reset_for_notify(
    verdict: ResetVerdict,
    *,
    machine_rule: dict[str, Any] | None = None,
) -> bool:
    """通知・ハイエナ評価用 is_reset。sub tier は常に False（据えルート）。

    Tier は verdict がマッチした実機種 ID で決める（記事 machine_key は使わない）。
    """
    tier = notify_tier_for_machine(
        machine_key=verdict.machine_rule_id,
        machine_rule=machine_rule,
    )
    if tier != "main":
        return False
    return verdict.is_reset


def resolve_reset_for_notify(
    shop_key: str,
    cd_dai: str,
    business_date: date,
    *,
    total_g: int | None = None,
    fg_new: int | None = None,
    cd_kisyu: str | None = None,
    machine_name: str | None = None,
    days_since_first: int | None = None,
    install_date: str | None = None,
    first_hit_game: int | None = None,
    first_cz_hit_game: int | None = None,
    first_at_hit_game: int | None = None,
    first_reg_hit_game: int | None = None,
    prev_final_game: int | None = None,
) -> tuple[ResetVerdict, bool]:
    """台の実機種でリセ判定し、Discord 用 is_reset を返す。"""
    verdict = detect_reset_verdict(
        shop_key,
        cd_dai,
        business_date,
        total_g=total_g,
        fg_new=fg_new,
        cd_kisyu=cd_kisyu,
        machine_name=machine_name,
        machine_key=None,
        days_since_first=days_since_first,
        install_date=install_date,
        first_hit_game=first_hit_game,
        first_cz_hit_game=first_cz_hit_game,
        first_at_hit_game=first_at_hit_game,
        first_reg_hit_game=first_reg_hit_game,
        prev_final_game=prev_final_game,
    )
    return verdict, is_reset_for_notify(verdict)


def _match_machine_rule(
    *,
    cd_kisyu: str | None,
    machine_name: str | None,
    machine_key: str | None,
) -> dict[str, Any] | None:
    rules = _load_reset_rules().get("machines") or []
    name = _fold_text(machine_name)
    for row in rules:
        if not isinstance(row, dict):
            continue
        if machine_key and str(row.get("id") or "") == machine_key:
            return row
        cds = [str(x) for x in (row.get("match_cd_kisyu") or [])]
        if cd_kisyu and str(cd_kisyu) in cds:
            return row
        for pat in row.get("match_name_any") or []:
            if pat and _fold_text(str(pat)) in name:
                return row
    return None


def _meets_min_confidence(confidence: str, minimum: str) -> bool:
    return _CONF_RANK.get(confidence, 0) >= _CONF_RANK.get(minimum, 3)


def _when_matches(
    when: dict[str, Any],
    *,
    days_since_first: int | None,
    fg_new: int | None,
    first_hit_game: int | None,
    first_cz_hit_game: int | None = None,
    first_at_hit_game: int | None = None,
    first_reg_hit_game: int | None = None,
    total_g: int | None,
    prev_final_game: int | None,
) -> bool:
    if not when:
        return False
    hit_checks = (
        ("first_hit_game_lte", "first_hit_game_gt", first_hit_game),
        ("first_cz_hit_game_lte", "first_cz_hit_game_gt", first_cz_hit_game),
        ("first_at_hit_game_lte", "first_at_hit_game_gt", first_at_hit_game),
        ("first_reg_hit_game_lte", "first_reg_hit_game_gt", first_reg_hit_game),
    )
    for lte_key, gt_key, value in hit_checks:
        if lte_key in when:
            if value is None or int(value) > int(when[lte_key]):
                return False
        if gt_key in when:
            if value is None or int(value) <= int(when[gt_key]):
                return False
    if "days_since_first_lte" in when:
        if days_since_first is None or int(days_since_first) > int(
            when["days_since_first_lte"]
        ):
            return False
    if "days_since_first" in when:
        if days_since_first is None or int(days_since_first) != int(
            when["days_since_first"]
        ):
            return False
    if "fg_new" in when:
        if fg_new is None or int(fg_new) != int(when["fg_new"]):
            return False
    if "total_g_lte" in when:
        if total_g is None or int(total_g) > int(when["total_g_lte"]):
            return False
    if "prev_final_game_gte" in when:
        if prev_final_game is None or int(prev_final_game) < int(
            when["prev_final_game_gte"]
        ):
            return False
    return True


def _apply_auto_signals(
    signals: list[Any],
    *,
    days_since_first: int | None,
    fg_new: int | None,
    first_hit_game: int | None,
    first_cz_hit_game: int | None = None,
    first_at_hit_game: int | None = None,
    first_reg_hit_game: int | None = None,
    total_g: int | None,
    prev_final_game: int | None,
    reasons: list[str],
    best_conf: str,
) -> str:
    for sig in signals:
        if not isinstance(sig, dict):
            continue
        when = sig.get("when") or {}
        if not _when_matches(
            when,
            days_since_first=days_since_first,
            fg_new=fg_new,
            first_hit_game=first_hit_game,
            first_cz_hit_game=first_cz_hit_game,
            first_at_hit_game=first_at_hit_game,
            first_reg_hit_game=first_reg_hit_game,
            total_g=total_g,
            prev_final_game=prev_final_game,
        ):
            continue
        conf = str(sig.get("confidence") or "medium")
        label = str(sig.get("reason") or sig.get("id") or "機種別シグナル")
        src = sig.get("source")
        if src:
            label = f"{label}[{src}]"
        reasons.append(label)
        if _CONF_RANK.get(conf, 0) > _CONF_RANK.get(best_conf, 0):
            best_conf = conf
    return best_conf


def detect_reset_verdict(
    shop_key: str,
    cd_dai: str,
    business_date: date,
    *,
    total_g: int | None = None,
    fg_new: int | None = None,
    cd_kisyu: str | None = None,
    machine_name: str | None = None,
    machine_key: str | None = None,
    days_since_first: int | None = None,
    install_date: str | None = None,
    first_hit_game: int | None = None,
    first_cz_hit_game: int | None = None,
    first_at_hit_game: int | None = None,
    first_reg_hit_game: int | None = None,
    prev_final_game: int | None = None,
) -> ResetVerdict:
    """リセ判定の詳細。自動採用は confidence を見て決める。"""
    cfg = (_load_reset_rules().get("defaults") or {})
    min_conf = str(cfg.get("auto_reset_min_confidence") or "high")
    use_low_auto = bool(cfg.get("use_low_total_g_as_auto", False))
    low_max = int(cfg.get("low_total_g_max") or 220)

    reasons: list[str] = []
    best_conf = "none"
    machine_rule = _match_machine_rule(
        cd_kisyu=cd_kisyu,
        machine_name=machine_name,
        machine_key=machine_key,
    )
    rule_id = str(machine_rule.get("id")) if machine_rule else None
    had_high = False

    install = install_date or _install_date_index().get((shop_key, cd_dai))
    if install and install == business_date.isoformat():
        reasons.append("導入日が当日")
        best_conf = "high"
        had_high = True
    if fg_new == 1:
        reasons.append("fg_new=1（パチタウン新台フラグ）")
        best_conf = "high"
        had_high = True

    # 全台デフォルト信号（初見日など）
    best_conf = _apply_auto_signals(
        list(cfg.get("auto_signals") or []),
        days_since_first=days_since_first,
        fg_new=fg_new,
        first_hit_game=first_hit_game,
        first_cz_hit_game=first_cz_hit_game,
        first_at_hit_game=first_at_hit_game,
        first_reg_hit_game=first_reg_hit_game,
        total_g=total_g,
        prev_final_game=prev_final_game,
        reasons=reasons,
        best_conf=best_conf,
    )

    # 機種別
    if machine_rule:
        best_conf = _apply_auto_signals(
            list(machine_rule.get("auto_signals") or []),
            days_since_first=days_since_first,
            fg_new=fg_new,
            first_hit_game=first_hit_game,
            first_cz_hit_game=first_cz_hit_game,
            first_at_hit_game=first_at_hit_game,
            first_reg_hit_game=first_reg_hit_game,
            total_g=total_g,
            prev_final_game=prev_final_game,
            reasons=reasons,
            best_conf=best_conf,
        )

    low_hint = False
    if total_g is not None and total_g <= low_max:
        low_hint = True
        reasons.append(f"総回転が少ない({total_g}G≦{low_max})※弱いヒント[ptown]")
        if best_conf == "none":
            best_conf = "low"

    if (
        low_hint
        and machine_rule
        and bool(machine_rule.get("allow_low_total_g_auto"))
        and use_low_auto
    ):
        if _CONF_RANK.get(best_conf, 0) < _CONF_RANK["medium"]:
            best_conf = "medium"
            reasons.append("機種設定により低回転を中信頼として採用")

    vetoed = False
    if machine_rule and not had_high:
        for sig in machine_rule.get("against_signals") or []:
            if not isinstance(sig, dict):
                continue
            when = sig.get("when") or {}
            if not _when_matches(
                when,
                days_since_first=days_since_first,
                fg_new=fg_new,
                first_hit_game=first_hit_game,
                first_cz_hit_game=first_cz_hit_game,
                first_at_hit_game=first_at_hit_game,
                first_reg_hit_game=first_reg_hit_game,
                total_g=total_g,
                prev_final_game=prev_final_game,
            ):
                continue
            effect = str(sig.get("effect") or "veto_below_high")
            label = str(sig.get("reason") or sig.get("id") or "機種仕様と矛盾")
            src = sig.get("source")
            if src:
                label = f"{label}[{src}]"
            reasons.append(label)
            if effect == "veto_below_high":
                vetoed = True
                best_conf = "none"

    is_reset = (
        (not vetoed)
        and _meets_min_confidence(best_conf, min_conf)
        and best_conf != "none"
    )
    if best_conf == "low" and not use_low_auto:
        is_reset = False

    if not reasons:
        reasons = ("根拠なし",)
        best_conf = "none"

    return ResetVerdict(
        is_reset=is_reset,
        confidence=best_conf,
        reasons=tuple(reasons),
        machine_rule_id=rule_id,
    )


def detect_is_reset_for_notify(
    shop_key: str,
    cd_dai: str,
    business_date: date,
    *,
    total_g: int | None = None,
    fg_new: int | None = None,
    cd_kisyu: str | None = None,
    machine_name: str | None = None,
    days_since_first: int | None = None,
    install_date: str | None = None,
    first_hit_game: int | None = None,
    first_cz_hit_game: int | None = None,
    first_at_hit_game: int | None = None,
    first_reg_hit_game: int | None = None,
    prev_final_game: int | None = None,
    **_: Any,
) -> bool:
    """Discord / ハイエナ監視向け。台の実機種で判定。sub tier は is_reset を立てない。"""
    _, is_reset = resolve_reset_for_notify(
        shop_key,
        cd_dai,
        business_date,
        total_g=total_g,
        fg_new=fg_new,
        cd_kisyu=cd_kisyu,
        machine_name=machine_name,
        days_since_first=days_since_first,
        install_date=install_date,
        first_hit_game=first_hit_game,
        first_cz_hit_game=first_cz_hit_game,
        first_at_hit_game=first_at_hit_game,
        first_reg_hit_game=first_reg_hit_game,
        prev_final_game=prev_final_game,
    )
    return is_reset


def detect_is_reset(
    shop_key: str,
    cd_dai: str,
    business_date: date,
    *,
    total_g: int | None = None,
    fg_new: int | None = None,
    cd_kisyu: str | None = None,
    machine_name: str | None = None,
    machine_key: str | None = None,
    days_since_first: int | None = None,
    install_date: str | None = None,
    first_hit_game: int | None = None,
    first_cz_hit_game: int | None = None,
    first_at_hit_game: int | None = None,
    first_reg_hit_game: int | None = None,
    prev_final_game: int | None = None,
) -> bool:
    return detect_reset_verdict(
        shop_key,
        cd_dai,
        business_date,
        total_g=total_g,
        fg_new=fg_new,
        cd_kisyu=cd_kisyu,
        machine_name=machine_name,
        machine_key=machine_key,
        days_since_first=days_since_first,
        install_date=install_date,
        first_hit_game=first_hit_game,
        first_cz_hit_game=first_cz_hit_game,
        first_at_hit_game=first_at_hit_game,
        first_reg_hit_game=first_reg_hit_game,
        prev_final_game=prev_final_game,
    ).is_reset


def _as_optional_int(value: Any) -> int | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text == "" or text.lower() == "nan":
        return None
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return None


def _as_business_date(value: Any) -> date | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    try:
        return pd.to_datetime(value, errors="coerce").date()
    except (TypeError, ValueError):
        return None


def annotate_reset_columns(df: pd.DataFrame) -> pd.DataFrame:
    """設定研究用に is_reset / reset_confidence / reset_reasons を付与。"""
    if df.empty:
        return df
    out = df.copy()
    # 同一台の前日最終G（公開記事のリセ候補材料）
    if "final_game" in out.columns and "cd_dai" in out.columns and "date" in out.columns:
        tmp = out.sort_values(["cd_dai", "date"]).copy()
        tmp["_prev_final_game"] = (
            pd.to_numeric(tmp["final_game"], errors="coerce")
            .groupby(tmp["cd_dai"])
            .shift(1)
        )
        out = out.join(tmp["_prev_final_game"])
    else:
        out["_prev_final_game"] = None

    is_reset: list[int] = []
    confs: list[str] = []
    reasons: list[str] = []
    rule_ids: list[str] = []
    for row in out.itertuples(index=False):
        biz = _as_business_date(getattr(row, "date", None))
        shop = str(getattr(row, "shop_key", "") or "")
        dai = str(getattr(row, "cd_dai", "") or "")
        if biz is None or not shop or not dai:
            is_reset.append(0)
            confs.append("none")
            reasons.append("根拠なし")
            rule_ids.append("")
            continue
        first_hit = _as_optional_int(getattr(row, "first_hit_game_proxy", None))
        first_cz = _as_optional_int(getattr(row, "first_cz_hit_game_proxy", None))
        first_at = _as_optional_int(getattr(row, "first_at_hit_game_proxy", None))
        first_reg = _as_optional_int(getattr(row, "first_reg_hit_game_proxy", None))
        install_raw = getattr(row, "install_date", None)
        install = None
        if install_raw is not None and not (
            isinstance(install_raw, float) and pd.isna(install_raw)
        ):
            install = str(install_raw)
        verdict = detect_reset_verdict(
            shop,
            dai,
            biz,
            total_g=_as_optional_int(getattr(row, "total_g", None)),
            fg_new=_as_optional_int(getattr(row, "fg_new", None)),
            cd_kisyu=str(getattr(row, "cd_kisyu", "") or "") or None,
            machine_name=str(getattr(row, "machine_name", "") or "") or None,
            days_since_first=_as_optional_int(getattr(row, "days_since_first", None)),
            install_date=install,
            first_hit_game=first_hit,
            first_cz_hit_game=first_cz,
            first_at_hit_game=first_at,
            first_reg_hit_game=first_reg,
            prev_final_game=_as_optional_int(getattr(row, "_prev_final_game", None)),
        )
        is_reset.append(1 if verdict.is_reset else 0)
        confs.append(verdict.confidence)
        reasons.append(" / ".join(verdict.reasons))
        rule_ids.append(verdict.machine_rule_id or "")
    out["is_reset"] = is_reset
    out["reset_confidence"] = confs
    out["reset_reasons"] = reasons
    out["reset_rule_id"] = rule_ids
    out.drop(columns=["_prev_final_game"], inplace=True, errors="ignore")
    return out
