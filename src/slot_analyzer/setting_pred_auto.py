"""設定予測の自動下書き・自動採点（Discord通知用）。"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from slot_analyzer.config import PROJECT_ROOT, load_config
from slot_analyzer.setting_pred import (
    DEFAULT_SHOPS,
    ensure_day,
    format_day,
    format_summary,
    iter_day_files,
    load_day,
    pred_path,
    save_day,
    set_shop_prediction,
    set_verification,
    summarize,
)

WEEKDAY_JP = ("月", "火", "水", "木", "金", "土", "日")
CSV_DIR = PROJECT_ROOT / "data" / "csv"


def _enriched_path(shop_key: str) -> Path:
    return CSV_DIR / f"{shop_key}_ptown_machine_daily_enriched.csv"


def load_enriched(shop_key: str) -> pd.DataFrame:
    path = _enriched_path(shop_key)
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, low_memory=False)
    if "date" not in df.columns:
        return pd.DataFrame()
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    if "setting_score" in df.columns:
        df["setting_score"] = pd.to_numeric(df["setting_score"], errors="coerce")
    if "diff_coins" in df.columns:
        df["diff_coins"] = pd.to_numeric(df["diff_coins"], errors="coerce")
    if "dai_tail" in df.columns:
        df["dai_tail"] = (
            pd.to_numeric(df["dai_tail"], errors="coerce").fillna(-1).astype(int).astype(str)
        )
        df.loc[df["dai_tail"] == "-1", "dai_tail"] = ""
    return df


def _is_event_day(shop_key: str, business_date: date) -> bool:
    cfg = load_config()
    shop = cfg.shops.get(shop_key)
    if not shop:
        return False
    day = business_date.day
    for marker in shop.event_days:
        if marker == day:
            return True
        if 0 <= marker <= 9 and day % 10 == marker:
            return True
    return False


def _event_context(shop_key: str, business_date: date) -> dict[str, Any]:
    """定例イベ＋ぱちタウン最新情報."""
    from slot_analyzer.setting_dai_pred import (
        load_ptown_visit_events,
        summarize_ptown_events,
    )

    calendar = _is_event_day(shop_key, business_date)
    ptown = summarize_ptown_events(load_ptown_visit_events(shop_key, business_date))
    return {
        "calendar": calendar,
        "ptown": ptown,
        "active": bool(calendar or ptown["active"]),
    }


def _best_tail_for_weekday(df: pd.DataFrame, weekday_label: str) -> tuple[str | None, float]:
    if df.empty or "weekday" not in df.columns or "dai_tail" not in df.columns:
        return None, 0.0
    subset = df[df["weekday"] == weekday_label].copy()
    subset = subset[subset["dai_tail"].astype(str).str.len() > 0]
    if subset.empty or "setting_score" not in subset.columns:
        return None, 0.0
    grouped = (
        subset.groupby("dai_tail", dropna=False)["setting_score"]
        .agg(["mean", "count"])
        .reset_index()
    )
    min_count = 20 if len(subset) >= 200 else 10
    grouped = grouped[grouped["count"] >= min_count]
    if grouped.empty:
        return None, 0.0
    top = grouped.sort_values("mean", ascending=False).iloc[0]
    return str(top["dai_tail"]), float(top["mean"])


def _latest_date_before(df: pd.DataFrame, business_date: date) -> date | None:
    dates = sorted({d for d in df["date"].dropna().tolist() if d < business_date})
    return dates[-1] if dates else None


def _top_picks(df: pd.DataFrame, on_date: date, *, limit: int = 2) -> list[dict[str, str]]:
    day = df[df["date"] == on_date].copy()
    if day.empty or "setting_score" not in day.columns:
        return []
    day = day.dropna(subset=["setting_score"])
    if "confidence" in day.columns:
        high = day[day["confidence"] == "high"]
        if len(high) >= 3:
            day = high
    day = day.sort_values("setting_score", ascending=False).head(limit)
    picks: list[dict[str, str]] = []
    for _, row in day.iterrows():
        dai = str(row.get("cd_dai", "")).zfill(4)
        name = str(row.get("machine_name", ""))[:24]
        score = row.get("setting_score")
        diff = row.get("diff_coins")
        reason = f"スコア{score:.0f}" if pd.notna(score) else "高スコア帯"
        if pd.notna(diff):
            reason += f"/差枚{int(diff)}"
        picks.append(
            {
                "machine": name or "不明",
                "dai": dai,
                "reason": f"前日参考 {reason}",
                "confidence": "B",
            }
        )
    return picks


def draft_shop(
    shop_key: str,
    role: str,
    business_date: date,
    *,
    force: bool = False,
    history_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    df = history_df if history_df is not None else load_enriched(shop_key)
    if not df.empty:
        # リーク防止: 予測日より前のデータだけ使う
        df = df[df["date"] < business_date].copy()
    weekday = WEEKDAY_JP[business_date.weekday()]
    event_ctx = _event_context(shop_key, business_date)
    event = bool(event_ctx["active"])
    tail, tail_score = _best_tail_for_weekday(df, weekday)

    parts: list[str] = []
    confidence = "C"
    ptown = event_ctx["ptown"]
    if ptown.get("active") and ptown.get("summary"):
        parts.append(str(ptown["summary"]))
        confidence = "B"
    elif event_ctx["calendar"]:
        parts.append(f"イベント日傾向（日付{business_date.day}）")
        confidence = "B"
    if tail is not None and tail_score >= 55:
        parts.append(f"{weekday}曜は末尾{tail}が厚い傾向（平均スコア{tail_score:.0f}）")
        if confidence == "C":
            confidence = "B"
        if tail_score >= 65:
            confidence = "A"
    if not parts:
        parts.append(f"{weekday}曜はデータ上の明確偏り弱め・様子見")

    hypothesis = " / ".join(parts)
    ref_date = _latest_date_before(df, business_date)
    picks = _top_picks(df, ref_date) if ref_date else []

    # 本命実戦はメインかつ信頼度A/B、かつピックありのときだけ推奨
    action = "skip"
    if role == "main" and confidence in {"A", "B"} and picks and (event or tail_score >= 60):
        action = "play"
    if role == "sub":
        action = "skip"
        # サブは仮説だけ。実戦推奨はメイン優先
        if confidence == "A" and event:
            action = "play"

    return {
        "hypothesis": hypothesis,
        "confidence": confidence,
        "action": action,
        "picks": picks if action == "play" else picks[:1],
        "meta": {
            "auto": True,
            "ref_date": ref_date.isoformat() if ref_date else None,
            "event_day": event,
            "calendar_event_day": event_ctx["calendar"],
            "ptown_event": bool(ptown.get("active")),
            "ptown_event_summary": ptown.get("summary"),
            "best_tail": tail,
            "best_tail_score": round(tail_score, 1) if tail else None,
        },
    }


def apply_auto_draft(
    business_date: date,
    *,
    force: bool = False,
) -> tuple[Path, dict[str, Any]]:
    path, payload, _ = ensure_day(business_date)
    payload.setdefault("auto", {})
    payload["auto"]["drafted_at"] = datetime.now().replace(microsecond=0).isoformat(
        timespec="seconds"
    )

    for shop_key, role in DEFAULT_SHOPS:
        shop = payload["shops"].setdefault(
            shop_key,
            {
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
            },
        )
        existing_hyp = (shop.get("hypothesis") or "").strip()
        if existing_hyp and not force:
            continue
        draft = draft_shop(shop_key, role, business_date, force=force)
        set_shop_prediction(
            payload,
            shop_key,
            hypothesis=draft["hypothesis"],
            confidence=draft["confidence"],
            action=draft["action"],
            picks=draft["picks"],
            replace_picks=True,
        )
        shop = payload["shops"][shop_key]
        shop["auto_meta"] = draft["meta"]

    # 実戦日フラグ: メインが play なら True
    main = payload["shops"].get("super_dome_shinhorikawa") or {}
    payload["play_day"] = main.get("action") == "play"
    path = save_day(payload)
    return path, payload


def _grade_from_results(
    shop: dict[str, Any],
    day_df: pd.DataFrame,
) -> tuple[str, str]:
    if day_df.empty:
        return "pending", "当日データ未着"

    shop_avg = (
        float(day_df["diff_coins"].mean())
        if "diff_coins" in day_df.columns and day_df["diff_coins"].notna().any()
        else None
    )
    high_rate = (
        float(day_df["high_setting_score"].mean())
        if "high_setting_score" in day_df.columns
        else None
    )
    action = (shop.get("action") or "skip").lower()
    picks = shop.get("picks") or []
    hyp = shop.get("hypothesis") or ""
    best_tail = ((shop.get("auto_meta") or {}).get("best_tail")) or ""

    pick_scores: list[float] = []
    pick_diffs: list[float] = []
    for pick in picks:
        dai = str(pick.get("dai", "")).zfill(4)
        rows = day_df[day_df["cd_dai"].astype(str).str.zfill(4) == dai]
        if rows.empty:
            continue
        if "setting_score" in rows.columns and rows["setting_score"].notna().any():
            pick_scores.append(float(rows["setting_score"].iloc[0]))
        if "diff_coins" in rows.columns and rows["diff_coins"].notna().any():
            pick_diffs.append(float(rows["diff_coins"].iloc[0]))

    tail_hit = False
    if best_tail and "dai_tail" in day_df.columns and "setting_score" in day_df.columns:
        tail_df = day_df[day_df["dai_tail"].astype(str) == str(best_tail)]
        if not tail_df.empty and tail_df["setting_score"].mean() >= 58:
            tail_hit = True

    strong_shop = (shop_avg is not None and shop_avg >= 150) or (
        shop_avg is None and high_rate is not None and high_rate >= 0.45
    )
    weak_shop = (shop_avg is not None and shop_avg <= 0) or (
        shop_avg is None and high_rate is not None and high_rate <= 0.35
    )
    # 平均差枚が弱いプラスでも高設定率が低いなら弱寄り
    if shop_avg is not None and 0 < shop_avg < 150 and high_rate is not None:
        if high_rate <= 0.35:
            weak_shop = True
        elif high_rate >= 0.45:
            strong_shop = True

    if action == "skip":
        if weak_shop:
            return "skip_correct", f"見送り正解（店平均差枚{shop_avg:.0f}）" if shop_avg is not None else "見送り正解（弱い日）"
        if strong_shop:
            return "x", f"見送り失敗（店が強かった平均差枚{shop_avg:.0f}）" if shop_avg is not None else "見送り失敗"
        return "delta", "見送り・中間日"

    # play
    if pick_scores and sum(pick_scores) / len(pick_scores) >= 70:
        return "o", f"本命スコア平均{sum(pick_scores)/len(pick_scores):.0f}"
    if pick_diffs and sum(pick_diffs) / len(pick_diffs) >= 500:
        return "o", f"本命差枚平均{sum(pick_diffs)/len(pick_diffs):.0f}"
    if tail_hit and ("末尾" in hyp or best_tail):
        return "delta", f"末尾{best_tail}方向は当たったが台選定弱い"
    if strong_shop:
        return "delta", "店は強かったが本命未達"
    return "x", f"本命未達（店平均差枚{shop_avg:.0f}）" if shop_avg is not None else "本命未達"


def apply_auto_verify(
    business_date: date,
    *,
    force: bool = False,
) -> tuple[Path | None, dict[str, Any] | None]:
    payload = load_day(business_date)
    if payload is None:
        return None, None

    changed = False
    for shop_key, shop in (payload.get("shops") or {}).items():
        ver = shop.get("verification") or {}
        grade = (ver.get("grade") or "pending").lower()
        if grade != "pending" and not force:
            continue
        df = load_enriched(shop_key)
        day_df = df[df["date"] == business_date] if not df.empty else pd.DataFrame()
        new_grade, note = _grade_from_results(shop, day_df)
        if new_grade == "pending":
            continue
        set_verification(payload, shop_key, grade=new_grade, notes=f"auto: {note}")
        changed = True

    if not changed:
        return pred_path(business_date), payload

    payload.setdefault("auto", {})
    payload["auto"]["verified_at"] = datetime.now().replace(microsecond=0).isoformat(
        timespec="seconds"
    )
    path = save_day(payload)
    return path, payload


def build_discord_draft_message(payload: dict[str, Any]) -> str:
    names = {k: s.name for k, s in load_config().shops.items()}
    lines = [
        f"【設定予測・自動下書き】{payload.get('date')}",
        f"実戦推奨日: {'YES' if payload.get('play_day') else 'NO（見送り寄り）'}",
        "",
    ]
    for shop_key, shop in (payload.get("shops") or {}).items():
        name = names.get(shop_key, shop_key)
        role = shop.get("role")
        lines.append(f"[{role}] {name}")
        lines.append(f"仮説: {shop.get('hypothesis') or '-'}")
        lines.append(
            f"信頼度{shop.get('confidence')} / 行動:{shop.get('action')}"
        )
        for pick in shop.get("picks") or []:
            lines.append(
                f"  本命 {pick.get('machine')} #{pick.get('dai')} ({pick.get('reason')})"
            )
        lines.append("")
    lines.append("※自動下書き。打つ判断は資金ルール優先。採点も夜に自動で入れる。")
    return "\n".join(lines).strip()


def build_discord_verify_message(payload: dict[str, Any]) -> str:
    names = {k: s.name for k, s in load_config().shops.items()}
    lines = [f"【設定予測・自動採点】{payload.get('date')}", ""]
    for shop_key, shop in (payload.get("shops") or {}).items():
        name = names.get(shop_key, shop_key)
        ver = shop.get("verification") or {}
        lines.append(
            f"{name}: {ver.get('grade')} - {ver.get('notes') or ''}"
        )
    lines.append("")
    paths = iter_day_files(days=28)
    if paths:
        lines.append(format_summary(summarize(paths), shop_names=names).strip())
    return "\n".join(lines).strip()


def _stamp_path(kind: str, business_date: date) -> Path:
    from slot_analyzer.setting_pred import PRED_DIR

    PRED_DIR.mkdir(parents=True, exist_ok=True)
    return PRED_DIR / f".{kind}_{business_date.isoformat()}"


def _already_sent(kind: str, business_date: date) -> bool:
    return _stamp_path(kind, business_date).exists()


def _mark_sent(kind: str, business_date: date) -> None:
    _stamp_path(kind, business_date).write_text(_now_stamp(), encoding="utf-8")


def _now_stamp() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def run_morning(
    *,
    business_date: date | None = None,
    force: bool = False,
    notify: bool = True,
    once_per_day: bool = True,
) -> str:
    d = business_date or date.today()
    if once_per_day and notify and not force and _already_sent("morning", d):
        return f"skip morning notify (already sent) {pred_path(d)}"
    # 前日の未採点があれば先に採点
    yday = d - timedelta(days=1)
    apply_auto_verify(yday)
    path, payload = apply_auto_draft(d, force=force)
    text = build_discord_draft_message(payload)
    if notify:
        from slot_analyzer.discord_notify import send_discord_message

        try:
            send_discord_message(text, channel="morning", username="setting_pred")
            if once_per_day:
                _mark_sent("morning", d)
        except Exception as exc:  # noqa: BLE001
            text += f"\n\n(Discord送信失敗: {exc})"
    return f"{path}\n\n{text}"


def run_evening(
    *,
    business_date: date | None = None,
    force: bool = False,
    notify: bool = True,
    once_per_day: bool = True,
) -> str:
    d = business_date or date.today()
    if once_per_day and notify and not force and _already_sent("evening", d):
        path, payload = apply_auto_verify(d, force=force)
        return f"skip evening notify (already sent) {path or pred_path(d)}"
    path, payload = apply_auto_verify(d, force=force)
    if payload is None:
        return f"予測ファイルなし: {pred_path(d)}"
    text = build_discord_verify_message(payload)
    if notify:
        from slot_analyzer.discord_notify import send_discord_message

        try:
            send_discord_message(text, channel="morning", username="setting_pred")
            if once_per_day:
                _mark_sent("evening", d)
        except Exception as exc:  # noqa: BLE001
            text += f"\n\n(Discord送信失敗: {exc})"
    return f"{path}\n\n{text}"


def maybe_run_from_watch(*, now: datetime | None = None) -> None:
    """ハイエナ監視ループから呼ぶ。朝は起動時、夜は22時以降に1回ずつ。"""
    now = now or datetime.now()
    today = now.date()
    try:
        if not _already_sent("morning", today):
            print(run_morning(business_date=today, notify=True), flush=True)
            # 台別ランキングも朝に出す（本命）
            try:
                from slot_analyzer.setting_dai_pred import (
                    format_discord_picks,
                    save_day_prediction,
                )
                from slot_analyzer.discord_notify import send_discord_message

                save_day_prediction(
                    today,
                    shops=(
                        "super_dome_shinhorikawa",
                        "entertainment_omega_teramachi",
                    ),
                    top_n=10,
                )
                for shop_key, uname in (
                    ("super_dome_shinhorikawa", "setting_dai"),
                    ("entertainment_omega_teramachi", "setting_dai_omega"),
                ):
                    msg = format_discord_picks(
                        today,
                        shop_key=shop_key,
                        top_n=10,
                        min_confidence="high",
                        max_morning_picks=3,
                    )
                    send_discord_message(msg, channel="morning", username=uname)
                    print(msg, flush=True)
            except Exception as dai_exc:  # noqa: BLE001
                print(f"[setting_dai] morning failed: {dai_exc}", flush=True)
        if now.hour >= 22 and not _already_sent("evening", today):
            print(run_evening(business_date=today, notify=True), flush=True)
            try:
                from slot_analyzer.setting_dai_pred import verify_day

                verify_day(today, force=False)
            except Exception as dai_exc:  # noqa: BLE001
                print(f"[setting_dai] evening verify failed: {dai_exc}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[setting_pred] auto failed: {exc}", flush=True)


def run_backtest(
    *,
    start: date,
    end: date,
    notify: bool = False,
) -> str:
    """start〜end の各日を「前日までのデータだけ」で予測→当日結果で採点。"""
    lines: list[str] = [
        f"# 設定予測バックテスト {start.isoformat()}〜{end.isoformat()}",
        "（各日は前日以前のデータのみ使用）",
        "",
    ]
    d = start
    while d <= end:
        apply_auto_draft(d, force=True)
        path, payload = apply_auto_verify(d, force=True)
        if payload is None:
            lines.append(f"## {d.isoformat()} データなし")
            d += timedelta(days=1)
            continue
        names = {k: s.name for k, s in load_config().shops.items()}
        lines.append(f"## {d.isoformat()} ({WEEKDAY_JP[d.weekday()]})")
        lines.append(f"実戦推奨: {'YES' if payload.get('play_day') else 'NO'}")
        for shop_key, shop in (payload.get("shops") or {}).items():
            name = names.get(shop_key, shop_key)
            ver = shop.get("verification") or {}
            lines.append(
                f"- [{shop.get('role')}] {name}: "
                f"信頼{shop.get('confidence')}/{shop.get('action')} "
                f"→ {ver.get('grade')} ({ver.get('notes') or ''})"
            )
            hyp = (shop.get("hypothesis") or "")[:60]
            if hyp:
                lines.append(f"  仮説: {hyp}")
        lines.append("")
        d += timedelta(days=1)

    paths = [
        p
        for p in iter_day_files()
        if start.isoformat() <= p.stem <= end.isoformat()
    ]
    names = {k: s.name for k, s in load_config().shops.items()}
    lines.append(format_summary(summarize(paths), shop_names=names).rstrip())
    text = "\n".join(lines) + "\n"
    out = PROJECT_ROOT / "data" / "reports" / f"setting_pred_backtest_{start}_{end}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    if notify:
        from slot_analyzer.discord_notify import send_discord_message

        # Discordは要約だけ
        summary_only = format_summary(summarize(paths), shop_names=names)
        send_discord_message(
            f"【設定予測バックテスト】{start}〜{end}\n\n{summary_only}",
            channel="morning",
            username="setting_pred",
        )
    return f"{out}\n\n{text}"
