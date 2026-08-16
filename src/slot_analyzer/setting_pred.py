"""設定狙いの日次予測・検証ログ。

保存先: data/setting_preds/YYYY-MM-DD.yaml
主戦場: 新堀川 / サブ: オメガ寺町・アミューズ
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import yaml

from slot_analyzer.config import PROJECT_ROOT, load_config

PRED_DIR = PROJECT_ROOT / "data" / "setting_preds"

ShopRole = Literal["main", "sub"]
Confidence = Literal["A", "B", "C"]
Action = Literal["play", "skip"]
Grade = Literal["o", "delta", "x", "skip_correct", "pending"]

DEFAULT_SHOPS: tuple[tuple[str, ShopRole], ...] = (
    ("super_dome_shinhorikawa", "main"),
    ("entertainment_omega_teramachi", "sub"),
    ("amuse_kawaramachi_marutamachi", "sub"),
)

GRADE_LABELS: dict[str, str] = {
    "o": "○ 本命が仮説どおり",
    "delta": "△ 方向は合ったが台ミス",
    "x": "× 仮説外れ",
    "skip_correct": "見送り正（打たず薄かった）",
    "pending": "未採点",
}

SHOP_ALIASES: dict[str, str] = {
    "shinhorikawa": "super_dome_shinhorikawa",
    "shinhori": "super_dome_shinhorikawa",
    "dome": "super_dome_shinhorikawa",
    "新堀川": "super_dome_shinhorikawa",
    "omega": "entertainment_omega_teramachi",
    "オメガ": "entertainment_omega_teramachi",
    "amuse": "amuse_kawaramachi_marutamachi",
    "アミューズ": "amuse_kawaramachi_marutamachi",
    "lucky": "kyoto_ekimae_lucky",
    "駅前ラッキー": "kyoto_ekimae_lucky",
    "京都駅前ラッキー": "kyoto_ekimae_lucky",
    "dipper": "big_dipper_kyoto_ekimae",
    "ディッパー": "big_dipper_kyoto_ekimae",
    "ディッパー駅前": "big_dipper_kyoto_ekimae",
    "BIGディッパー京都駅前": "big_dipper_kyoto_ekimae",
}


@dataclass(frozen=True)
class SummaryCounts:
    total: int
    o: int
    delta: int
    x: int
    skip_correct: int
    pending: int
    play: int
    skip: int

    @property
    def graded(self) -> int:
        return self.o + self.delta + self.x + self.skip_correct

    @property
    def hit_rate(self) -> float | None:
        """○ + 見送り正 / 採点済み."""
        if self.graded <= 0:
            return None
        return (self.o + self.skip_correct) / self.graded


def pred_path(business_date: date | str) -> Path:
    if isinstance(business_date, str):
        business_date = date.fromisoformat(business_date)
    return PRED_DIR / f"{business_date.isoformat()}.yaml"


def resolve_shop_key(raw: str) -> str:
    key = raw.strip()
    if key in SHOP_ALIASES:
        return SHOP_ALIASES[key]
    cfg = load_config()
    if key in cfg.shops:
        return key
    lowered = key.lower()
    for alias, shop_key in SHOP_ALIASES.items():
        if alias.lower() == lowered:
            return shop_key
    for shop_key, shop in cfg.shops.items():
        if shop.name == key or shop_key == lowered:
            return shop_key
    raise KeyError(f"不明な店舗: {raw}")


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def _empty_shop(role: ShopRole) -> dict[str, Any]:
    return {
        "role": role,
        "hypothesis": "",
        "confidence": "C",
        "action": "skip",
        "picks": [],
        "verification": {
            "grade": "pending",
            "notes": "",
            "results": [],
            "graded_at": None,
        },
    }


def new_day_payload(business_date: date) -> dict[str, Any]:
    shops: dict[str, Any] = {}
    for shop_key, role in DEFAULT_SHOPS:
        shops[shop_key] = _empty_shop(role)
    return {
        "date": business_date.isoformat(),
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "play_day": False,
        "bankroll_note": "",
        "shops": shops,
    }


def load_day(business_date: date | str) -> dict[str, Any] | None:
    path = pred_path(business_date)
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        payload = yaml.safe_load(handle) or {}
    return payload


def save_day(payload: dict[str, Any]) -> Path:
    business_date = payload.get("date")
    if not business_date:
        raise ValueError("payload.date が必要です")
    path = pred_path(str(business_date))
    path.parent.mkdir(parents=True, exist_ok=True)
    out = deepcopy(payload)
    out["updated_at"] = _now_iso()
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(
            out,
            handle,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
    return path


def ensure_day(business_date: date | str, *, overwrite: bool = False) -> tuple[Path, dict[str, Any], bool]:
    if isinstance(business_date, str):
        business_date = date.fromisoformat(business_date)
    path = pred_path(business_date)
    if path.exists() and not overwrite:
        payload = load_day(business_date)
        assert payload is not None
        changed = False
        shops = payload.setdefault("shops", {})
        for shop_key, role in DEFAULT_SHOPS:
            if shop_key not in shops:
                shops[shop_key] = _empty_shop(role)
                changed = True
        if changed:
            path = save_day(payload)
        return path, payload, False
    payload = new_day_payload(business_date)
    path = save_day(payload)
    return path, payload, True


def parse_pick(raw: str) -> dict[str, str]:
    """機種:台番:理由 または 機種/台番/理由."""
    text = raw.strip()
    for sep in (":", "/", "|"):
        if sep in text:
            parts = [p.strip() for p in text.split(sep)]
            break
    else:
        parts = [text]
    while len(parts) < 3:
        parts.append("")
    machine, dai, reason = parts[0], parts[1], parts[2]
    if not machine:
        raise ValueError(f"ピック形式が不正: {raw} （機種:台番:理由）")
    return {
        "machine": machine,
        "dai": dai,
        "reason": reason,
        "confidence": "",
    }


def set_shop_prediction(
    payload: dict[str, Any],
    shop_key: str,
    *,
    hypothesis: str | None = None,
    confidence: str | None = None,
    action: str | None = None,
    picks: list[dict[str, str]] | None = None,
    replace_picks: bool = False,
    clear_picks: bool = False,
) -> dict[str, Any]:
    shops = payload.setdefault("shops", {})
    if shop_key not in shops:
        role = "main" if shop_key == "super_dome_shinhorikawa" else "sub"
        shops[shop_key] = _empty_shop(role)  # type: ignore[arg-type]
    shop = shops[shop_key]
    if hypothesis is not None:
        shop["hypothesis"] = hypothesis.strip()
    if confidence is not None:
        conf = confidence.strip().upper()
        if conf not in {"A", "B", "C"}:
            raise ValueError("confidence は A/B/C")
        shop["confidence"] = conf
    if action is not None:
        act = action.strip().lower()
        if act not in {"play", "skip"}:
            raise ValueError("action は play/skip")
        shop["action"] = act
    if clear_picks:
        shop["picks"] = []
    elif picks is not None:
        if replace_picks:
            shop["picks"] = picks
        else:
            existing = list(shop.get("picks") or [])
            existing.extend(picks)
            shop["picks"] = existing
    return shop


def set_verification(
    payload: dict[str, Any],
    shop_key: str,
    *,
    grade: str,
    notes: str = "",
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    grade_key = grade.strip().lower()
    aliases = {
        "○": "o",
        "o": "o",
        "ok": "o",
        "hit": "o",
        "△": "delta",
        "delta": "delta",
        "d": "delta",
        "×": "x",
        "x": "x",
        "miss": "x",
        "skip": "skip_correct",
        "skip_correct": "skip_correct",
        "見送り": "skip_correct",
        "pending": "pending",
    }
    resolved = aliases.get(grade_key)
    if resolved is None:
        raise ValueError(f"grade 不正: {grade} （o/delta/x/skip_correct/pending）")
    shops = payload.setdefault("shops", {})
    if shop_key not in shops:
        raise KeyError(f"予測に店舗がありません: {shop_key}")
    ver = shops[shop_key].setdefault(
        "verification",
        {"grade": "pending", "notes": "", "results": [], "graded_at": None},
    )
    ver["grade"] = resolved
    if notes:
        ver["notes"] = notes.strip()
    if result:
        results = list(ver.get("results") or [])
        results.append(result)
        ver["results"] = results
    ver["graded_at"] = _now_iso() if resolved != "pending" else None
    return ver


def iter_day_files(*, days: int | None = None, since: date | None = None) -> list[Path]:
    PRED_DIR.mkdir(parents=True, exist_ok=True)
    paths = sorted(PRED_DIR.glob("????-??-??.yaml"))
    if since is not None:
        paths = [p for p in paths if p.stem >= since.isoformat()]
    elif days is not None:
        cutoff = (date.today() - timedelta(days=days - 1)).isoformat()
        paths = [p for p in paths if p.stem >= cutoff]
    return paths


def summarize(paths: list[Path]) -> dict[str, Any]:
    by_shop: dict[str, SummaryCounts] = {}
    overall = SummaryCounts(0, 0, 0, 0, 0, 0, 0, 0)

    def bump(counts: SummaryCounts, grade: str, action: str) -> SummaryCounts:
        o = counts.o + (1 if grade == "o" else 0)
        d = counts.delta + (1 if grade == "delta" else 0)
        x = counts.x + (1 if grade == "x" else 0)
        s = counts.skip_correct + (1 if grade == "skip_correct" else 0)
        p = counts.pending + (1 if grade == "pending" else 0)
        play = counts.play + (1 if action == "play" else 0)
        skip = counts.skip + (1 if action == "skip" else 0)
        return SummaryCounts(counts.total + 1, o, d, x, s, p, play, skip)

    day_count = 0
    for path in paths:
        payload = load_day(path.stem)
        if not payload:
            continue
        day_count += 1
        for shop_key, shop in (payload.get("shops") or {}).items():
            grade = ((shop.get("verification") or {}).get("grade") or "pending").lower()
            action = (shop.get("action") or "skip").lower()
            if shop_key not in by_shop:
                by_shop[shop_key] = SummaryCounts(0, 0, 0, 0, 0, 0, 0, 0)
            by_shop[shop_key] = bump(by_shop[shop_key], grade, action)
            overall = bump(overall, grade, action)

    return {
        "days": day_count,
        "overall": overall,
        "by_shop": by_shop,
    }


def format_day(payload: dict[str, Any], *, shop_names: dict[str, str] | None = None) -> str:
    shop_names = shop_names or {}
    lines = [
        f"# 設定予測 {payload.get('date')}",
        f"play_day: {payload.get('play_day')}",
    ]
    note = (payload.get("bankroll_note") or "").strip()
    if note:
        lines.append(f"note: {note}")
    lines.append("")
    for shop_key, shop in (payload.get("shops") or {}).items():
        name = shop_names.get(shop_key, shop_key)
        role = shop.get("role", "?")
        hyp = shop.get("hypothesis") or "（未記入）"
        conf = shop.get("confidence", "?")
        action = shop.get("action", "?")
        ver = shop.get("verification") or {}
        grade = ver.get("grade", "pending")
        grade_label = GRADE_LABELS.get(str(grade), str(grade))
        lines.append(f"## [{role}] {name}")
        lines.append(f"- 仮説: {hyp}")
        lines.append(f"- 信頼度: {conf} / 行動: {action}")
        picks = shop.get("picks") or []
        if picks:
            for pick in picks:
                lines.append(
                    f"- 本命: {pick.get('machine', '?')} "
                    f"#{pick.get('dai', '?')} - {pick.get('reason', '')}"
                )
        else:
            lines.append("- 本命: （なし）")
        lines.append(f"- 採点: {grade_label}")
        if ver.get("notes"):
            lines.append(f"- 検証メモ: {ver['notes']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def format_summary(summary: dict[str, Any], *, shop_names: dict[str, str] | None = None) -> str:
    shop_names = shop_names or {}
    overall: SummaryCounts = summary["overall"]
    lines = [
        f"# 設定予測まとめ（{summary['days']}日分）",
        _counts_line("全体", overall),
        "",
        "## 店舗別",
    ]
    for shop_key, counts in summary["by_shop"].items():
        name = shop_names.get(shop_key, shop_key)
        lines.append(_counts_line(name, counts))
    lines.append("")
    lines.append(
        "判定: ○=本命一致 / △=方向のみ / ×=仮説外れ / 見送り正=打たず正解"
    )
    return "\n".join(lines) + "\n"


def _counts_line(label: str, c: SummaryCounts) -> str:
    rate = c.hit_rate
    rate_s = f"{rate:.0%}" if rate is not None else "-"
    return (
        f"- {label}: 件数{c.total}  ○{c.o} △{c.delta} ×{c.x} "
        f"見送り正{c.skip_correct} 未採点{c.pending}  "
        f"打つ{c.play}/見送り{c.skip}  有効率{rate_s}"
    )
