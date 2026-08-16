#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import pandas as pd

from slot_analyzer.config import load_config
from slot_analyzer.minrepo_match import rating_sort_key
from slot_analyzer.parsers.minrepo_parser import RATING_SYMBOLS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="設定スコアと要因（曜日・末尾・島・据置日）の相関を集計する")
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--output", help="Markdownレポート出力先（省略時は標準出力）")
    return parser


def _days_bin(value: float | int | None) -> str:
    if value is None or pd.isna(value):
        return "不明"
    value = int(value)
    if value <= 3:
        return "1-3日目"
    if value <= 7:
        return "4-7日目"
    return "8日目+"


def _to_table(frame: pd.DataFrame) -> str:
    try:
        return frame.to_markdown()
    except ImportError:
        return frame.to_string()


def summarize_factor(df: pd.DataFrame, factor: str) -> pd.DataFrame:
    grouped = (
        df.groupby(factor, dropna=False)
        .agg(
            件数=("setting_score", "count"),
            平均スコア=("setting_score", "mean"),
            中央スコア=("setting_score", "median"),
            平均差枚=("diff_coins", "mean"),
            高スコア率=("high_setting_score", "mean"),
            一致率=("score_diff_match", "mean"),
        )
        .sort_values("平均スコア", ascending=False)
    )
    grouped["高スコア率"] = (grouped["高スコア率"] * 100).round(1)
    grouped["一致率"] = (grouped["一致率"] * 100).round(1)
    return grouped.round(1)


def minrepo_rating_label(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "なし"
    text = str(value).strip()
    return text if text else "なし"


def order_rating_summary(summary: pd.DataFrame) -> pd.DataFrame:
    ordered_index = sorted(summary.index, key=lambda label: rating_sort_key(str(label)))
    return summary.loc[ordered_index]


def shop_mood_label(avg_diff: object) -> str:
    if avg_diff is None or (isinstance(avg_diff, float) and pd.isna(avg_diff)):
        return "不明"
    value = float(avg_diff)
    if value >= 300:
        return "強（平均+300以上）"
    if value <= 0:
        return "弱（平均0以下）"
    return "普通"


def append_shop_mood_sections(lines: list[str], scored: pd.DataFrame) -> None:
    if "shop_avg_diff" not in scored.columns:
        return

    scored["shop_mood_label"] = scored["shop_avg_diff"].map(shop_mood_label)
    lines.extend(
        [
            "## 店舗ムード別（みんレポ平均差枚）",
            "",
            summarize_factor(scored, "shop_mood_label").pipe(_to_table),
            "",
        ]
    )

    if "minrepo_rating_label" in scored.columns:
        rated = scored[scored["minrepo_rating_label"] != "なし"].copy()
        if not rated.empty:
            rated["shop_mood_rating_label"] = rated.apply(
                lambda row: f"{row['shop_mood_label']} / {row['minrepo_rating_label']}",
                axis=1,
            )
            lines.extend(
                [
                    "## 店舗ムード × みんレポ評価記号",
                    "",
                    summarize_factor(rated, "shop_mood_rating_label").pipe(_to_table),
                    "",
                ]
            )


def append_confidence_high_sections(lines: list[str], scored: pd.DataFrame) -> None:
    if "confidence" not in scored.columns:
        return

    high = scored[scored["confidence"] == "high"].copy()
    if high.empty:
        return

    lines.extend(
        [
            "## 信頼度 high のみ",
            "",
            f"- 対象: {len(high)} 件（全体 {len(scored)} 件中）",
            "",
            "### 曜日別",
            "",
            summarize_factor(high, "weekday").pipe(_to_table),
            "",
        ]
    )

    if "shop_is_event_day" in high.columns:
        high["event_day_label"] = high["shop_is_event_day"].map(
            lambda value: "イベント日" if value == 1 else "通常日"
        )
        lines.extend(
            [
                "### イベント日 vs 通常日",
                "",
                summarize_factor(high, "event_day_label").pipe(_to_table),
                "",
            ]
        )

    if "shop_avg_diff" in high.columns:
        high["shop_mood_label"] = high["shop_avg_diff"].map(shop_mood_label)
        lines.extend(
            [
                "### 店舗ムード別",
                "",
                summarize_factor(high, "shop_mood_label").pipe(_to_table),
                "",
            ]
        )

    if "minrepo_machine_rating" in high.columns:
        high["minrepo_rating_label"] = high["minrepo_machine_rating"].map(minrepo_rating_label)
        rated = high[high["minrepo_rating_label"] != "なし"]
        if not rated.empty:
            lines.extend(
                [
                    "### みんレポ評価記号別",
                    "",
                    order_rating_summary(
                        summarize_factor(rated, "minrepo_rating_label")
                    ).pipe(_to_table),
                    "",
                ]
            )

    if "is_minrepo_highlight" in high.columns:
        high["minrepo_label"] = high["is_minrepo_highlight"].map(
            lambda value: "みんレポ機種" if value == 1 else "その他"
        )
        lines.extend(
            [
                "### みんレポ機種ハイライト",
                "",
                summarize_factor(high, "minrepo_label").pipe(_to_table),
                "",
            ]
        )

    if "minrepo_tail_match" in high.columns:
        high["tail_label"] = high["minrepo_tail_match"].map(
            lambda value: "末尾一致" if value == 1 else "その他"
        )
        lines.extend(
            [
                "### みんレポ末尾一致",
                "",
                summarize_factor(high, "tail_label").pipe(_to_table),
                "",
            ]
        )


def append_minrepo_rating_sections(lines: list[str], scored: pd.DataFrame) -> None:
    if "minrepo_machine_rating" not in scored.columns:
        return

    scored["minrepo_rating_label"] = scored["minrepo_machine_rating"].map(minrepo_rating_label)
    lines.extend(
        [
            "## みんレポ評価記号別（全体）",
            "",
            order_rating_summary(summarize_factor(scored, "minrepo_rating_label")).pipe(_to_table),
            "",
        ]
    )

    rated = scored[scored["minrepo_rating_label"] != "なし"]
    if not rated.empty:
        lines.extend(
            [
                "## みんレポ評価記号別（ハイライト機種のみ）",
                "",
                order_rating_summary(summarize_factor(rated, "minrepo_rating_label")).pipe(_to_table),
                "",
            ]
        )

    if not rated.empty and "shop_is_event_day" in rated.columns:
        rated = rated.copy()
        rated["minrepo_rating_event_label"] = rated.apply(
            lambda row: (
                f"{row['minrepo_rating_label']} / "
                f"{'7のつく日' if row['shop_is_event_day'] == 1 else '通常日'}"
            ),
            axis=1,
        )
        lines.extend(
            [
                "## みんレポ評価記号 × 7のつく日",
                "",
                summarize_factor(rated, "minrepo_rating_event_label").pipe(_to_table),
                "",
            ]
        )

        event_rated = rated[rated["shop_is_event_day"] == 1]
        if not event_rated.empty:
            lines.extend(
                [
                    "## 7のつく日 × 評価記号（イベント日のみ）",
                    "",
                    order_rating_summary(
                        summarize_factor(event_rated, "minrepo_rating_label")
                    ).pipe(_to_table),
                    "",
                ]
            )


def build_report(df: pd.DataFrame, shop_name: str) -> str:
    scored = df[df["setting_score"].notna()].copy()
    lines = [
        f"# 要因検証レポート: {shop_name}",
        "",
        f"- 分析対象: {len(scored)} 件（スコアあり）",
        f"- 期間: {scored['date'].min()} 〜 {scored['date'].max()}",
        f"- 理論値モード: {(scored['setting_score_method'] == 'theory').sum()} 件",
        f"- 相対ランク: {(scored['setting_score_method'] == 'relative').sum()} 件",
        f"- スコア×差枚一致: {int(scored['score_diff_match'].fillna(0).sum())} 件",
        "",
        "## 曜日別",
        "",
        summarize_factor(scored, "weekday").pipe(_to_table),
        "",
        "## 末尾別",
        "",
        summarize_factor(scored, "dai_tail").pipe(_to_table),
        "",
        "## 島別（上位15）",
        "",
        summarize_factor(scored, "island_id")
        .head(15)
        .pipe(_to_table),
        "",
        "## 据置日別",
        "",
    ]
    scored["days_bin"] = scored["days_since_first"].map(_days_bin)
    lines.extend(
        [
            summarize_factor(scored, "days_bin").pipe(_to_table),
            "",
            "## イベント日 vs 通常日",
            "",
        ]
    )
    if "shop_is_event_day" in scored.columns:
        scored["event_day_label"] = scored["shop_is_event_day"].map(
            lambda value: "イベント日" if value == 1 else "通常日"
        )
        lines.extend(
            [
                summarize_factor(scored, "event_day_label").pipe(_to_table),
                "",
            ]
        )
    lines.extend(
        [
            "## みんレポ機種ハイライト",
            "",
        ]
    )
    if "is_minrepo_highlight" in scored.columns:
        scored["minrepo_label"] = scored["is_minrepo_highlight"].map(
            lambda value: "みんレポ機種" if value == 1 else "その他"
        )
        lines.extend(
            [
                summarize_factor(scored, "minrepo_label").pipe(_to_table),
                "",
            ]
        )
    append_minrepo_rating_sections(lines, scored)
    append_shop_mood_sections(lines, scored)
    lines.extend(
        [
            "## みんレポ末尾一致",
            "",
        ]
    )
    if "minrepo_tail_match" in scored.columns:
        scored["tail_label"] = scored["minrepo_tail_match"].map(
            lambda value: "末尾一致" if value == 1 else "その他"
        )
        lines.extend(
            [
                summarize_factor(scored, "tail_label").pipe(_to_table),
                "",
            ]
        )
    lines.extend(["## ぱちタウン来店日", ""])
    if "ptown_visit_day" in scored.columns:
        scored["ptown_visit_label"] = scored["ptown_visit_day"].map(
            lambda value: "来店イベント日" if value == 1 else "通常日"
        )
        lines.extend(
            [
                summarize_factor(scored, "ptown_visit_label").pipe(_to_table),
                "",
            ]
        )
    if "ptown_event_type" in scored.columns:
        scored["ptown_type_label"] = scored["ptown_event_type"].fillna("なし")
        lines.extend(
            [
                "## ぱちタウンイベント種別",
                "",
                summarize_factor(scored, "ptown_type_label").pipe(_to_table),
                "",
            ]
        )
    if "ptown_visitor" in scored.columns:
        visit_rows = scored[scored["ptown_visitor"].notna() & (scored["ptown_visitor"] != "")]
        if not visit_rows.empty:
            lines.extend(
                [
                    "## 来店者別（ぱちタウン）",
                    "",
                    summarize_factor(visit_rows, "ptown_visitor").pipe(_to_table),
                    "",
                ]
            )
    if "birthday_match" in scored.columns:
        scored["birthday_label_group"] = scored["birthday_label"].fillna("誕生日なし")
        birthday_rows = scored[scored["birthday_match"] == 1]
        if not birthday_rows.empty:
            lines.extend(
                [
                    "## キャラ誕生日（該当台のみ）",
                    "",
                    summarize_factor(birthday_rows, "birthday_label_group").pipe(_to_table),
                    "",
                ]
            )
    lines.extend(
        [
            "## 機種別（上位10）",
            "",
            summarize_factor(scored, "machine_name")
            .head(10)
            .pipe(_to_table),
            "",
        ]
    )
    append_confidence_high_sections(lines, scored)
    lines.extend(
        [
            "## 解釈の目安",
            "",
            "- 平均スコアが全体平均より **+5pt以上** 高い要因は「寄与あり」の候補",
            "- 件数が少ない行（10件未満）は偶然の可能性が高い",
            "- 相対ランク中心のため、機種内台数が少ない日はノイズに注意",
            f"- みんレポ評価記号の順序: {' > '.join(RATING_SYMBOLS)} > なし",
            "- 店舗ムード: みんレポの1台あたり平均差枚（強 +300以上 / 弱 0以下）",
            "- 信頼度 high: G数2000以上かつ回数ゲート通過の台のみの再集計",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop key: {args.shop}", file=sys.stderr)
        return 1

    csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
    if not csv_path.exists():
        csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
    if not csv_path.exists():
        print(f"CSV not found: {csv_path}", file=sys.stderr)
        return 1

    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    report = build_report(df, shop.name)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(report, encoding="utf-8")
        print(f"Report saved to {output_path}", flush=True)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
