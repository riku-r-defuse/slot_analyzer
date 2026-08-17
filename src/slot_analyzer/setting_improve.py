"""設置狙いの改善ループ: 朝本命の当たり外れ → なぜ → 次の座り.

朝出した本命が翌日当たったかを店ごとに見て、当たった理由・外れた理由を残す。
それを繰り返して設定の高い台に座れるようにする。
研究のやり直し精度は補助。採用は backtest の precision / lift（自己申告では採用しない）。
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.config import PROJECT_ROOT, load_config
from slot_analyzer.setting_dai_pred import (
    PRED_DIR as DAI_PRED_DIR,
    apply_machine_is_high,
    load_enriched,
    machine_high_label_config,
    published_spec,
)
from slot_analyzer.setting_pred import (
    format_summary,
    iter_day_files,
    summarize,
)

REPORT_DIR = PROJECT_ROOT / "data" / "reports"
WEEKDAY_JP = ("月", "火", "水", "木", "金", "土", "日")

# 座る店の既定（朝一Discordなど）。研究の合否とは独立。
PRIMARY_SETTING_SHOP = "super_dome_shinhorikawa"
# 改善ループの既定対象（主店 + 反証用のオメガ）
DEFAULT_IMPROVE_SHOPS: tuple[str, ...] = (
    PRIMARY_SETTING_SHOP,
    "entertainment_omega_teramachi",
)

_REASON_KEYS = (
    "島厚",
    "機種厚",
    "台歴厚",
    "末尾",
    "前日補助",
    "前日大勝減点",
    "イベント",
    "来店",
    "取材",
    "総合点",
)


@dataclass
class ReasonStat:
    tag: str
    hits: int = 0
    misses: int = 0

    @property
    def n(self) -> int:
        return self.hits + self.misses

    @property
    def precision(self) -> float | None:
        if self.n <= 0:
            return None
        return self.hits / self.n


@dataclass
class ImproveReport:
    start: date
    end: date
    shop_key: str
    top_n: int
    days_judged: int = 0
    pick_hits: int = 0
    pick_judged: int = 0
    reason_stats: dict[str, ReasonStat] = field(default_factory=dict)
    miss_examples: list[dict[str, Any]] = field(default_factory=list)
    false_negatives: list[dict[str, Any]] = field(default_factory=list)
    feature_buckets: dict[str, ReasonStat] = field(default_factory=dict)
    shop_grades: Counter = field(default_factory=Counter)
    hypotheses: list[str] = field(default_factory=list)
    next_commands: list[str] = field(default_factory=list)

    @property
    def precision(self) -> float | None:
        if self.pick_judged <= 0:
            return None
        return self.pick_hits / self.pick_judged


def _reason_tags(reasons: list[str] | tuple[str, ...]) -> list[str]:
    tags: list[str] = []
    for reason in reasons:
        for key in _REASON_KEYS:
            if key in reason:
                tags.append(key)
                break
        else:
            tags.append("その他")
    return tags


def _bump(bucket: dict[str, ReasonStat], key: str, hit: bool) -> None:
    st = bucket.setdefault(key, ReasonStat(tag=key))
    if hit:
        st.hits += 1
    else:
        st.misses += 1


def _iter_dai_pred_files(start: date, end: date) -> list[Path]:
    if not DAI_PRED_DIR.exists():
        return []
    out: list[Path] = []
    for path in sorted(DAI_PRED_DIR.glob("*.yaml")):
        try:
            d = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if start <= d <= end:
            out.append(path)
    return out


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _history_before(df, business_date: date):
    return df[df["date"] < business_date].copy()


def _actual_highs(
    shop_key: str,
    business_date: date,
    *,
    limit: int = 15,
) -> list[dict[str, Any]]:
    """当日の高設定寄り台（リークなし閾値）。取りこぼし分析用。"""
    df = load_enriched(shop_key)
    if df.empty:
        return []
    hist = _history_before(df, business_date)
    if hist.empty:
        return []
    cfg = machine_high_label_config(hist)
    day = apply_machine_is_high(df[df["date"] == business_date].copy(), cfg)
    if day.empty or "is_high" not in day.columns:
        return []
    highs = day[day["is_high"]].copy()
    if highs.empty:
        return []
    if "setting_score" in highs.columns:
        highs = highs.sort_values("setting_score", ascending=False)
    rows: list[dict[str, Any]] = []
    for _, r in highs.head(limit).iterrows():
        rows.append(
            {
                "dai": str(r.get("cd_dai") or "").zfill(4),
                "machine": str(r.get("machine_name") or "")[:28],
                "setting_score": None
                if r.get("setting_score") != r.get("setting_score")
                else round(float(r["setting_score"]), 1),
                "diff_coins": None
                if r.get("diff_coins") != r.get("diff_coins")
                else int(r["diff_coins"]),
                "dai_tail": str(r.get("dai_tail") or ""),
                "island_id": str(r.get("island_id") or ""),
            }
        )
    return rows


def analyze_dai_range(
    *,
    start: date,
    end: date,
    shop_key: str = "super_dome_shinhorikawa",
    top_n: int = 5,
    max_miss_examples: int = 40,
    max_fn_examples: int = 30,
) -> ImproveReport:
    """台別予測の外れを集計し、改善仮説を付ける。"""
    report = ImproveReport(start=start, end=end, shop_key=shop_key, top_n=top_n)

    for path in _iter_dai_pred_files(start, end):
        payload = _load_yaml(path)
        shop = (payload.get("shops") or {}).get(shop_key) or {}
        spec = published_spec(shop)
        if spec["kind"] == "skipped":
            continue
        ver = shop.get("published_verification") or shop.get("verification") or {}
        if not ver or (ver.get("judged") is None and not ver.get("results")):
            continue
        business_date = date.fromisoformat(path.stem)
        pick_by = {
            str(p.get("dai") or "").zfill(4): p for p in (shop.get("picks") or [])
        }
        pub = shop.get("published") if isinstance(shop.get("published"), dict) else {}
        for p in pub.get("picks") or []:
            dai = str(p.get("dai") or "").zfill(4)
            if dai:
                pick_by[dai] = p
        if spec["dais"]:
            picks = [pick_by[d] for d in spec["dais"] if d in pick_by]
        else:
            picks = (shop.get("picks") or [])[:top_n]
        results = {str(r.get("dai")).zfill(4): r for r in (ver.get("results") or [])}
        report.days_judged += 1

        hit_dais: set[str] = set()
        for pick in picks:
            dai = str(pick.get("dai") or "").zfill(4)
            res = results.get(dai) or {}
            hit = res.get("hit")
            if hit is None:
                continue
            report.pick_judged += 1
            if hit:
                report.pick_hits += 1
                hit_dais.add(dai)
            reasons = pick.get("reasons") or []
            for tag in _reason_tags(reasons):
                _bump(report.reason_stats, tag, bool(hit))

            feats = pick.get("features") or {}
            conf = str(feats.get("confidence") or "unknown")
            _bump(report.feature_buckets, f"conf:{conf}", bool(hit))
            if feats.get("prev_high") == 1:
                _bump(report.feature_buckets, "前日高設定寄り", bool(hit))
            prev_diff = feats.get("prev_diff")
            if isinstance(prev_diff, (int, float)) and prev_diff >= 2000:
                _bump(report.feature_buckets, "前日差枚+2000", bool(hit))
            if any("前日補助" in r for r in reasons):
                _bump(report.feature_buckets, "理由に前日補助", bool(hit))
            if any("島厚" in r for r in reasons) and any("台歴厚" in r for r in reasons):
                _bump(report.feature_buckets, "島厚+台歴厚", bool(hit))

            if not hit and len(report.miss_examples) < max_miss_examples:
                report.miss_examples.append(
                    {
                        "date": business_date.isoformat(),
                        "weekday": WEEKDAY_JP[business_date.weekday()],
                        "rank": pick.get("rank"),
                        "dai": dai,
                        "machine": pick.get("machine"),
                        "pred_score": pick.get("pred_score"),
                        "setting_score": res.get("setting_score"),
                        "diff_coins": res.get("diff_coins"),
                        "reasons": list(reasons),
                        "why": _why_missed(pick, res),
                    }
                )

        # 取りこぼし: 当日高設定寄りだが top_n に入っていない
        picked = {str(p.get("dai") or "").zfill(4) for p in picks}
        for high in _actual_highs(shop_key, business_date, limit=20):
            if high["dai"] in picked:
                continue
            if len(report.false_negatives) >= max_fn_examples:
                break
            report.false_negatives.append(
                {
                    "date": business_date.isoformat(),
                    "weekday": WEEKDAY_JP[business_date.weekday()],
                    **high,
                    "why": "当日高設定寄りだったが朝本命に入らず",
                }
            )

    _fill_shop_grades(report)
    report.hypotheses = _build_hypotheses(report)
    report.next_commands = _build_next_commands(report)
    return report


def _why_hit(pick: dict[str, Any], res: dict[str, Any]) -> str:
    reasons = pick.get("reasons") or []
    tags = _reason_tags(reasons)
    score = res.get("setting_score")
    bits: list[str] = []
    if isinstance(score, (int, float)):
        bits.append(f"当日点{score}")
    if "島厚" in tags and "台歴厚" in tags:
        bits.append("島と台歴が両方厚い")
    elif "島厚" in tags:
        bits.append("島の厚さが当たった")
    if "機種厚" in tags:
        bits.append("機種の厚さが当たった")
    if any("来店" in str(r) or "イベント" in str(r) or "取材" in str(r) for r in reasons):
        bits.append("告知日に乗れた")
    if not bits:
        bits.append("本命の読みが通った")
    return " / ".join(bits[:3])


def pick_outcome_why(pick: dict[str, Any], res: dict[str, Any]) -> str:
    """朝本命1台の当たり/外れ/未判定の理由。"""
    hit = res.get("hit")
    if hit is True:
        return _why_hit(pick, res)
    if hit is False:
        return _why_missed(pick, res)
    note = str(res.get("note") or "").strip()
    if note:
        return note
    return "当日データ不足で未判定"


def _why_missed(pick: dict[str, Any], res: dict[str, Any]) -> str:
    reasons = pick.get("reasons") or []
    feats = pick.get("features") or {}
    score = res.get("setting_score")
    bits: list[str] = []
    if score is None:
        bits.append("当日スコアなし（低回転なら無視）")
    elif isinstance(score, (int, float)) and score == 0:
        bits.append("当日スコア0（低設定寄り確定に近い）")
    else:
        bits.append(f"当日スコア{score}で閾値未達")

    if any("前日補助" in r for r in reasons) and feats.get("prev_high") == 1:
        bits.append("据え置き期待が外れた可能性")
    if any("島厚" in r for r in reasons) and not any("台歴厚" in r for r in reasons):
        bits.append("島の厚さだけで拾いすぎた可能性")
    if any("機種厚" in r for r in reasons) and len(reasons) <= 2:
        bits.append("機種バイアス単体が弱かった可能性")
    prev_diff = feats.get("prev_diff")
    if isinstance(prev_diff, (int, float)) and prev_diff >= 2000:
        bits.append("前日大勝台の連日期待が外れた")
    return " / ".join(bits)


def _fill_shop_grades(report: ImproveReport) -> None:
    paths = [
        p
        for p in iter_day_files()
        if report.start.isoformat() <= p.stem <= report.end.isoformat()
    ]
    for path in paths:
        payload = _load_yaml(path)
        shop = (payload.get("shops") or {}).get(report.shop_key) or {}
        grade = ((shop.get("verification") or {}).get("grade") or "pending").lower()
        report.shop_grades[grade] += 1


def _build_hypotheses(report: ImproveReport) -> list[str]:
    hyps: list[str] = []
    if report.pick_judged <= 0:
        hyps.append("採点済みの台別予測が足りない。先に verify / backtest で採点する。")
        return hyps

    # 理由タグの弱いものを仮説化
    weak = sorted(
        (s for s in report.reason_stats.values() if s.n >= 5),
        key=lambda s: (s.precision if s.precision is not None else 1.0, -s.n),
    )
    for st in weak[:3]:
        if st.precision is not None and st.precision < (report.precision or 0.5):
            hyps.append(
                f"「{st.tag}」付き候補の精度が低い（{st.hits}/{st.n}={st.precision:.0%}）。"
                f" 重み下げ or 単独ではtopに出さない。"
            )

    bucket_weak = sorted(
        (s for s in report.feature_buckets.values() if s.n >= 5),
        key=lambda s: (s.precision if s.precision is not None else 1.0, -s.n),
    )
    for st in bucket_weak[:2]:
        if st.precision is not None and report.precision is not None:
            if st.precision + 0.05 < report.precision:
                hyps.append(
                    f"特徴「{st.tag}」は全体より弱い（{st.precision:.0%} vs 全体{report.precision:.0%}）。"
                    " 減点 or フィルタを試す。"
                )

    # 取りこぼしパターン
    fn_tails = Counter(x.get("dai_tail") for x in report.false_negatives if x.get("dai_tail"))
    if fn_tails:
        top_tail, n = fn_tails.most_common(1)[0]
        if n >= 3:
            hyps.append(
                f"取りこぼしに末尾{top_tail}が多い（{n}件）。"
                " 曜日×末尾ブーストの見直し候補。"
            )

    skip_fail = report.shop_grades.get("x", 0)
    skip_ok = report.shop_grades.get("skip_correct", 0)
    if skip_fail >= 3 and skip_fail >= skip_ok:
        hyps.append(
            "店見送り（skip）の失敗が多い。薄い日判定の閾値を上げ、"
            "play_day を出しやすくする仮説を試す。"
        )

    if not hyps:
        hyps.append(
            "明確な弱点タグなし。top_n を絞る / high信頼のみ朝通知、の運用改善を先に。"
        )
    return hyps[:5]


def _build_next_commands(report: ImproveReport) -> list[str]:
    start = report.start.isoformat()
    end = report.end.isoformat()
    shop = report.shop_key
    return [
        (
            "python scripts/run_setting_dai_pred.py backtest "
            f"--start {start} --end {end} --shop {shop} --top {report.top_n} --no-notify"
        ),
        (
            "python scripts/run_setting_improve.py analyze "
            f"--start {start} --end {end} --shop {shop} --top {report.top_n}"
        ),
        (
            "変更後の再検証: 同じ backtest を再実行し、まとめの平均精度とリフトを比較。"
            "悪化したら戻す。店別に見る。"
        ),
    ]


def resolve_improve_shops(raw: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """CLI用。空なら rollout + 自動昇格後の対象店。別名は setting_pred のエイリアスに合わせる。"""
    from slot_analyzer.setting_pred import resolve_shop_key

    if not raw:
        from slot_analyzer.setting_improve_shops import resolve_setting_improve_shops

        resolved = resolve_setting_improve_shops(persist=True, notify=True)
        return tuple(resolved.get("shops") or DEFAULT_IMPROVE_SHOPS)
    out: list[str] = []
    for item in raw:
        for part in str(item).split(","):
            part = part.strip()
            if not part:
                continue
            key = resolve_shop_key(part)
            if key not in out:
                out.append(key)
    return tuple(out) if out else DEFAULT_IMPROVE_SHOPS


def analyze_shops(
    *,
    start: date,
    end: date,
    shops: tuple[str, ...] | None = None,
    top_n: int = 5,
) -> list[ImproveReport]:
    shop_keys = shops or DEFAULT_IMPROVE_SHOPS
    return [
        analyze_dai_range(start=start, end=end, shop_key=shop, top_n=top_n)
        for shop in shop_keys
    ]


def format_multi_report(reports: list[ImproveReport]) -> str:
    if not reports:
        return "レポートなし\n"
    lines = [
        f"# 設置狙い 外れ分析（複数店） {reports[0].start}〜{reports[0].end}",
        f"top{reports[0].top_n}",
        "",
        "## 店別サマリ",
    ]
    names = {k: s.name for k, s in load_config().shops.items()}
    for report in reports:
        name = names.get(report.shop_key, report.shop_key)
        if report.precision is None:
            lines.append(f"- {name}: 採点なし")
        else:
            lines.append(
                f"- {name}: {report.pick_hits}/{report.pick_judged}"
                f" ({report.precision:.0%}) / 採点日{report.days_judged}"
            )
    lines.append("")
    chunks = ["\n".join(lines)]
    for report in reports:
        name = names.get(report.shop_key, report.shop_key)
        body = format_report(report, shop_summary=(report is reports[-1]))
        # 先頭の共通タイトルを店見出しに差し替え
        body_lines = body.splitlines()
        if body_lines and body_lines[0].startswith("# "):
            body_lines[0] = f"# {name}"
        chunks.append("\n".join(body_lines))
    return "\n\n".join(chunks) + "\n"


def write_multi_report(
    reports: list[ImproveReport],
    text: str | None = None,
) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    if not reports:
        path = REPORT_DIR / "setting_improve_empty.md"
        path.write_text("empty\n", encoding="utf-8")
        return path
    start = reports[0].start
    end = reports[0].end
    top_n = reports[0].top_n
    if len(reports) == 1:
        return write_report(reports[0], text)
    path = REPORT_DIR / f"setting_improve_{start}_{end}_multi_top{top_n}.md"
    body = text if text is not None else format_multi_report(reports)
    path.write_text(body, encoding="utf-8")
    return path


def format_report(report: ImproveReport, *, shop_summary: bool = True) -> str:
    names = {k: s.name for k, s in load_config().shops.items()}
    name = names.get(report.shop_key, report.shop_key)
    lines: list[str] = [
        f"# 設置狙い 外れ分析 {report.start}〜{report.end}",
        f"店: {name} / 予測top{report.top_n} / 採点日数 {report.days_judged}",
        "",
    ]
    if report.precision is None:
        lines.append("採点済みピックなし。先に verify または backtest を実行。")
        return "\n".join(lines) + "\n"

    lines.append("## 精度サマリ")
    lines.append(
        f"- top{report.top_n} 命中 {report.pick_hits}/{report.pick_judged}"
        f" ({report.precision:.0%})"
    )
    lines.append(f"- 外れ例 {len(report.miss_examples)} / 取りこぼし例 {len(report.false_negatives)}")
    lines.append("")

    lines.append("## 理由タグ別の当たりやすさ（予測に付いた理由）")
    for st in sorted(
        report.reason_stats.values(),
        key=lambda s: (-(s.n), s.precision if s.precision is not None else 0),
    ):
        if st.n < 3:
            continue
        lines.append(f"- {st.tag}: {st.hits}/{st.n} ({st.precision:.0%})")
    lines.append("")

    lines.append("## 特徴バケット")
    for st in sorted(
        report.feature_buckets.values(),
        key=lambda s: (-(s.n), s.precision if s.precision is not None else 0),
    ):
        if st.n < 3:
            continue
        lines.append(f"- {st.tag}: {st.hits}/{st.n} ({st.precision:.0%})")
    lines.append("")

    lines.append("## なぜ外れたか（外れピック）")
    if not report.miss_examples:
        lines.append("- （なし）")
    for ex in report.miss_examples[:15]:
        lines.append(
            f"- {ex['date']}({ex['weekday']}) #{ex['rank']} "
            f"{ex['machine']} #{ex['dai']} 予測{ex['pred_score']} "
            f"→ スコア{ex['setting_score']}"
        )
        lines.append(f"  理由: {', '.join(ex['reasons'])}")
        lines.append(f"  なぜ: {ex['why']}")
    lines.append("")

    lines.append("## 取りこぼし（当たっていたのにtop外）")
    if not report.false_negatives:
        lines.append("- （なし）")
    for ex in report.false_negatives[:12]:
        lines.append(
            f"- {ex['date']}({ex['weekday']}) {ex['machine']} #{ex['dai']} "
            f"スコア{ex['setting_score']} 末尾{ex.get('dai_tail') or '-'}"
        )
        lines.append(f"  なぜ: {ex['why']}")
    lines.append("")

    if shop_summary and report.shop_grades:
        lines.append("## 店レベル採点（setting_preds）")
        for grade, n in report.shop_grades.most_common():
            lines.append(f"- {grade}: {n}")
        paths = [
            p
            for p in iter_day_files()
            if report.start.isoformat() <= p.stem <= report.end.isoformat()
        ]
        if paths:
            lines.append("")
            lines.append(format_summary(summarize(paths), shop_names=names).rstrip())
        lines.append("")

    lines.append("## 改善仮説（次に1つだけ試す）")
    for i, hyp in enumerate(report.hypotheses, start=1):
        lines.append(f"{i}. {hyp}")
    lines.append("")

    lines.append("## 次のコマンド（定型）")
    for cmd in report.next_commands:
        lines.append(f"- `{cmd}`")
    lines.append("")
    lines.append("## ループの止め方")
    lines.append("- 仮説は1回の変更につき1つ")
    lines.append("- backtest の平均精度かリフトが悪化したら即戻す")
    lines.append("- 同じ仮説の再試行は禁止（ログに残す）")
    lines.append("")
    return "\n".join(lines)


def write_report(report: ImproveReport, text: str | None = None) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = (
        REPORT_DIR
        / f"setting_improve_{report.start}_{report.end}_{report.shop_key}_top{report.top_n}.md"
    )
    body = text if text is not None else format_report(report)
    path.write_text(body, encoding="utf-8")
    return path


def prepare_loop(
    *,
    start: date | None = None,
    end: date | None = None,
    shop_key: str | None = None,
    shops: tuple[str, ...] | None = None,
    top_n: int = 5,
    days: int = 14,
    force_verify: bool = True,
    regenerate_preds: bool = True,
) -> tuple[list[ImproveReport], Path, str]:
    """予測を揃え・採点し、外れ分析まで一通り回す。"""
    from slot_analyzer.setting_dai_pred import save_day_prediction, verify_day
    from slot_analyzer.setting_pred_auto import apply_auto_verify

    end = end or (date.today() - timedelta(days=1))
    start = start or (end - timedelta(days=max(0, days - 1)))
    if shops is None:
        shops = (shop_key,) if shop_key else DEFAULT_IMPROVE_SHOPS
    else:
        shops = resolve_improve_shops(list(shops))

    d = start
    while d <= end:
        if regenerate_preds:
            save_day_prediction(d, shops=shops, top_n=max(top_n, 10), merge=True)
        if force_verify:
            apply_auto_verify(d, force=False)
            verify_day(d, force=True)
        d += timedelta(days=1)

    reports = analyze_shops(start=start, end=end, shops=shops, top_n=top_n)
    text = format_multi_report(reports)
    path = write_multi_report(reports, text)
    stamp = datetime.now().replace(microsecond=0).isoformat(timespec="seconds")
    header = f"（生成: {stamp} / prepare_loop）\n\n"
    full = header + text
    path.write_text(full, encoding="utf-8")
    return reports, path, full


def cursor_prompt_template(
    *,
    start: date,
    end: date,
    shops: tuple[str, ...] | None = None,
    top_n: int = 5,
) -> str:
    """Cursorに貼る改善ループ依頼文。"""
    shop_keys = shops or DEFAULT_IMPROVE_SHOPS
    shop_s = ", ".join(shop_keys)
    shop_flags = " ".join(f"--shop {s}" for s in shop_keys)
    return f"""目標: 設置狙い（台別）の精度を落とさず上げる
店: {shop_s}
期間: {start}〜{end}
top: {top_n}

手順:
1. `python scripts/run_setting_improve.py rca --start {start} --end {end} {shop_flags} --top {top_n}`
   → 寄与分解・当たり台差分・ラベル健全性・店日難易度まで読む
2. `python scripts/run_setting_improve.py causal --start {start} --end {end} {shop_flags} --top {top_n}`
   → 店ごとに仮説1つ→その店のmetricsで合否。改善ならその店の重みだけ更新
3. status=blocked（ラベル問題）ならその店の重み実験せず、欠損/相対スコア定義を先に直す
4. status=reject ならその店だけ別仮説を1つ（同じ店の同じ仮説の再試行禁止）

成功条件: 店ごとに精度・リフトが現状以上なら、その店だけ adopt。他店と混ぜない
停止: 仮説2つまで。ダメなら報告
報告: 主因 / 仮説 / 店ごとの前後精度・リフト / adopt|reject|blocked
"""
