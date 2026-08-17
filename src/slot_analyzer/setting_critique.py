"""設置狙いパイプラインの批判役（検証AIとは別役割）。

毎日のバッチでトークンなしに回す。役割は:
- 精度数字を信じすぎない
- 採用を禁ずる条件を明示する
- 週次の別AIレビュー用プロンプトを生成する（貼るだけ）
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from slot_analyzer.setting_improve import REPORT_DIR

CRITIQUE_LATEST = REPORT_DIR / "setting_critique_latest.md"
CRITIQUE_LLM_PROMPT = REPORT_DIR / "setting_critique_llm_prompt.md"
AUTO_ACTION_QUEUE = REPORT_DIR / "setting_auto_actions.yaml"
RESEARCH_LOG = REPORT_DIR / "setting_research_log.yaml"
DISCORD_PLAIN_LATEST = REPORT_DIR / "setting_research_discord.txt"

# この値以上の precision は「うますぎ」疑い
SUSPICIOUS_PRECISION = 0.70
# 店間の precision 差が大きいと定義ズレ疑い
SHOP_GAP_WARN = 0.35


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _load_yaml(path: Path) -> Any:
    if not path.exists():
        return None
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _precisions_from_results(results: list[dict[str, Any]]) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for r in results or []:
        for phase in ("explore", "holdout"):
            for row in (r.get(phase) or {}).get("rows") or []:
                for key in ("before_precision", "after_precision"):
                    val = row.get(key)
                    if isinstance(val, (int, float)):
                        out.append((f"{r.get('id')}/{phase}/{row.get('shop_key')}/{key}", float(val)))
    return out


def _all_rows_flat(results: list[dict[str, Any]]) -> bool:
    """仮説を動かしても精度が一切変わっていないか。"""
    saw_numeric = False
    for r in results or []:
        if r.get("id") == "null_control_noise":
            continue
        for phase in ("explore", "holdout"):
            for row in (r.get(phase) or {}).get("rows") or []:
                bp, ap = row.get("before_precision"), row.get("after_precision")
                if isinstance(bp, (int, float)) and isinstance(ap, (int, float)):
                    saw_numeric = True
                    if abs(float(bp) - float(ap)) > 1e-9:
                        return False
    return saw_numeric


def critique_research_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """research 結果を批判的に採点する。採用判断はしない。"""
    findings: list[dict[str, str]] = []
    gate = payload.get("label_gate") or {}
    results = list(payload.get("results") or [])
    trust = "trust"
    forbid: list[str] = [
        "research 結果だけで重みを採用しない（causal 明示のみ）",
        "ネット記事・現場メモを未検証で採用しない",
    ]

    status = str(gate.get("status") or ("pass" if gate.get("ok") else "fail"))
    if status == "fail":
        trust = "do_not_trust"
        findings.append(
            {
                "severity": "critical",
                "code": "label_fail",
                "msg": "ラベルゲート FAIL。精度数字は信用しない",
            }
        )
        forbid.append("精度比較・改善報告を対外共有しない")
    elif status == "provisional" or gate.get("metrics_provisional"):
        trust = "provisional"
        findings.append(
            {
                "severity": "high",
                "code": "label_provisional",
                "msg": "ラベル暫定。headline 精度は参考値扱い",
            }
        )
        forbid.append("暫定精度を『改善した』と断定しない")

    pg = payload.get("premises_gate") or {}
    pg_status = str(pg.get("status") or "")
    if pg_status == "fail":
        if trust == "trust":
            trust = "provisional"
        findings.append(
            {
                "severity": "high",
                "code": "premise_fail",
                "msg": "前提ゲート FAIL。失敗前提に依存する仮説は採用しない",
            }
        )
        forbid.append("失敗前提に依存する重み変更を自動採用しない")
    elif pg_status == "provisional" or pg.get("provisional_premise_ids"):
        if trust == "trust":
            trust = "provisional"
        findings.append(
            {
                "severity": "medium",
                "code": "premise_provisional",
                "msg": "未検証前提あり（島厚＝配分意図など）。数字は暫定扱い",
            }
        )

    paths = payload.get("report_paths") or {}
    if paths.get("feature_gap"):
        findings.append(
            {
                "severity": "low",
                "code": "feature_gap",
                "msg": "特徴量ギャップ監査あり。スペック未接続項目を確認",
            }
        )
    discovery = payload.get("factor_discovery") or {}
    interesting = int(discovery.get("interesting") or 0)
    unresolved = int(discovery.get("unmeasurable_ideas") or 0)
    if interesting > 0:
        findings.append(
            {
                "severity": "medium",
                "code": "factor_candidates",
                "msg": (
                    f"既存ノブ外の要因候補を{interesting}件検出。"
                    "相関スクリーニング段階なので未採用"
                ),
            }
        )
    elif paths.get("factor_catalog"):
        findings.append(
            {
                "severity": "low",
                "code": "factor_discovery_clear",
                "msg": "新要因を探索したが、期間分割で再現する候補はまだない",
            }
        )
    if unresolved > 0:
        findings.append(
            {
                "severity": "low",
                "code": "factor_needs_source",
                "msg": (
                    f"メーカー記念日等の未観測要因が{unresolved}件。"
                    "出典・メーカー列などが揃うまで候補止め"
                ),
            }
        )

    for name, prec in _precisions_from_results(results):
        if prec >= SUSPICIOUS_PRECISION:
            if trust == "trust":
                trust = "provisional"
            findings.append(
                {
                    "severity": "high",
                    "code": "suspicious_precision",
                    "msg": f"精度が高すぎる疑い: {name}={prec:.0%}（定義崩れ/サンプル偏りを疑え）",
                }
            )
            break

    # 店間ギャップ（同一フェーズの before）— 両店に有効な精度があるときだけ
    by_phase: dict[str, list[float]] = {}
    for r in results:
        for phase in ("explore", "holdout"):
            vals = []
            for row in (r.get(phase) or {}).get("rows") or []:
                bp = row.get("before_precision")
                if isinstance(bp, (int, float)):
                    vals.append(float(bp))
            if len(vals) >= 2:
                by_phase[f"{r.get('id')}/{phase}"] = vals
    for key, vals in by_phase.items():
        gap = max(vals) - min(vals)
        if gap >= SHOP_GAP_WARN:
            findings.append(
                {
                    "severity": "low",
                    "code": "shop_gap",
                    "msg": (
                        f"店間精度差が大きい: {key} gap={gap:.0%}"
                        "（店癖の可能性。合否は主店で判断。他店悪化だけでは棄却しない）"
                    ),
                }
            )
            break
    # 片店だけのデータしかない比較は店間差扱いにしない（取得失敗日の誤警報防止）

    if any(r.get("status") == "validator_warning" for r in results):
        trust = "do_not_trust"
        findings.append(
            {
                "severity": "critical",
                "code": "validator_soft",
                "msg": "ノイズ対照が通った。検証器が甘い→改善判定を信じない",
            }
        )
        forbid.append("supported でも採用候補に上げない（検証器修正が先）")

    if any(r.get("status") == "spurious_suspect" for r in results):
        findings.append(
            {
                "severity": "medium",
                "code": "spurious",
                "msg": "探索のみ改善。偶然の疑い→代替説明を優先",
            }
        )

    if any(r.get("status") == "supported" for r in results):
        findings.append(
            {
                "severity": "medium",
                "code": "supported_not_settled",
                "msg": "supported でも代替説明は残る。別期間再検証なしに採用しない",
            }
        )
        forbid.append("supported 1回だけで causal --adopt しない")

    if any(r.get("status") == "no_signal" for r in results) or _all_rows_flat(results):
        findings.append(
            {
                "severity": "medium",
                "code": "no_signal",
                "msg": "仮説変更で精度が動かない。寄与が効いていないか指標が鈍い",
            }
        )

    # ログ上の連敗
    log = _load_yaml(RESEARCH_LOG)
    if isinstance(log, list) and log:
        recent = log[-12:]
        from collections import Counter

        rejects = Counter(
            str(x.get("id"))
            for x in recent
            if x.get("decision") == "reject" and x.get("id") != "null_control_noise"
        )
        for hid, n in rejects.most_common(3):
            if n >= 3:
                findings.append(
                    {
                        "severity": "low",
                        "code": "repeat_reject",
                        "msg": f"{hid} が直近で{n}回 reject。同仮説の再試行を止め代替へ",
                    }
                )

    if not findings:
        findings.append(
            {
                "severity": "info",
                "code": "clear",
                "msg": "重大な赤旗なし。それでも採用は data 検証（causal）経由のみ",
            }
        )

    # 重複 msg を軽く整理
    seen: set[str] = set()
    uniq: list[dict[str, str]] = []
    for f in findings:
        if f["msg"] in seen:
            continue
        seen.add(f["msg"])
        uniq.append(f)

    return {
        "at": _now(),
        "role": "critique",
        "trust_level": trust,
        "claim_under_review": "今日の精度数字と仮説判定は信頼してよいか",
        "findings": uniq,
        "forbidden_actions": forbid,
        "allowed_next": [
            "自動キューに従い翌日 research が消化する（人が選ばない）",
            "止めたいときだけキューを空にする / SkipResearch",
            "本番の重み採用は店ごと。その店のホールドアウト通過後の因果ゲート",
        ],
        "research_phase": payload.get("phase"),
        "label_gate_status": status,
        "results": results,
        "next_actions": list(payload.get("next_actions") or []),
        "top_collapsed": list((payload.get("label_gate") or {}).get("top_collapsed") or []),
        "unfixed_data_issues": _unfixed_data_issues_from_payload(payload),
    }


def _unfixed_data_issues_from_payload(payload: dict[str, Any]) -> list[str]:
    """自動再取得でも残ったデータ問題を短文で返す。"""
    gate = payload.get("label_gate") or {}
    out: list[str] = []
    for issue in gate.get("hard_issues") or []:
        text = str(issue)
        if "取得失敗" in text or "使える日" in text:
            out.append(text)
    excluded = gate.get("excluded_dates") or {}
    if isinstance(excluded, dict):
        for shop, dates in excluded.items():
            if not dates:
                continue
            pretty = []
            for d in list(dates)[:3]:
                try:
                    _y, m, day = str(d).split("-")
                    pretty.append(f"{int(m)}/{int(day)}")
                except ValueError:
                    pretty.append(str(d))
            shop_short = str(shop).replace("super_dome_", "").replace("entertainment_", "")
            out.append(f"{shop_short}: 計測から外した日 → {' / '.join(pretty)}")
    # 重複除去
    seen: set[str] = set()
    uniq: list[str] = []
    for x in out:
        if x in seen:
            continue
        seen.add(x)
        uniq.append(x)
    return uniq[:6]


# 落ちた仮説の次候補（原因別に分岐。単純マップだけにしない）
_ALT_AFTER_REJECT: dict[str, list[str]] = {
    "weaken_island": [
        "web_island_rotation_myth",
        "weaken_event",
        "weaken_machine",
        "strengthen_dai",
    ],
    "strengthen_island": ["weaken_island", "web_island_rotation_myth", "strengthen_machine"],
    "weaken_prev_assist": ["strengthen_prev_assist", "soften_prev_diff_penalty", "weaken_event"],
    "strengthen_prev_assist": ["weaken_prev_assist", "harden_prev_diff_penalty"],
    "strengthen_dai": ["weaken_dai", "strengthen_tail", "weaken_machine"],
    "weaken_dai": ["strengthen_dai", "strengthen_machine"],
    "strengthen_tail": ["weaken_tail", "strengthen_dai", "weaken_event"],
    "weaken_tail": ["strengthen_tail", "strengthen_prev_assist"],
    "weaken_event": ["strengthen_event", "weaken_machine", "soften_prev_diff_penalty"],
    "strengthen_event": ["weaken_event", "web_island_rotation_myth"],
    "weaken_machine": ["strengthen_machine", "web_island_rotation_myth", "weaken_event"],
    "strengthen_machine": ["weaken_machine", "strengthen_dai"],
    "soften_prev_diff_penalty": ["harden_prev_diff_penalty", "weaken_prev_assist"],
    "harden_prev_diff_penalty": ["soften_prev_diff_penalty", "strengthen_prev_assist"],
    "web_island_rotation_myth": ["weaken_island", "strengthen_machine", "weaken_event"],
}

_DEFAULT_TRY_ORDER = [
    "metric_exclude_collapsed",
    "metric_stricter_quantile",
    "weaken_prev_assist",
    "weaken_event",
    "weaken_machine",
    "strengthen_dai",
    "web_island_rotation_myth",
    "strengthen_tail",
    "soften_prev_diff_penalty",
    "weaken_island",
]


def propose_auto_actions(critique: dict[str, Any]) -> list[dict[str, Any]]:
    """批判結果から、翌日以降に自動実行する行動を決める。

    人が「何を直すか」を選ばない。止める権限だけ人が持つ。
    """
    actions: list[dict[str, Any]] = []
    seen: set[str] = set()
    trust = str(critique.get("trust_level") or "provisional")
    codes = {str(f.get("code")) for f in (critique.get("findings") or [])}
    results = list(critique.get("results") or [])

    def _add(
        *,
        kind: str,
        plain: str,
        priority: int,
        hypothesis_id: str | None = None,
        reason: str,
    ) -> None:
        key = f"{kind}:{hypothesis_id or plain}"
        if key in seen:
            return
        seen.add(key)
        actions.append(
            {
                "kind": kind,
                "plain": plain,
                "priority": priority,
                "hypothesis_id": hypothesis_id,
                "reason": reason,
                "auto": True,
                "status": "queued",
            }
        )

    tried = {str(r.get("id")) for r in results if r.get("id")}
    rejected = {
        str(r.get("id"))
        for r in results
        if r.get("decision") == "reject"
        and r.get("status") not in {"no_signal", "control_ok"}
        and r.get("id") not in {None, "null_control_noise"}
    }
    no_signal_ids = {
        str(r.get("id"))
        for r in results
        if r.get("status") == "no_signal" and r.get("id")
    }
    supported = {
        str(r.get("id"))
        for r in results
        if r.get("status") == "supported" and r.get("id")
    }

    # 検証器が甘い日は重みいじりを止めて検査厳格化メモのみ
    if "validator_soft" in codes or (
        trust == "do_not_trust" and "validator_soft" in codes
    ):
        _add(
            kind="harden_validator",
            plain="検査が甘いので、次は期間を延ばして同じ検査をもう一度やる",
            priority=3,
            reason="validator_soft",
        )

    # supported → 別期間で自動再検証
    for hid in supported:
        title = _TITLE_JA.get(hid, hid)
        _add(
            kind="try_hypothesis",
            plain=f"「{title}」をもう一度、別の日でためす",
            priority=4,
            hypothesis_id=hid,
            reason="supported_needs_recheck",
        )

    # 無信号 → 指標修正を最優先（重みの別候補より先）
    if no_signal_ids or "no_signal" in codes:
        for hid in (
            "metric_exclude_collapsed",
            "metric_stricter_quantile",
            "metric_prefer_lift",
            "metric_relax_collapse_cap",
        ):
            title = _TITLE_JA.get(hid, hid)
            _add(
                kind="try_hypothesis",
                plain=f"「{title}」をためす（重みを変えても数字が動かないため）",
                priority=2,
                hypothesis_id=hid,
                reason="no_signal_metric_first",
            )
        for hid in ("weaken_event", "weaken_machine", "web_island_rotation_myth"):
            if hid in tried:
                continue
            title = _TITLE_JA.get(hid, hid)
            _add(
                kind="try_hypothesis",
                plain=f"「{title}」をためす（交絡・別原因の疑い）",
                priority=6,
                hypothesis_id=hid,
                reason="no_signal_alt_cause",
            )

    # reject（数字は動いたが改善せず）→ 原因別の代替へ
    for hid in rejected:
        for alt in _ALT_AFTER_REJECT.get(hid, _DEFAULT_TRY_ORDER):
            if alt in tried and alt in rejected:
                continue
            if alt in no_signal_ids:
                continue
            title = _TITLE_JA.get(alt, alt)
            _add(
                kind="try_hypothesis",
                plain=f"「{title}」を次にためす",
                priority=8,
                hypothesis_id=alt,
                reason=f"alt_after_reject:{hid}",
            )

    # ラベル暫定 / うますぎ → 指標仮説を最優先（重みより先に直す）
    if "label_provisional" in codes or "label_fail" in codes:
        collapsed = critique.get("top_collapsed") or []
        names = [str(x.get("machine") or x) for x in collapsed[:3]]
        note = "、".join(names) if names else "一部機種"
        _add(
            kind="try_hypothesis",
            plain=f"潰れ機種（{note}）を当たり判定から外す指標修正をためす",
            priority=2,
            hypothesis_id="metric_exclude_collapsed",
            reason="label_provisional_metric_fix",
        )
        _add(
            kind="try_hypothesis",
            plain="潰れ判定を緩めて機種別の当たり線を増やす",
            priority=3,
            hypothesis_id="metric_relax_collapse_cap",
            reason="label_provisional_metric_fix",
        )
        _add(
            kind="continue_research_provisional",
            plain=(
                f"当たり判定が怪しい機種（{note}）は数字を参考扱いのまま、"
                "残りの仮説を自動でためす"
            ),
            priority=7,
            reason="label_provisional_auto_continue",
        )

    if "suspicious_precision" in codes:
        _add(
            kind="try_hypothesis",
            plain="高設定ラベルを厳しくして、うますぎ精度を抑える",
            priority=2,
            hypothesis_id="metric_stricter_quantile",
            reason="suspicious_metrics",
        )
        _add(
            kind="try_hypothesis",
            plain="改善判定を精度％よりリフト優先にする",
            priority=3,
            hypothesis_id="metric_prefer_lift",
            reason="suspicious_metrics",
        )
        _add(
            kind="distrust_headline",
            plain="うますぎ精度の店はラベル疑い。見出し％は無視して仮説検証だけ続ける",
            priority=5,
            reason="suspicious_metrics",
        )
    elif "shop_gap" in codes:
        _add(
            kind="observe",
            plain="店ごとの当たり率の差は店癖。店別に本体として判断する",
            priority=6,
            reason="shop_habit_observe",
        )

    # 何も積めなければデフォルト消化
    if not any(a.get("kind") == "try_hypothesis" for a in actions):
        for hid in _DEFAULT_TRY_ORDER:
            if hid in rejected:
                continue
            title = _TITLE_JA.get(hid, hid)
            _add(
                kind="try_hypothesis",
                plain=f"「{title}」を順にためす",
                priority=15,
                hypothesis_id=hid,
                reason="default_drain",
            )

    actions.sort(key=lambda a: (int(a.get("priority") or 99), str(a.get("plain"))))
    return actions


def write_auto_action_queue(actions: list[dict[str, Any]]) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "_doc": "批判後の自動行動キュー。人が選ばない。research が消化する。",
        "updated_at": _now(),
        "actions": actions,
    }
    AUTO_ACTION_QUEUE.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return AUTO_ACTION_QUEUE


def load_auto_action_queue() -> list[dict[str, Any]]:
    raw = _load_yaml(AUTO_ACTION_QUEUE)
    if not isinstance(raw, dict):
        return []
    actions = raw.get("actions") or []
    return list(actions) if isinstance(actions, list) else []


def mark_auto_actions_tried(hypothesis_ids: set[str] | list[str]) -> Path | None:
    """検証した仮説をキュー上 tried にする（翌日の優先消化を空ける）。"""
    ids = {str(x) for x in hypothesis_ids if x}
    if not ids:
        return None
    actions = load_auto_action_queue()
    if not actions:
        return None
    changed = False
    now = _now()
    for action in actions:
        hid = str(action.get("hypothesis_id") or "")
        if hid not in ids:
            continue
        if str(action.get("status") or "queued") in {"done", "cancelled"}:
            continue
        action["status"] = "tried"
        action["tried_at"] = now
        changed = True
    if not changed:
        return None
    return write_auto_action_queue(actions)


_TRUST_JA = {
    "trust": (
        "今日の当たり率は、だいたい見てよい",
        "大きな赤旗は見当たらない。次の仮説は自動でためす",
    ),
    "provisional": (
        "今日の当たり率は、まだ信用しすぎないで",
        "数字は参考扱い。直し方は自動キューが決めて進める",
    ),
    "do_not_trust": (
        "今日の当たり率は、信用しないで",
        "うまい数字は無視。検査・土台側の自動アクションを優先する",
    ),
}

_STATUS_JA = {
    "supported": "よさそう（まだ確定じゃない）",
    "rejected": "効かなかった（数字は動いた）",
    "no_signal": "何も動かない（重み無効 or 指標が鈍い）",
    "spurious_suspect": "たまたまっぽい（前半だけ良い）",
    "validator_warning": "検査が甘いかも",
    "control_ok": "検査OK（でたらめでは良くならない）",
    "control_fail": "検査NG",
}

_FINDING_JA = {
    "label_fail": "当たり判定の土台が壊れている",
    "label_provisional": "一部の機種で当たり判定がいまだ怪しい",
    "premise_fail": "前提（島厚＝配分など）が崩れている",
    "premise_provisional": "前提がいまだ未検証（島・機種・設定差）",
    "feature_gap": "データはあるが予測に未接続の項目がある",
    "factor_candidates": "今まで見ていなかった要因に再現候補がある（まだ未採用）",
    "factor_discovery_clear": "新しい要因も調べたが、再現候補はまだない",
    "factor_needs_source": "メーカー記念日などは出典・データ待ち",
    "suspicious_precision": "当たり率の数字がうますぎる（盛り・偏りの疑い）",
    "shop_gap": "店によって当たり率の差がある（店別本体。混ぜて判定しない）",
    "validator_soft": "検査（でたらめ変更）が通ってしまった",
    "spurious": "前半だけ良くて、後半では怪しい",
    "supported_not_settled": "一度うまく見えても、確定にはまだ早い",
    "no_signal": "設定を変えても数字が動かなかった",
    "repeat_reject": "同じ仮説が何度も外れ続けている",
    "clear": "大きな問題は見当たらない",
}

_TITLE_JA = {
    "weaken_island": "島の厚みを弱める",
    "strengthen_island": "島の厚みを強める",
    "weaken_prev_assist": "前日の据え置き期待を弱める",
    "strengthen_prev_assist": "前日の据え置き期待を強める",
    "strengthen_dai": "台の履歴をもっと見る",
    "weaken_dai": "台の履歴を弱める",
    "strengthen_tail": "末尾と曜日をもっと見る",
    "weaken_tail": "末尾と曜日を弱める",
    "weaken_event": "イベント加点を弱める",
    "strengthen_event": "イベント加点を強める",
    "weaken_machine": "機種厚を弱める",
    "strengthen_machine": "機種厚を強める",
    "soften_prev_diff_penalty": "前日差枚ペナルティを緩める",
    "harden_prev_diff_penalty": "前日差枚ペナルティを厳しくする",
    "enable_identifiability_machine_trust": "設定判別力で機種厚を縮小する",
    "null_control_noise": "でたらめ変更の検査",
    "web_island_rotation_myth": "島ローテ寄り（島強・機種弱）",
    "metric_exclude_collapsed": "潰れ機種を当たり判定から外す",
    "metric_use_identifiability": "設定差が薄い機種をラベルから外す",
    "metric_stricter_quantile": "高設定ラベルを厳しくする",
    "metric_relax_collapse_cap": "潰れ判定を緩める",
    "metric_prefer_lift": "リフト優先の改善判定にする",
    "metric_lower_suspicious_cap": "うますぎ判定を厳しくする",
}


def _finding_plain(finding: dict[str, str]) -> str:
    code = str(finding.get("code") or "")
    if code in _FINDING_JA:
        return _FINDING_JA[code]
    msg = str(finding.get("msg") or "").strip()
    return msg or "（内容不明）"


def _hyp_line(result: dict[str, Any]) -> str:
    hid = str(result.get("id") or "?")
    title = _TITLE_JA.get(hid) or str(result.get("title") or hid)
    st = str(result.get("status") or "")
    ja = _STATUS_JA.get(st, st or "判定なし")
    return f"・{title} → {ja}"


_AUDIT_TRUST_JA = {
    "trust": "信用寄り",
    "provisional": "保留",
    "do_not_trust": "信用しない",
}

_AGREE_JA = {
    "promotion_ready": "一致→昇格候補あり（本番反映はまだしない）",
    "agree": "信用度は一致（昇格候補なし）",
    "trust_agree_hyp_diverge": "信用度は近いが仮説判定が分かれた",
    "diverge": "検証と監査が不一致（昇格しない）",
}


def format_discord_plain(
    critique: dict[str, Any],
    *,
    as_of: date | None = None,
    max_findings: int = 3,
    max_hyps: int = 4,
) -> str:
    """Discord向け。専門用語なしの短い日本語。"""
    from datetime import date as _date

    d = as_of or _date.today()
    trust = str(critique.get("trust_level") or "provisional")
    headline, reason = _TRUST_JA.get(trust, _TRUST_JA["provisional"])
    dual = critique.get("dual_audit") or {}
    reconcile = dual.get("reconcile") or {}
    auditor = dual.get("auditor") or {}
    if trust == "do_not_trust" or reconcile.get("agreement") == "diverge":
        head = f"【設置の研究メモ・注意】{d.month}/{d.day}"
    else:
        head = f"【設置の研究メモ】{d.month}/{d.day}"

    lines = [
        head,
        "",
        f"検証側: {headline}",
        f"理由: {reason}",
    ]
    a_trust = str(auditor.get("trust_level") or "")
    if a_trust:
        lines.append(f"監査側: {_AUDIT_TRUST_JA.get(a_trust, a_trust)}（事実のみ・結論非公開）")
    agree = str(reconcile.get("agreement") or "")
    if agree:
        lines.append(f"二重監査: {_AGREE_JA.get(agree, agree)}")
    cands = list(reconcile.get("promotion_candidates") or [])
    if cands:
        lines.append("昇格候補: " + " / ".join(str(c.get("id")) for c in cands[:4]))
    else:
        lines.append("昇格候補: なし")

    unfixed = [str(x) for x in (critique.get("unfixed_data_issues") or []) if x]
    if unfixed:
        lines.append("")
        lines.append("自動で直せなかった点:")
        for u in unfixed[:4]:
            lines.append(f"・{u}")

    plain_findings: list[str] = []
    for f in critique.get("findings") or []:
        if f.get("code") == "clear":
            continue
        plain_findings.append(_finding_plain(f))
    if plain_findings:
        lines.append("")
        lines.append("気になる点:")
        for p in plain_findings[:max_findings]:
            lines.append(f"・{p}")

    results = list(critique.get("results") or [])
    hyp_lines = [_hyp_line(r) for r in results[:max_hyps] if r.get("id")]
    if hyp_lines:
        lines.append("")
        lines.append("今日ためしたこと:")
        lines.extend(hyp_lines)

    nexts = [str(a.get("plain") or "") for a in (critique.get("auto_actions") or [])]
    nexts = [n for n in nexts if n]
    if not nexts:
        nexts = [str(x) for x in (critique.get("next_actions") or []) if x]
    if nexts:
        lines.append("")
        lines.append("これから自動で進めること（あなたが選ぶ必要なし）:")
        for n in nexts[:4]:
            lines.append(f"・{n}")

    lines.append("")
    lines.append("やってはいけない:")
    lines.append("・この数字で「精度が上がった」と決めつけない")
    lines.append("・設定の本番反映を手で急がない（二重監査一致＋promote 明示）")
    lines.append("")
    lines.append("あなたの役: 昇格候補がある日だけ可否を見る。無ければ止めたいときだけ。")
    body = "\n".join(lines) + "\n"
    head = _scoreboard_discord_prefix()
    return head + body


def _scoreboard_discord_prefix() -> str:
    """研究メモの前に台出し成績。無ければ目標の注意だけ。"""
    try:
        from slot_analyzer.setting_scoreboard import SCOREBOARD_LATEST_TXT

        if SCOREBOARD_LATEST_TXT.exists():
            text = SCOREBOARD_LATEST_TXT.read_text(encoding="utf-8").strip()
            if text:
                return text + "\n\n"
    except OSError:
        pass
    return "【台出し成績】ファイルなし。研究のやり直し精度は目標ではない。\n\n"


DISCORD_PLAIN_LATEST = REPORT_DIR / "setting_research_discord.txt"


def write_discord_plain(text: str) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    DISCORD_PLAIN_LATEST.write_text(text, encoding="utf-8")
    return DISCORD_PLAIN_LATEST


def notify_discord_plain(text: str, *, channel: str = "setting") -> None:
    from slot_analyzer.discord_notify import try_send_discord_message

    ok = try_send_discord_message(
        text, channel=channel, username="setting_research"
    )
    if not ok:
        raise RuntimeError("discord soft-fail: setting research notify failed")


def format_critique_report(critique: dict[str, Any]) -> str:
    lines = [
        "# 設置狙い 批判レビュー（自動・検証役とは別）",
        f"at: {critique.get('at')}",
        f"trust_level: {str(critique.get('trust_level')).upper()}",
        "",
        f"## 検証中の主張",
        f"- {critique.get('claim_under_review')}",
        f"- research phase: {critique.get('research_phase')}",
        f"- label gate: {critique.get('label_gate_status')}",
        "",
        "## 赤旗・指摘",
    ]
    for f in critique.get("findings") or []:
        lines.append(f"- [{f.get('severity')}] {f.get('msg')}")
    lines.append("")
    lines.append("## 今日やってはいけないこと")
    for x in critique.get("forbidden_actions") or []:
        lines.append(f"- {x}")
    lines.append("")
    lines.append("## 自動で進めること（人が選ばない）")
    for a in critique.get("auto_actions") or []:
        lines.append(
            f"- [{a.get('priority')}] {a.get('plain')} ({a.get('reason')})"
        )
    lines.append("")
    lines.append("## やってよい次アクション")
    for x in critique.get("allowed_next") or []:
        lines.append(f"- {x}")
    dual = critique.get("dual_audit") or {}
    reconcile = dual.get("reconcile") or {}
    if reconcile:
        lines.append("")
        lines.append("## 二重監査")
        lines.append(f"- verifier_trust: {reconcile.get('verifier_trust')}")
        lines.append(f"- auditor_trust: {reconcile.get('auditor_trust')}")
        lines.append(f"- agreement: {reconcile.get('agreement')}")
        cands = reconcile.get("promotion_candidates") or []
        if cands:
            lines.append("- promotion_candidates:")
            for c in cands:
                lines.append(f"  - {c.get('id')}")
        else:
            lines.append("- promotion_candidates: (なし)")
        lines.append("- auto_adopt: false")
    lines.append("")
    lines.append("## 別AI向け（盲目監査）")
    lines.append("- 事実のみプロンプト: `data/reports/setting_audit_blind_prompt.md`")
    lines.append("- 検証役の trust/findings は載せない。回答は `setting_audit_external_response.yaml` に置ける")
    lines.append(f"- 参考用（結論つき）旧プロンプト: `{CRITIQUE_LLM_PROMPT}`")
    lines.append(f"- 自動行動キュー: `{AUTO_ACTION_QUEUE}`")
    return "\n".join(lines) + "\n"


def format_llm_critique_prompt(
    critique: dict[str, Any],
    research_text: str | None = None,
) -> str:
    """参考用。本番の独立監査は setting_blind_audit の事実のみプロンプトを使う。"""
    research_text = (research_text or "").strip()
    if len(research_text) > 6000:
        research_text = research_text[:6000] + "\n…(truncated)"
    findings = "\n".join(
        f"- [{f.get('severity')}] {f.get('msg')}" for f in (critique.get("findings") or [])
    )
    return f"""あなたは設置狙い予測パイプラインの**批判者**です（参考用・盲目監査ではない）。
独立監査には `setting_audit_blind_prompt.md` を使うこと。

## 自動批判の要約（鵜呑み禁止）
- trust_level: {critique.get('trust_level')}
- label_gate: {critique.get('label_gate_status')}
{findings}

## 今日の research レポート
```
{research_text or '(なし)'}
```

## 必ず答えること
1. この精度数字を信じてよいか（yes / provisional / no）と理由
2. 一番危ない前提を3つ
3. 「改善した」と誤認しうるポイント
4. 検証役が見落としがちな代替説明
5. 明日のデータ取得後に確認すべき具体チェック（計測可能なもの）

## 禁止
- 重みや閾値の具体的な採用指示
- 未検証のネット知恵の推奨
- 実装コードの長文
"""


def write_critique_artifacts(
    critique: dict[str, Any],
    *,
    research_text: str | None = None,
) -> dict[str, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    body = format_critique_report(critique)
    stamp = _now().replace(":", "").replace("-", "")
    path = REPORT_DIR / f"setting_critique_{stamp}.md"
    path.write_text(body, encoding="utf-8")
    CRITIQUE_LATEST.write_text(body, encoding="utf-8")
    prompt = format_llm_critique_prompt(critique, research_text=research_text)
    CRITIQUE_LLM_PROMPT.write_text(prompt, encoding="utf-8")
    return {
        "critique": CRITIQUE_LATEST,
        "llm_prompt": CRITIQUE_LLM_PROMPT,
        "stamped": path,
    }


def run_critique_after_research(
    payload: dict[str, Any],
    *,
    research_text: str | None = None,
    as_of: date | None = None,
    notify: bool = False,
) -> dict[str, Any]:
    critique = critique_research_payload(payload)
    from slot_analyzer.setting_blind_audit import run_dual_audit_after_research

    dual = run_dual_audit_after_research(payload, verifier_critique=critique)
    critique["dual_audit"] = {
        "auditor": dual.get("auditor"),
        "reconcile": dual.get("reconcile"),
        "paths": dual.get("paths"),
    }
    actions = propose_auto_actions(critique)
    # research で今日ためした仮説は tried のまま残し、翌日の枠を空ける
    prev_by_id = {
        str(a.get("hypothesis_id") or ""): a for a in load_auto_action_queue()
    }
    for action in actions:
        hid = str(action.get("hypothesis_id") or "")
        old = prev_by_id.get(hid) or {}
        if str(old.get("status") or "") == "tried":
            action["status"] = "tried"
            if old.get("tried_at"):
                action["tried_at"] = old.get("tried_at")
        else:
            action.setdefault("status", "queued")
    critique["auto_actions"] = actions
    action_path = write_auto_action_queue(actions)
    paths = write_critique_artifacts(critique, research_text=research_text)
    paths["auto_actions"] = action_path
    for k, v in (dual.get("paths") or {}).items():
        paths[f"dual_{k}"] = Path(v)
    plain = format_discord_plain(critique, as_of=as_of)
    plain_path = write_discord_plain(plain)
    paths["discord_plain"] = plain_path
    critique["report_paths"] = {k: str(v) for k, v in paths.items()}
    critique["discord_plain"] = plain
    if notify:
        try:
            notify_discord_plain(plain)
            critique["discord_notified"] = True
        except Exception as exc:  # noqa: BLE001 — 通知失敗で研究を落とさない
            critique["discord_notified"] = False
            critique["discord_error"] = str(exc)
    return critique