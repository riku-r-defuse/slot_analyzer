"""リセ Hist 傾向レポート — CZ/AT/REG 初当G × 恩恵メモ対照.

detail 取得で DB に貯まった first_*_hit_game_proxy を機種別に集計し、
reset_benefit_notes の天井短縮と照合して confirmed 候補を洗い出す。
"""
from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from slot_analyzer.config import CONFIG_DIR, PROJECT_ROOT, load_config
from slot_analyzer.hyena_reset import _match_machine_rule, clear_install_date_cache

RESET_RULES_PATH = CONFIG_DIR / "hyena" / "reset_detection.yaml"
REPORT_DIR = PROJECT_ROOT / "data" / "reports"
TZ = ZoneInfo("Asia/Tokyo")

CEILING_RE = re.compile(r"(\d{3,4})\s*G")
NON_G_BENEFIT_MARKERS = (
    "朝一",
    "約50%",
    "50%",
    "確率",
    "液晶",
    "クエストテーブル",
    "モード",
    "抽選",
    "シャッター",
)


@dataclass(frozen=True)
class HitStats:
    n: int = 0
    p10: int | None = None
    p25: int | None = None
    median: int | None = None
    p75: int | None = None
    p90: int | None = None
    le10: int = 0
    top_values: tuple[tuple[int, int], ...] = ()

    @property
    def has_data(self) -> bool:
        return self.n > 0


@dataclass
class MachineTrend:
    machine_id: str
    display_name: str
    benefit: str = ""
    hist_signature: str = ""
    benefit_ceiling_g: int | None = None
    benefit_band_max: int | None = None
    signal_kind: str = "unknown"  # cz | at | reg | non_g | unknown
    cz: HitStats = field(default_factory=HitStats)
    at: HitStats = field(default_factory=HitStats)
    reg: HitStats = field(default_factory=HitStats)
    any_hit: HitStats = field(default_factory=HitStats)
    band_hits: int = 0
    band_rate_pct: float | None = None
    readiness: str = "no_data"
    note: str = ""


def _percentile(sorted_vals: list[int], pct: float) -> int | None:
    if not sorted_vals:
        return None
    idx = max(0, min(len(sorted_vals) - 1, int(len(sorted_vals) * pct / 100)))
    return sorted_vals[idx]


def _hit_stats(values: list[int]) -> HitStats:
    if not values:
        return HitStats()
    vals = sorted(values)
    top = Counter(vals).most_common(5)
    return HitStats(
        n=len(vals),
        p10=_percentile(vals, 10),
        p25=_percentile(vals, 25),
        median=_percentile(vals, 50),
        p75=_percentile(vals, 75),
        p90=_percentile(vals, 90),
        le10=sum(1 for v in vals if v <= 10),
        top_values=tuple(top),
    )


def _parse_ceiling_g(benefit: str) -> int | None:
    m = CEILING_RE.search(benefit or "")
    if not m:
        return None
    return int(m.group(1))


def _infer_signal_kind(benefit: str, machine_id: str) -> str:
    if machine_id == "tokyo_ghoul":
        return "cz"
    text = benefit or ""
    if any(m in text for m in NON_G_BENEFIT_MARKERS):
        return "non_g"
    # CZ短縮型（グール同型）は天井Gがあっても AT 扱いしない
    if re.search(r"CZ間?\s*\d{3}", text, flags=re.IGNORECASE) or any(
        token in text for token in ("CZ間", "CZ天井", "リセ後CZ", "CZ短縮")
    ):
        return "cz"
    if _parse_ceiling_g(text) is not None:
        return "at"
    if "CZ" in text.upper() or "cz" in text:
        return "cz"
    return "unknown"


def _load_benefit_index() -> dict[str, dict[str, Any]]:
    if not RESET_RULES_PATH.exists():
        return {}
    raw = yaml.safe_load(RESET_RULES_PATH.read_text(encoding="utf-8")) or {}
    out: dict[str, dict[str, Any]] = {}
    for row in raw.get("reset_benefit_notes") or []:
        if isinstance(row, dict) and row.get("machine"):
            out[str(row["machine"])] = row
    return out


def _ensure_hist_columns(conn: sqlite3.Connection) -> set[str]:
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(ptown_machine_daily)").fetchall()
    }
    for column in (
        "first_hit_game_proxy",
        "first_cz_hit_game_proxy",
        "first_at_hit_game_proxy",
        "first_reg_hit_game_proxy",
    ):
        if column not in columns:
            conn.execute(
                f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} INTEGER"
            )
            columns.add(column)
    return columns


def _band_hits(values: list[int], *, ceiling: int, floor: int = 10, alpha: int = 50) -> tuple[int, float | None]:
    if not values:
        return 0, None
    hi = ceiling + alpha
    hits = sum(1 for v in values if floor < v <= hi)
    return hits, round(100.0 * hits / len(values), 1)


def _readiness(
    *,
    trend: MachineTrend,
    primary: HitStats,
) -> tuple[str, str]:
    if trend.hist_signature == "confirmed":
        return "confirmed", "ユーザー確認済み"
    if trend.signal_kind == "non_g":
        return "non_g", "G型以外（朝一率/液晶/確率など別シグナル）"
    if primary.n < 5:
        return "need_data", f"サンプル不足（n={primary.n}、目安10+）"
    if trend.benefit_ceiling_g is None:
        return "no_ceiling", "恩恵メモに天井Gが取れない"
    if primary.le10 > primary.n * 0.6:
        return "reg_noise", "0-10G REGノイズが多い。AT/CZ列の再取得を優先"
    if trend.band_rate_pct is None:
        return "need_data", "帯内率未算出"
    if trend.band_rate_pct >= 35 and primary.median is not None:
        if primary.median <= (trend.benefit_band_max or 9999):
            return "candidate", f"天井+50G帯に{ trend.band_rate_pct }%集中。現場1件確認でmedium候補"
    if trend.band_rate_pct >= 70:
        return "wide_band", f"帯内{trend.band_rate_pct}%と広すぎ。据え浅初当の可能性"
    return "watch", "分布は見え始め。据え日と比較してから"


def load_hist_rows(
    *,
    start: date | None = None,
    end: date | None = None,
    shop_keys: list[str] | None = None,
) -> tuple[list[dict[str, Any]], set[str], dict[str, int], dict[str, int]]:
    """DB から Hist proxy 行を読む。戻り: rows, columns, shop_counts, proxy_counts."""
    cfg = load_config()
    clear_install_date_cache()
    conn = sqlite3.connect(cfg.storage.sqlite_path)
    conn.row_factory = sqlite3.Row
    columns = _ensure_hist_columns(conn)

    clauses = ["is_detail_complete = 1"]
    params: list[Any] = []
    if start:
        clauses.append("date >= ?")
        params.append(start.isoformat())
    if end:
        clauses.append("date <= ?")
        params.append(end.isoformat())
    if shop_keys:
        placeholders = ",".join("?" for _ in shop_keys)
        clauses.append(f"shop_key IN ({placeholders})")
        params.extend(shop_keys)

    where = " AND ".join(clauses)
    query = f"""
        SELECT shop_key, date, cd_dai, cd_kisyu, machine_name,
               first_hit_game_proxy, first_cz_hit_game_proxy,
               first_at_hit_game_proxy, first_reg_hit_game_proxy
        FROM ptown_machine_daily
        WHERE {where}
    """
    rows = [dict(r) for r in conn.execute(query, params).fetchall()]
    shop_counts: dict[str, int] = Counter(r["shop_key"] for r in rows)
    proxy_counts = {
        "first_hit_game_proxy": sum(1 for r in rows if r.get("first_hit_game_proxy") is not None),
        "first_cz_hit_game_proxy": sum(
            1 for r in rows if r.get("first_cz_hit_game_proxy") is not None
        ),
        "first_at_hit_game_proxy": sum(
            1 for r in rows if r.get("first_at_hit_game_proxy") is not None
        ),
        "first_reg_hit_game_proxy": sum(
            1 for r in rows if r.get("first_reg_hit_game_proxy") is not None
        ),
    }

    conn.close()
    return rows, columns, dict(shop_counts), proxy_counts


def build_machine_trends(
    rows: list[dict[str, Any]],
    *,
    benefit_index: dict[str, dict[str, Any]] | None = None,
    min_any_samples: int = 1,
) -> list[MachineTrend]:
    benefit_index = benefit_index or _load_benefit_index()
    grouped: dict[str, dict[str, list[int]]] = defaultdict(
        lambda: {"cz": [], "at": [], "reg": [], "any": [], "names": []}
    )

    for row in rows:
        mid_match = _match_machine_rule(
            cd_kisyu=str(row.get("cd_kisyu") or "") or None,
            machine_name=str(row.get("machine_name") or "") or None,
            machine_key=None,
        )
        if not mid_match:
            continue
        mid = str(mid_match["id"])
        bucket = grouped[mid]
        bucket["names"].append(str(row.get("machine_name") or ""))
        for key, col in (
            ("any", "first_hit_game_proxy"),
            ("cz", "first_cz_hit_game_proxy"),
            ("at", "first_at_hit_game_proxy"),
            ("reg", "first_reg_hit_game_proxy"),
        ):
            val = row.get(col)
            if val is not None and val != "":
                try:
                    bucket[key].append(int(val))
                except (TypeError, ValueError):
                    pass

    trends: list[MachineTrend] = []
    for mid, bucket in grouped.items():
        if len(bucket["any"]) + len(bucket["cz"]) + len(bucket["at"]) + len(bucket["reg"]) < min_any_samples:
            continue
        note_row = benefit_index.get(mid, {})
        benefit = str(note_row.get("benefit") or "")
        hist_sig = str(note_row.get("hist_signature") or "")
        ceiling = _parse_ceiling_g(benefit)
        if mid == "tokyo_ghoul" and ceiling is None:
            ceiling = 200
        signal_kind = _infer_signal_kind(benefit, mid)
        cz_s = _hit_stats(bucket["cz"])
        at_s = _hit_stats(bucket["at"])
        reg_s = _hit_stats(bucket["reg"])
        any_s = _hit_stats(bucket["any"])

        if signal_kind == "cz":
            primary = cz_s if cz_s.has_data else any_s
            band_vals = bucket["cz"] or bucket["any"]
        elif signal_kind == "at":
            primary = at_s if at_s.has_data else any_s
            band_vals = bucket["at"] or bucket["any"]
        else:
            primary = any_s
            band_vals = bucket["any"]

        band_hits, band_rate = (0, None)
        if ceiling is not None and band_vals:
            band_hits, band_rate = _band_hits(band_vals, ceiling=ceiling)

        names = bucket["names"]
        display = Counter(names).most_common(1)[0][0] if names else mid
        trend = MachineTrend(
            machine_id=mid,
            display_name=display[:32],
            benefit=benefit,
            hist_signature=hist_sig or ("confirmed" if mid == "tokyo_ghoul" else "pending"),
            benefit_ceiling_g=ceiling,
            benefit_band_max=ceiling + 50 if ceiling else None,
            signal_kind=signal_kind,
            cz=cz_s,
            at=at_s,
            reg=reg_s,
            any_hit=any_s,
            band_hits=band_hits,
            band_rate_pct=band_rate,
        )
        trend.readiness, trend.note = _readiness(trend=trend, primary=primary)
        trends.append(trend)

    trends.sort(key=lambda t: (-max(t.cz.n, t.at.n, t.any_hit.n), t.machine_id))
    return trends


PROGRESS_ORDER = (
    "confirmed",
    "candidate",
    "watch",
    "wide_band",
    "reg_noise",
    "need_data",
    "no_data",
    "no_ceiling",
    "non_g",
)

PROGRESS_LABELS = {
    "confirmed": "確定（YAML confirmed）",
    "candidate": "medium候補（現場1件で上げられる）",
    "watch": "分布見え始め（据え比較待ち）",
    "wide_band": "帯が広すぎ（据え浅初当の疑い）",
    "reg_noise": "REGノイズ多い（CZ/AT再取得優先）",
    "need_data": "サンプル不足",
    "no_data": "Hist未取得（恩恵メモあるが0件）",
    "no_ceiling": "天井Gなし（恩恵メモ要整備）",
    "non_g": "G型以外（朝一/液晶など）",
}


def _primary_n(t: MachineTrend) -> int:
    if t.signal_kind == "cz":
        return t.cz.n
    if t.signal_kind == "at":
        return t.at.n
    return max(t.cz.n, t.at.n, t.any_hit.n)


def build_progress_board(
    trends: list[MachineTrend],
    *,
    benefit_index: dict[str, dict[str, Any]] | None = None,
) -> dict[str, list[MachineTrend]]:
    """機種別進捗ボード。恩恵メモ機種で Hist 0件は no_data として足す。"""
    benefit_index = benefit_index or _load_benefit_index()
    board: dict[str, list[MachineTrend]] = {k: [] for k in PROGRESS_ORDER}
    seen = set()
    for t in trends:
        if not t.benefit and t.hist_signature not in {"confirmed", "n/a"}:
            # 恩恵メモなし機種は進捗ボードの対象外（分布は下段）
            continue
        key = t.readiness if t.readiness in board else "watch"
        board[key].append(t)
        seen.add(t.machine_id)

    for mid, note_row in benefit_index.items():
        if mid in seen:
            continue
        benefit = str(note_row.get("benefit") or "")
        hist_sig = str(note_row.get("hist_signature") or "pending")
        if hist_sig == "n/a" and not benefit:
            continue
        ceiling = _parse_ceiling_g(benefit)
        signal_kind = _infer_signal_kind(benefit, mid)
        trend = MachineTrend(
            machine_id=mid,
            display_name=mid,
            benefit=benefit,
            hist_signature=hist_sig,
            benefit_ceiling_g=ceiling,
            benefit_band_max=ceiling + 50 if ceiling else None,
            signal_kind=signal_kind,
            readiness="confirmed" if hist_sig == "confirmed" else "no_data",
            note=(
                "ユーザー確認済み（Histサンプルなし）"
                if hist_sig == "confirmed"
                else "恩恵メモあり・Hist 0件"
            ),
        )
        board[trend.readiness].append(trend)

    for key in board:
        board[key].sort(key=lambda t: (-_primary_n(t), t.machine_id))
    return board


def format_progress_board_markdown(
    board: dict[str, list[MachineTrend]],
    *,
    start: date | None = None,
    end: date | None = None,
    stamp: str | None = None,
) -> str:
    now = stamp or datetime.now(TZ).strftime("%Y-%m-%d %H:%M JST")
    period = f"{start or '?'} 〜 {end or '?'}"
    total = sum(len(v) for v in board.values())
    lines = [
        "# リセ機種 進捗ボード",
        "",
        f"- 生成: {now}",
        f"- 期間: {period}",
        f"- 対象機種: {total}",
        "",
        "## 件数",
        "",
        "| 状態 | 件数 |",
        "|---|---:|",
    ]
    for key in PROGRESS_ORDER:
        lines.append(f"| {PROGRESS_LABELS[key]} | {len(board.get(key) or [])} |")

    lines.extend(["", "## 一覧", ""])
    for key in PROGRESS_ORDER:
        rows = board.get(key) or []
        lines.append(f"### {PROGRESS_LABELS[key]} ({len(rows)})")
        lines.append("")
        if not rows:
            lines.append("- （なし）")
            lines.append("")
            continue
        for t in rows:
            n = _primary_n(t)
            band = f"帯内{t.band_rate_pct}%" if t.band_rate_pct is not None else "-"
            note = t.note or "-"
            lines.append(
                f"- **{t.machine_id}** ({t.display_name}) "
                f"n={n} {band} / {note}"
            )
        lines.append("")

    lines.extend(
        [
            "## 次の一手",
            "",
            "1. **candidate** … 現場でリセ1台の Hist を確認 → YAML `hist_signature: confirmed`",
            "2. **need_data / no_data** … CDP / detail backfill で Hist を厚くする",
            "3. **reg_noise** … CZ/AT 分離 proxy が入るまで ANY だけで判断しない",
            "4. **watch / wide_band** … 据え日との分布差を見る",
            "",
        ]
    )
    return "\n".join(lines)


def write_progress_board(
    markdown: str,
    *,
    stamp: str | None = None,
) -> tuple[Path, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now(TZ).strftime("%Y%m%dT%H%M%S")
    stamped = REPORT_DIR / f"reset_machine_progress_{stamp}.md"
    latest = REPORT_DIR / "reset_machine_progress_latest.md"
    stamped.write_text(markdown, encoding="utf-8")
    latest.write_text(markdown, encoding="utf-8")
    return stamped, latest


def format_trend_report(
    *,
    trends: list[MachineTrend],
    start: date | None,
    end: date | None,
    shop_counts: dict[str, int],
    columns: set[str],
    total_rows: int,
    proxy_counts: dict[str, int] | None = None,
    progress_board: dict[str, list[MachineTrend]] | None = None,
) -> str:
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M %Z")
    period = f"{start or '?'} 〜 {end or '?'}"
    proxy_counts = proxy_counts or {}
    split_data_n = max(
        proxy_counts.get("first_cz_hit_game_proxy", 0),
        proxy_counts.get("first_at_hit_game_proxy", 0),
        proxy_counts.get("first_reg_hit_game_proxy", 0),
    )
    has_split_data = split_data_n > 0
    board = progress_board or build_progress_board(trends)

    lines = [
        "# リセ Hist 傾向レポート",
        "",
        f"- 生成: {now}",
        f"- 期間: {period}",
        f"- 詳細行: {total_rows}",
        f"- 店舗: {', '.join(f'{k}({v})' for k, v in sorted(shop_counts.items()))}",
        f"- Hist ANY: {proxy_counts.get('first_hit_game_proxy', 0)}行",
        f"- Hist CZ/AT/REG: {proxy_counts.get('first_cz_hit_game_proxy', 0)}/"
        f"{proxy_counts.get('first_at_hit_game_proxy', 0)}/"
        f"{proxy_counts.get('first_reg_hit_game_proxy', 0)}行",
        "",
    ]

    if not has_split_data:
        lines.extend(
            [
                "## 注意",
                "",
                "CZ/AT/REG 分離データがまだありません。",
                "台詳細を再取得すると `first_cz/at/reg_hit_game_proxy` が DB に入り、",
                "次回レポートから恩恵メモとの対照が意味を持ちます。",
                "",
                "現時点では `first_hit_game_proxy`（全種別）のみ参考にしてください。",
                "",
            ]
        )

    benefit_ids = {t.machine_id for t in trends if t.benefit}
    pending = [t for t in trends if t.benefit and t.hist_signature != "confirmed"]
    candidates = board.get("candidate") or []

    lines.extend(
        [
            "## サマリー",
            "",
            f"- 傾向あり機種: {len(trends)}",
            f"- 恩恵メモ対象: {len(benefit_ids)}",
            f"- pending: {len(pending)}",
            f"- medium候補: {len(candidates)}",
            f"- confirmed: {len(board.get('confirmed') or [])}",
            f"- データ不足: {len(board.get('need_data') or []) + len(board.get('no_data') or [])}",
            "",
        ]
    )

    # 進捗ボード（件数＋候補・不足の抜粋）
    lines.extend(
        [
            "## 進捗ボード",
            "",
            "| 状態 | 件数 |",
            "|---|---:|",
        ]
    )
    for key in PROGRESS_ORDER:
        lines.append(f"| {PROGRESS_LABELS[key]} | {len(board.get(key) or [])} |")
    lines.append("")
    lines.append("詳細一覧: `data/reports/reset_machine_progress_latest.md`")
    lines.append("")

    if candidates:
        lines.extend(["## medium 候補（現場1件確認で上げられる）", ""])
        for t in candidates:
            lines.append(
                f"- **{t.machine_id}** ({t.display_name}): {t.note} "
                f"[{t.signal_kind.upper()} n={_primary_n(t)} "
                f"帯内{t.band_rate_pct}%]"
            )
        lines.append("")

    need = (board.get("need_data") or []) + (board.get("no_data") or [])
    if need:
        lines.extend(["## データ不足（優先 backfill）", ""])
        for t in need[:15]:
            lines.append(f"- **{t.machine_id}** ({t.display_name}): {t.note or 'Hist不足'}")
        if len(need) > 15:
            lines.append(f"- …他 {len(need) - 15} 機種")
        lines.append("")

    lines.extend(["## 恩恵メモ × Hist 分布", ""])
    benefit_trends = [t for t in trends if t.benefit]
    if not benefit_trends:
        lines.append("（恩恵メモ機種で Hist サンプルなし）")
    else:
        for t in benefit_trends:
            lines.extend(_format_machine_section(t))

    other = [t for t in trends if not t.benefit and max(t.cz.n, t.at.n, t.any_hit.n) >= 5]
    if other:
        lines.extend(["", "## その他（サンプル5+）", ""])
        for t in other[:20]:
            lines.extend(_format_machine_section(t, compact=True))

    lines.extend(
        [
            "",
            "## 読み方",
            "",
            "- **candidate**: 天井+50G帯に一定割合。リセ確定1台確認で medium 化可",
            "- **reg_noise**: REG 0-10G が多い → CZ/AT列の detail 再取得優先",
            "- **wide_band**: 帯内率が高すぎ → 据えでも浅い初当の可能性",
            "- **non_g**: 朝一率/液晶など G 閾値では判別しない",
            "- **進捗ボード**: confirmed / candidate / データ不足の件数一覧",
            "",
        ]
    )
    return "\n".join(lines)


def _format_machine_section(t: MachineTrend, *, compact: bool = False) -> list[str]:
    sig = t.hist_signature or "-"
    ceil_txt = f"{t.benefit_ceiling_g}G+50" if t.benefit_ceiling_g else "-"
    band_txt = f"{t.band_hits}/{max(t.cz.n, t.at.n, t.any_hit.n)} ({t.band_rate_pct}%)" if t.band_rate_pct is not None else "-"
    header = f"### {t.machine_id} — {t.display_name}"
    meta = f"- 状態: **{t.readiness}** / signature: {sig} / 種別: {t.signal_kind} / 恩恵帯: {ceil_txt} / 帯内: {band_txt}"
    benefit_line = f"- 恩恵: {t.benefit[:80]}" if t.benefit else ""
    note_line = f"- メモ: {t.note}" if t.note else ""

    def _stat_line(label: str, s: HitStats) -> str:
        if not s.has_data:
            return f"- {label}: なし"
        top = ", ".join(f"{g}G×{c}" for g, c in s.top_values[:3])
        return (
            f"- {label}: n={s.n} p25={s.p25} med={s.median} p75={s.p75} "
            f"≤10G={s.le10} top=[{top}]"
        )

    out = [header, meta]
    if benefit_line:
        out.append(benefit_line)
    if note_line:
        out.append(note_line)
    if compact:
        primary = t.cz if t.signal_kind == "cz" else t.at if t.signal_kind == "at" else t.any_hit
        out.append(_stat_line("primary", primary))
    else:
        out.extend(
            [
                _stat_line("CZ", t.cz),
                _stat_line("AT", t.at),
                _stat_line("REG", t.reg),
                _stat_line("ANY", t.any_hit),
            ]
        )
    out.append("")
    return out


def write_trend_report(
    markdown: str,
    *,
    stamp: str | None = None,
) -> tuple[Path, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now(TZ).strftime("%Y%m%dT%H%M%S")
    stamped = REPORT_DIR / f"reset_hist_trends_{stamp}.md"
    latest = REPORT_DIR / "reset_hist_trends_latest.md"
    stamped.write_text(markdown, encoding="utf-8")
    latest.write_text(markdown, encoding="utf-8")
    return stamped, latest


def run_trend_report(
    *,
    days: int = 28,
    start: date | None = None,
    end: date | None = None,
    shop_keys: list[str] | None = None,
) -> tuple[str, Path, Path]:
    end = end or (date.today() - timedelta(days=1))
    start = start or (end - timedelta(days=max(1, days - 1)))
    rows, columns, shop_counts, proxy_counts = load_hist_rows(
        start=start, end=end, shop_keys=shop_keys
    )
    trends = build_machine_trends(rows)
    board = build_progress_board(trends)
    md = format_trend_report(
        trends=trends,
        start=start,
        end=end,
        shop_counts=shop_counts,
        columns=columns,
        total_rows=len(rows),
        proxy_counts=proxy_counts,
        progress_board=board,
    )
    paths = write_trend_report(md)
    progress_md = format_progress_board_markdown(board, start=start, end=end)
    write_progress_board(progress_md)
    return md, paths[0], paths[1]
