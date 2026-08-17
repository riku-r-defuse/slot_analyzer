#!/usr/bin/env python3
"""設置狙い 改善・自律研究 CLI.

Examples:
  python scripts/run_setting_improve.py research --days 14
  python scripts/run_setting_improve.py research --days 14 --max-hypotheses 2
  python scripts/run_setting_improve.py promote --hypothesis metric_use_identifiability
  python scripts/run_setting_improve.py critique
  python scripts/run_setting_improve.py rca --days 14
  python scripts/run_setting_improve.py causal --days 14 --no-adopt
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.setting_improve import (
    analyze_shops,
    cursor_prompt_template,
    format_multi_report,
    prepare_loop,
    resolve_improve_shops,
    write_multi_report,
)
from slot_analyzer.setting_rca import (
    HYPOTHESIS_BANK,
    format_causal_result,
    format_rca_report,
    root_cause_range,
    run_causal_experiment,
    write_rca_report,
)
from slot_analyzer.setting_research import (
    assert_label_health,
    format_research_report,
    run_research_loop,
    verify_hypothesis,
    write_research_report,
)
from slot_analyzer.setting_metric_hypotheses import METRIC_HYPOTHESIS_BANK
from slot_analyzer.setting_premises import assert_premises
from slot_analyzer.setting_critique import (
    format_critique_report,
    run_critique_after_research,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="設置狙い 外れ分析・原因追求・自律研究")
    p.add_argument(
        "mode",
        choices=[
            "analyze",
            "prepare",
            "prompt",
            "rca",
            "causal",
            "research",
            "critique",
            "promote",
        ],
    )
    p.add_argument("--start", default=None)
    p.add_argument("--end", default=None)
    p.add_argument("--days", type=int, default=14, help="end省略時に使う日数")
    p.add_argument(
        "--shop",
        action="append",
        default=None,
        help="店キーまたは別名（複数可）。省略時は新堀川+オメガ",
    )
    p.add_argument("--top", type=int, default=5)
    p.add_argument(
        "--no-verify",
        action="store_true",
        help="prepare で未採点の自動verifyをスキップ",
    )
    p.add_argument(
        "--no-regen",
        action="store_true",
        help="prepare で台別予測の再生成をスキップ",
    )
    p.add_argument(
        "--hypothesis",
        default=None,
        help="causal 用仮説ID（省略時はRCAから自動選択）",
    )
    p.add_argument(
        "--no-adopt",
        action="store_true",
        help="改善しても重みファイルを更新しない（研究の既定は安全側）",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="同じ仮説・期間の再試行を許可（causal）",
    )
    p.add_argument(
        "--max-hypotheses",
        type=int,
        default=0,
        help="research で回す仮説の最大数（0=policy既定=4）",
    )
    p.add_argument(
        "--skip-label-gate",
        action="store_true",
        help="ラベル健全ゲートをスキップして研究を強行（非推奨）",
    )
    p.add_argument(
        "--notify",
        action="store_true",
        help="研究メモ（平易日本語）を Discord setting に送る",
    )
    p.add_argument(
        "--no-notify",
        action="store_true",
        help="Discord通知しない",
    )
    return p


def _range(args: argparse.Namespace) -> tuple[date, date]:
    end = date.fromisoformat(args.end) if args.end else (date.today() - timedelta(days=1))
    start = (
        date.fromisoformat(args.start)
        if args.start
        else (end - timedelta(days=max(0, args.days - 1)))
    )
    return start, end


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    start, end = _range(args)
    shops = resolve_improve_shops(args.shop)

    if args.mode == "prompt":
        print(
            cursor_prompt_template(
                start=start,
                end=end,
                shops=shops,
                top_n=args.top,
            )
        )
        return 0

    if args.mode == "prepare":
        reports, path, text = prepare_loop(
            start=start,
            end=end,
            shops=shops,
            top_n=args.top,
            force_verify=not args.no_verify,
            regenerate_preds=not args.no_regen,
        )
        print(path)
        print(text)
        return 0 if any(r.pick_judged for r in reports) else 1

    if args.mode == "analyze":
        reports = analyze_shops(
            start=start,
            end=end,
            shops=shops,
            top_n=args.top,
        )
        text = format_multi_report(reports)
        path = write_multi_report(reports, text)
        print(path)
        print(text)
        return 0 if any(r.pick_judged for r in reports) else 1

    if args.mode == "rca":
        paths: list[Path] = []
        chunks: list[str] = []
        for shop in shops:
            rca = root_cause_range(
                start=start,
                end=end,
                shop_key=shop,
                top_n=args.top,
            )
            text = format_rca_report(rca)
            path = write_rca_report(rca, text)
            paths.append(path)
            chunks.append(text)
        print("\n".join(str(p) for p in paths))
        print("\n".join(chunks))
        return 0

    if args.mode == "research":
        payload = run_research_loop(
            start=start,
            end=end,
            shops=shops,
            top_n=args.top,
            max_hypotheses=args.max_hypotheses,
            adopt=False,  # 研究モードは重みを自動採用しない
            skip_label_gate=args.skip_label_gate,
        )
        # 明示: research は --adopt 相当を別フラグにしたいが、安全のため常に非採用。
        # 採用したいときは causal --hypothesis を使う。
        text = format_research_report(payload)
        do_notify = bool(args.notify) and not bool(args.no_notify)
        critique = run_critique_after_research(
            payload,
            research_text=text,
            as_of=end,
            notify=do_notify,
        )
        text = text + "\n" + format_critique_report(critique)
        path = write_research_report(payload, text)
        plain = critique.get("discord_plain") or ""
        print(path)
        print(text)
        if plain:
            print("--- discord ---")
            print(plain)
        print(critique.get("report_paths", {}).get("critique", ""))
        return 0

    if args.mode == "promote":
        if not args.hypothesis:
            parser.error("promote には --hypothesis が必要です")
        hid = str(args.hypothesis)
        if spec is None:
            parser.error("promote は登録済みの重み/指標仮説のみ対応します")
        from slot_analyzer.setting_blind_audit import promote_allowed_by_dual_audit
        from slot_analyzer.setting_research import load_research_policy
        import yaml

        dual_pol = (load_research_policy().get("dual_audit") or {})
        if bool(dual_pol.get("require_for_promote", True)):
            ok, reason = promote_allowed_by_dual_audit(hid)
            if not ok:
                print(
                    yaml.safe_dump(
                        {
                            "decision": "blocked",
                            "id": hid,
                            "reason": reason,
                            "hint": "research で二重監査が一致した昇格候補だけ promote できる",
                        },
                        allow_unicode=True,
                        sort_keys=False,
                    )
                )
                return 2
        is_metric = hid in METRIC_HYPOTHESIS_BANK
        target_shops = shops if not is_metric else (shops[0],)
        results: list[dict] = []
        for shop in target_shops:
            label_gate = assert_label_health(shops=(shop,), as_of=end)
            premises_gate = assert_premises(shops=(shop,))
            hypothesis = {
                "id": hid,
                "title": spec.get("title") or hid,
                "kind": spec.get("kind") or (
                    "metric" if is_metric else "weight"
                ),
                "source": "explicit_promotion",
                "depends_premises": list(spec.get("depends_premises") or []),
                "label_status": label_gate.get("status"),
                "premises_status": premises_gate.get("status"),
                "premises_gate": premises_gate,
            }
            results.append(
                verify_hypothesis(
                    hypothesis=hypothesis,
                    start=start,
                    end=end,
                    shops=(shop,),
                    top_n=args.top,
                    adopt=True,
                )
            )
        print(yaml.safe_dump(results if len(results) > 1 else results[0], allow_unicode=True, sort_keys=False))
        return 0 if any(r.get("decision") == "adopt" for r in results) else 1

    if args.mode == "critique":
        # 最新 research レポートがあればそれに対する批判だけ再生成
        latest = Path(PROJECT_ROOT) / "data" / "reports" / "setting_research_latest.md"
        research_text = latest.read_text(encoding="utf-8") if latest.exists() else ""
        # payload 最小: ログ末尾から再構成できない場合はテキストゲートだけ
        from slot_analyzer.setting_research import assert_label_health

        gate = assert_label_health(shops=shops, as_of=end)
        payload = {
            "phase": "critique_only",
            "label_gate": gate,
            "results": [],
            "next_actions": [],
        }
        # ログがあれば直近結果を載せる
        log_path = Path(PROJECT_ROOT) / "data" / "reports" / "setting_research_log.yaml"
        if log_path.exists():
            import yaml

            log = yaml.safe_load(log_path.read_text(encoding="utf-8")) or []
            if isinstance(log, list):
                payload["results"] = log[-6:]
        do_notify = bool(args.notify) and not bool(args.no_notify)
        critique = run_critique_after_research(
            payload,
            research_text=research_text,
            as_of=end,
            notify=do_notify,
        )
        text = format_critique_report(critique)
        plain = critique.get("discord_plain") or ""
        print(critique.get("report_paths", {}).get("critique", ""))
        print(text)
        if plain:
            print("--- discord ---")
            print(plain)
        return 0

    # causal: RCA自動選択 → backtest比較 → 採用/却下
    result = run_causal_experiment(
        start=start,
        end=end,
        shops=shops,
        top_n=args.top,
        hypothesis_id=args.hypothesis,
        adopt=not args.no_adopt,
        force=args.force,
    )
    primary = shops[0]
    rca = root_cause_range(
        start=start, end=end, shop_key=primary, top_n=args.top
    )
    rca_path = write_rca_report(rca)
    text = format_causal_result(result) + f"\nRCA: {rca_path}\n"
    out = Path(rca_path).parent / f"setting_causal_{start}_{end}.md"
    out.write_text(text, encoding="utf-8")
    print(out)
    print(text)
    return 0 if result.get("status") in {"adopt", "reject", "hold", "blocked", "skipped", "multi"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
