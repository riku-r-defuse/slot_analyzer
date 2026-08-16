from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from slot_analyzer.config import AppConfig, ShopConfig, load_config

SHOP_LABELS: dict[str, str] = {
    "super_dome_shinhorikawa": "新堀川",
    "king_kawaramachi": "キング",
    "f1_kyoto_kawaramachi": "F-1",
    "entertainment_omega_teramachi": "オメガ",
    "amuse_kawaramachi_marutamachi": "アミューズ",
    "kyoto_ekimae_lucky": "駅前ラッキー",
    "big_dipper_kyoto_ekimae": "ディッパー駅前",
}

# バックフィル後もこの率以上なら「自動では埋まらなかった」とみなす
RESIDUAL_DETAIL_GAP_RATE = 0.10
RESIDUAL_DETAIL_GAP_MIN = 15


@dataclass(frozen=True)
class ShopFetchSummary:
    shop_key: str
    label: str
    exit_code: int
    has_machine_data: bool
    backend: str | None
    slot_count: int
    minrepo_latest: str | None
    minrepo_days: int
    list_latest: str | None
    list_machines: int
    detail_machines: int
    detail_pct: int
    minrepo_ok: bool
    list_ok: bool
    detail_ok: bool
    status: str  # ok | warn | ng
    residual_detail_gaps: tuple[tuple[str, int, int], ...] = ()
    # (date_iso, missing_count, total_count)

    @property
    def is_ok(self) -> bool:
        return self.status == "ok"

    @property
    def is_warn(self) -> bool:
        return self.status == "warn"


@dataclass(frozen=True)
class UnfixedIssue:
    """自動再取得でも埋まらなかった問題。Discordで人に知らせる用。"""

    shop_key: str
    label: str
    kind: str
    plain: str


def shop_label(shop_key: str, shop: ShopConfig | None = None) -> str:
    if shop is not None:
        return SHOP_LABELS.get(shop_key, shop.name)
    return SHOP_LABELS.get(shop_key, shop_key)


def _short_date(iso_date: str | None) -> str:
    if not iso_date:
        return "-"
    _year, month, day = iso_date.split("-")
    return f"{int(month)}/{int(day)}"


def _assess_status(
    *,
    exit_code: int,
    has_machine_data: bool,
    minrepo_ok: bool,
    list_ok: bool,
    detail_ok: bool,
) -> str:
    if exit_code != 0:
        return "ng"
    if not minrepo_ok:
        return "ng"
    if has_machine_data and (not list_ok or not detail_ok):
        return "warn"
    return "ok"


def business_target_date(as_of: date | None = None) -> date:
    """朝取得の評価対象日。当日の空殻（PAPIMO等）は見ない。"""
    return (as_of or date.today()) - timedelta(days=1)


def _residual_detail_gaps(
    conn: sqlite3.Connection,
    shop_key: str,
    *,
    days: int,
    as_of: date,
) -> tuple[tuple[str, int, int], ...]:
    """直近で詳細がまだ欠けている日（バックフィル後の残り）。

    当日は営業未確定のため除外し、昨日以前だけ見る。
    """
    target = business_target_date(as_of)
    window_start = (target - timedelta(days=max(days, 1) - 1)).isoformat()
    rows = conn.execute(
        """
        SELECT date,
               COUNT(*) AS n,
               SUM(
                 CASE
                   WHEN total_g IS NULL
                    AND (
                      estimated_total_g IS NOT NULL
                      OR toku_count IS NOT NULL
                      OR toku_ratio IS NOT NULL
                    )
                   THEN 1 ELSE 0
                 END
               ) AS missing
        FROM ptown_machine_daily
        WHERE shop_key = ? AND date >= ? AND date <= ?
        GROUP BY date
        ORDER BY date DESC
        """,
        (shop_key, window_start, target.isoformat()),
    ).fetchall()
    out: list[tuple[str, int, int]] = []
    for date_iso, n, missing in rows:
        n_i = int(n or 0)
        m_i = int(missing or 0)
        if n_i <= 0 or m_i <= 0:
            continue
        rate = m_i / n_i
        if rate >= RESIDUAL_DETAIL_GAP_RATE or m_i >= RESIDUAL_DETAIL_GAP_MIN:
            out.append((str(date_iso), m_i, n_i))
    return tuple(out)


def summarize_shop(
    conn: sqlite3.Connection,
    shop: ShopConfig,
    *,
    exit_code: int = 0,
    days: int = 3,
    as_of: date | None = None,
) -> ShopFetchSummary:
    today = as_of or date.today()
    target = business_target_date(today)
    window_start = (today - timedelta(days=max(days, 1))).isoformat()
    has_machine_data = shop.machine_data_backend is not None

    minrepo_latest = conn.execute(
        "SELECT MAX(date) FROM minrepo_daily WHERE shop_key = ? AND date <= ?",
        (shop.key, target.isoformat()),
    ).fetchone()[0]
    minrepo_days = conn.execute(
        """
        SELECT COUNT(DISTINCT date)
        FROM minrepo_daily
        WHERE shop_key = ? AND date >= ? AND date <= ?
        """,
        (shop.key, window_start, target.isoformat()),
    ).fetchone()[0]

    list_latest = None
    list_machines = 0
    detail_machines = 0
    residual_gaps: tuple[tuple[str, int, int], ...] = ()
    if has_machine_data:
        # 当日の空一覧（PAPIMO offset=0 等）を最新と誤認しない
        list_latest = conn.execute(
            """
            SELECT MAX(date) FROM ptown_machine_daily
            WHERE shop_key = ? AND date <= ?
            """,
            (shop.key, target.isoformat()),
        ).fetchone()[0]
        if list_latest:
            list_machines, detail_machines = conn.execute(
                """
                SELECT COUNT(*),
                       SUM(CASE WHEN total_g IS NOT NULL THEN 1 ELSE 0 END)
                FROM ptown_machine_daily
                WHERE shop_key = ? AND date = ?
                """,
                (shop.key, list_latest),
            ).fetchone()
        residual_gaps = _residual_detail_gaps(
            conn, shop.key, days=days, as_of=today
        )

    detail_machines = int(detail_machines or 0)
    detail_pct = int(round(detail_machines * 100 / list_machines)) if list_machines else 0

    minrepo_ok = bool(
        minrepo_latest
        and minrepo_latest >= (target - timedelta(days=1)).isoformat()
    )
    list_ok = True
    detail_ok = True
    if has_machine_data:
        min_list_machines = max(int(shop.slot_count * 0.4), 20)
        list_ok = bool(
            list_latest
            and list_latest >= (target - timedelta(days=1)).isoformat()
            and list_machines >= min_list_machines
        )
        detail_ok = detail_pct >= 30

    status = _assess_status(
        exit_code=exit_code,
        has_machine_data=has_machine_data,
        minrepo_ok=minrepo_ok,
        list_ok=list_ok,
        detail_ok=detail_ok,
    )
    # 最新日はOKでも、直近に埋め残しがあれば warn
    if status == "ok" and residual_gaps:
        status = "warn"

    return ShopFetchSummary(
        shop_key=shop.key,
        label=shop_label(shop.key, shop),
        exit_code=exit_code,
        has_machine_data=has_machine_data,
        backend=shop.machine_data_backend,
        slot_count=shop.slot_count,
        minrepo_latest=minrepo_latest,
        minrepo_days=int(minrepo_days or 0),
        list_latest=list_latest,
        list_machines=int(list_machines or 0),
        detail_machines=detail_machines,
        detail_pct=detail_pct,
        minrepo_ok=minrepo_ok,
        list_ok=list_ok,
        detail_ok=detail_ok,
        status=status,
        residual_detail_gaps=residual_gaps,
    )


def summarize_shops(
    shop_exits: dict[str, int],
    *,
    days: int = 3,
    config: AppConfig | None = None,
    as_of: date | None = None,
) -> list[ShopFetchSummary]:
    cfg = config or load_config()
    summaries: list[ShopFetchSummary] = []
    with sqlite3.connect(cfg.storage.sqlite_path) as conn:
        for shop_key, exit_code in shop_exits.items():
            shop = cfg.shops.get(shop_key)
            if shop is None:
                summaries.append(
                    ShopFetchSummary(
                        shop_key=shop_key,
                        label=shop_label(shop_key),
                        exit_code=exit_code,
                        has_machine_data=False,
                        backend=None,
                        slot_count=0,
                        minrepo_latest=None,
                        minrepo_days=0,
                        list_latest=None,
                        list_machines=0,
                        detail_machines=0,
                        detail_pct=0,
                        minrepo_ok=False,
                        list_ok=False,
                        detail_ok=False,
                        status="ng",
                    )
                )
                continue
            summaries.append(
                summarize_shop(
                    conn,
                    shop,
                    exit_code=exit_code,
                    days=days,
                    as_of=as_of,
                )
            )
    return summaries


def shops_needing_retry(summaries: list[ShopFetchSummary]) -> list[str]:
    """取得不足で再実行すべき店キー（exit失敗・一覧/詳細不足）。"""
    out: list[str] = []
    for s in summaries:
        if s.exit_code != 0:
            out.append(s.shop_key)
            continue
        if not s.minrepo_ok:
            out.append(s.shop_key)
            continue
        if s.has_machine_data and (not s.list_ok or not s.detail_ok):
            out.append(s.shop_key)
            continue
        if s.residual_detail_gaps:
            out.append(s.shop_key)
    return out


def collect_unfixed_issues(summaries: list[ShopFetchSummary]) -> list[UnfixedIssue]:
    """自動再取得のあとも残った問題だけを列挙する。"""
    issues: list[UnfixedIssue] = []
    for s in summaries:
        if s.exit_code != 0:
            issues.append(
                UnfixedIssue(
                    shop_key=s.shop_key,
                    label=s.label,
                    kind="fetch_failed",
                    plain=f"{s.label}: 取得そのものが失敗(exit={s.exit_code})。再実行が必要",
                )
            )
            continue
        if not s.minrepo_ok:
            issues.append(
                UnfixedIssue(
                    shop_key=s.shop_key,
                    label=s.label,
                    kind="minrepo_gap",
                    plain=f"{s.label}: みんレポが足りない（自動では埋まらなかった）",
                )
            )
        if s.has_machine_data and not s.list_ok:
            issues.append(
                UnfixedIssue(
                    shop_key=s.shop_key,
                    label=s.label,
                    kind="list_gap",
                    plain=f"{s.label}: 台一覧が足りない（自動では埋まらなかった）",
                )
            )
        if s.has_machine_data and not s.detail_ok:
            issues.append(
                UnfixedIssue(
                    shop_key=s.shop_key,
                    label=s.label,
                    kind="detail_gap",
                    plain=(
                        f"{s.label}: 台詳細が薄い "
                        f"{s.detail_machines}/{s.list_machines}({s.detail_pct}%)。"
                        "バックフィル後も不足"
                    ),
                )
            )
        elif s.residual_detail_gaps:
            # 最新日はそこそこでも、直近に埋め残しがある
            parts = [
                f"{_short_date(d)} {m}/{n}台欠け"
                for d, m, n in s.residual_detail_gaps[:3]
            ]
            issues.append(
                UnfixedIssue(
                    shop_key=s.shop_key,
                    label=s.label,
                    kind="residual_day_gap",
                    plain=f"{s.label}: 直近の詳細埋め残し → " + " / ".join(parts),
                )
            )
    return issues


def format_shop_line(summary: ShopFetchSummary) -> str:
    if summary.exit_code != 0:
        return (
            f"{summary.label}: NG 取得失敗(exit={summary.exit_code}) "
            "台別データ: 取得できず"
        )

    parts: list[str] = []
    if summary.minrepo_latest:
        min_part = f"みん{_short_date(summary.minrepo_latest)}"
        min_part += "OK" if summary.minrepo_ok else "不足"
        parts.append(min_part)
    else:
        parts.append("みんなし")

    if summary.has_machine_data:
        backend = "PAPIMO" if summary.backend == "papimo" else "一覧"
        if summary.list_latest:
            list_part = f"{backend}{_short_date(summary.list_latest)} {summary.list_machines}台"
            if not summary.list_ok:
                list_part += "不足"
            parts.append(list_part)
            if summary.list_machines:
                result = "取得OK" if summary.detail_ok else "不足"
                detail_part = (
                    f"台別データ: {result} "
                    f"{summary.detail_machines}/{summary.list_machines}台"
                    f"({summary.detail_pct}%)"
                )
                parts.append(detail_part)
            else:
                parts.append("台別データ: 取得できず")
        else:
            parts.append(f"{backend}なし 台別データ: 取得できず")
    else:
        parts.append("台別データ: 対象外")

    return f"{summary.label}: " + " ".join(parts)


def format_morning_discord_message(
    summaries: list[ShopFetchSummary],
    *,
    elapsed_min: int,
    days: int = 3,
) -> str:
    unfixed = collect_unfixed_issues(summaries)
    any_ng = any(s.status == "ng" for s in summaries)
    any_warn = any(s.status == "warn" for s in summaries)
    if any_ng:
        headline = "【朝取得】失敗"
    elif unfixed:
        headline = "【朝取得】完了（自動で直せなかった点あり）"
    elif any_warn:
        headline = "【朝取得】完了（一部不足）"
    else:
        headline = "【朝取得】完了"

    lines = [
        headline,
        f"設定: 直近{days}日分・全{len(summaries)}店",
        *(format_shop_line(s) for s in summaries),
        f"所要: {elapsed_min}分",
    ]
    if unfixed:
        lines.append("")
        lines.append("自動で直せなかった点:")
        for issue in unfixed[:8]:
            lines.append(f"・{issue.plain}")
        lines.append("あなたの役: 気になる店だけ再取得を検討。問題なければ無視してよい")
    return "\n".join(lines)
