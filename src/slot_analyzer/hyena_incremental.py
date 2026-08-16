"""一覧スナップショットに基づく詳細取得の間引き + 停止台（空台候補）検知."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from slot_analyzer.config import CONFIG_DIR

STATE_DIR = CONFIG_DIR.parent / "data" / "hyena" / "state"

# 一覧の推定総Gがこれ以上動いたら詳細を取り直す
LIST_G_CHANGE_MIN = 15
# 変化がなくてもこの分で強制再取得（古すぎ防止）
CACHE_MAX_AGE_MINUTES = 25
# 候補帯（前回詳細の最終G）は短めに再取得
HOT_FINAL_G_MIN = 80
HOT_MAX_AGE_MINUTES = 3
# 1ポーリングあたりの詳細ライブ取得上限（超過はキャッシュで判定し次周へ）
DETAIL_LIVE_CAP = 12
# ライブ取得の優先度（小さいほど先）
LIVE_REASON_PRIORITY = {
    "no_cache": 0,
    "list_g_changed": 1,
    "hot_band": 2,
    "stale": 3,
    "full": 4,
}
# 停止台三段階: 即(条件OK向け最短) / 早め(トイレ含む) / 長め(空の可能性高め)
IDLE_INSTANT_MINUTES = 0.5  # 30秒（一覧G不动）
IDLE_EARLY_MINUTES = 3
IDLE_STRONG_MINUTES = 10
# 後方互換エイリアス
IDLE_STABLE_MINUTES = IDLE_EARLY_MINUTES
# 接近アラート: 最終Gがあと何Gで条件に入るか（高%は watch 側でさらに広い窓）
APPROACH_WINDOW_G = 100
APPROACH_WINDOW_WIDE_G = 180
# 熱い台があるときの目標周期（秒）
HOT_POLL_TARGET_SECONDS = 20
# 通常ポーリングの既定目標（秒）— watch 側 interval 既定と揃える
DEFAULT_POLL_TARGET_SECONDS = 30


def _snap_path(shop_key: str, business_date: date) -> Path:
    return STATE_DIR / f"list_snap_{shop_key}_{business_date.isoformat()}.json"


def load_list_snapshot(shop_key: str, business_date: date) -> dict[str, Any]:
    path = _snap_path(shop_key, business_date)
    if not path.exists():
        return {"dais": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"dais": {}}
    if not isinstance(payload, dict):
        return {"dais": {}}
    dais = payload.get("dais")
    if not isinstance(dais, dict):
        payload["dais"] = {}
    return payload


def save_list_snapshot(
    shop_key: str,
    business_date: date,
    *,
    dais: dict[str, dict[str, Any]],
) -> None:
    path = _snap_path(shop_key, business_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "shop_key": shop_key,
        "business_date": business_date.isoformat(),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "dais": dais,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


@dataclass(frozen=True)
class DaiListView:
    cd_dai: str
    machine_name: str
    estimated_total_g: int | None
    machine_key: str | None = None


@dataclass(frozen=True)
class FetchPlan:
    live_dai: list[str]
    reuse_dai: list[str]
    idle_candidates: list[DaiListView]
    reasons: dict[str, str]
    idle_instant: list[DaiListView] = field(default_factory=list)
    idle_early: list[DaiListView] = field(default_factory=list)
    idle_strong: list[DaiListView] = field(default_factory=list)
    deferred_live: int = 0


def apply_detail_live_cap(
    live_dai: list[str],
    reuse_dai: list[str],
    reasons: dict[str, str],
    *,
    cached_dai: set[str],
    cap: int = DETAIL_LIVE_CAP,
) -> tuple[list[str], list[str], dict[str, str], int]:
    """ライブ詳細を cap 台に制限。超過はキャッシュ再利用（なければ次周待ち）."""
    if cap <= 0 or len(live_dai) <= cap:
        return live_dai, reuse_dai, reasons, 0

    def sort_key(dai: str) -> tuple[int, int, str]:
        reason = reasons.get(dai, "")
        base = (
            reason.split(":", 1)[-1]
            if reason.startswith("deferred_cap:")
            else reason
        )
        # キャッシュなしを最優先で取る
        no_cache_first = 0 if dai not in cached_dai else 1
        return (no_cache_first, LIVE_REASON_PRIORITY.get(base, 9), dai)

    ordered = sorted(live_dai, key=sort_key)
    keep = ordered[:cap]
    defer = ordered[cap:]
    new_reasons = dict(reasons)
    new_reuse = list(reuse_dai)
    for dai in defer:
        orig = reasons.get(dai, "live")
        new_reasons[dai] = f"deferred_cap:{orig}"
        if dai in cached_dai:
            new_reuse.append(dai)
    return keep, new_reuse, new_reasons, len(defer)


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def plan_detail_fetches(
    views: list[DaiListView],
    *,
    snapshot: dict[str, Any],
    cached_final_game: dict[str, int | None],
    now: datetime | None = None,
    list_g_change_min: int = LIST_G_CHANGE_MIN,
    cache_max_age_minutes: int = CACHE_MAX_AGE_MINUTES,
    hot_final_g_min: int = HOT_FINAL_G_MIN,
    hot_max_age_minutes: int = HOT_MAX_AGE_MINUTES,
    idle_stable_minutes: int | None = None,
    idle_instant_minutes: float = IDLE_INSTANT_MINUTES,
    idle_early_minutes: float = IDLE_EARLY_MINUTES,
    idle_strong_minutes: float = IDLE_STRONG_MINUTES,
) -> FetchPlan:
    """一覧ビューと前回スナップから、ライブ取得 / 再利用 / 停止候補を決める."""
    now = now or datetime.now()
    early_min = idle_stable_minutes if idle_stable_minutes is not None else idle_early_minutes
    instant_min = min(idle_instant_minutes, early_min)
    strong_min = max(idle_strong_minutes, early_min)
    prev_dais: dict[str, Any] = snapshot.get("dais") or {}
    live: list[str] = []
    reuse: list[str] = []
    idle_instant: list[DaiListView] = []
    idle_early: list[DaiListView] = []
    idle_strong: list[DaiListView] = []
    reasons: dict[str, str] = {}

    for view in views:
        dai = str(view.cd_dai)
        prev = prev_dais.get(dai) if isinstance(prev_dais.get(dai), dict) else {}
        prev_g = _as_int(prev.get("estimated_total_g"))
        curr_g = view.estimated_total_g
        last_fetch_raw = prev.get("last_detail_at")
        last_fetch: datetime | None = None
        if last_fetch_raw:
            try:
                last_fetch = datetime.fromisoformat(str(last_fetch_raw))
            except ValueError:
                last_fetch = None
        age_min = (
            (now - last_fetch).total_seconds() / 60.0 if last_fetch is not None else None
        )
        fg = cached_final_game.get(dai)
        hot = fg is not None and fg >= hot_final_g_min

        changed = False
        if prev_g is None and curr_g is not None and last_fetch is None:
            changed = True  # 初見
        elif prev_g is not None and curr_g is not None:
            changed = abs(curr_g - prev_g) >= list_g_change_min
        elif prev_g != curr_g:
            changed = True

        stable_since_raw = prev.get("stable_since")
        stable_since: datetime | None = None
        if stable_since_raw:
            try:
                stable_since = datetime.fromisoformat(str(stable_since_raw))
            except ValueError:
                stable_since = None
        if not changed and stable_since is not None:
            stable_min = (now - stable_since).total_seconds() / 60.0
            if stable_min >= strong_min:
                idle_strong.append(view)
            elif stable_min >= early_min:
                idle_early.append(view)
            elif stable_min >= instant_min:
                idle_instant.append(view)

        if last_fetch is None:
            reason = "no_cache"
        elif changed:
            reason = "list_g_changed"
        elif age_min is None or age_min >= cache_max_age_minutes:
            reason = "stale"
        elif hot and (age_min is None or age_min >= hot_max_age_minutes):
            reason = "hot_band"
        else:
            reason = "reuse"

        if reason == "reuse":
            reuse.append(dai)
        else:
            live.append(dai)
        reasons[dai] = reason

    # idle_candidates = 全段階（後方互換）
    idle_all = [*idle_instant, *idle_early, *idle_strong]
    return FetchPlan(
        live_dai=live,
        reuse_dai=reuse,
        idle_candidates=idle_all,
        reasons=reasons,
        idle_instant=idle_instant,
        idle_early=idle_early,
        idle_strong=idle_strong,
    )


def update_snapshot_after_poll(
    snapshot: dict[str, Any],
    views: list[DaiListView],
    *,
    fetched_live: set[str],
    now: datetime | None = None,
    list_g_change_min: int = LIST_G_CHANGE_MIN,
) -> dict[str, dict[str, Any]]:
    """ポーリング後の一覧スナップを更新して返す（dais dict）."""
    now = now or datetime.now()
    prev_dais: dict[str, Any] = dict(snapshot.get("dais") or {})
    out: dict[str, dict[str, Any]] = {}
    for view in views:
        dai = str(view.cd_dai)
        prev = prev_dais.get(dai) if isinstance(prev_dais.get(dai), dict) else {}
        prev_g = _as_int(prev.get("estimated_total_g"))
        curr_g = view.estimated_total_g
        changed = False
        if prev_g is None and curr_g is not None and not prev.get("last_detail_at"):
            changed = True
        elif prev_g is not None and curr_g is not None:
            changed = abs(curr_g - prev_g) >= list_g_change_min
        elif prev_g != curr_g:
            changed = True

        stable_since = prev.get("stable_since")
        if changed or not stable_since:
            stable_since = now.isoformat(timespec="seconds")
        entry = {
            "estimated_total_g": curr_g,
            "machine_name": view.machine_name,
            "machine_key": view.machine_key,
            "stable_since": stable_since,
            "last_detail_at": prev.get("last_detail_at"),
            "last_seen_at": now.isoformat(timespec="seconds"),
        }
        if dai in fetched_live:
            entry["last_detail_at"] = now.isoformat(timespec="seconds")
        out[dai] = entry
    return out


def format_idle_message(
    shop_name: str,
    candidates: list[DaiListView],
    *,
    business_date: str | None = None,
    stable_minutes: int = IDLE_EARLY_MINUTES,
    tier: str = "early",
    hyena_by_dai: dict[str, Any] | None = None,
) -> str:
    """空台候補のうちハイエナ可だけを通知する."""
    hyena_by_dai = hyena_by_dai or {}
    if tier == "instant":
        title = f"**{shop_name}** 座れる？ 厚い条件・G停止"
        note = f"108%以上（S/Aは104%〜） / 一覧Gが約{stable_minutes}分停止（最短）"
    elif tier == "strong":
        title = f"**{shop_name}** 厚い条件・空き · 長め停止"
        note = f"108%以上（S/Aは104%〜） / 一覧Gが約{stable_minutes}分以上停止"
    else:
        title = f"**{shop_name}** 厚い条件・空き · 早め"
        note = f"108%以上（S/Aは104%〜） / 一覧Gが約{stable_minutes}分以上停止"

    hyena_rows = [v for v in candidates if str(v.cd_dai) in hyena_by_dai]
    lines = [title, note]
    if business_date:
        lines.append(f"日付: `{business_date}`")
    lines.append("")
    lines.append("※ネット停止＝空席とは限らない")
    lines.append("※前を通って空なら確定。人がいたら無視")
    lines.append("")

    if not hyena_rows:
        lines.append("（ハイエナ可の空きなし）")
        return "\n".join(lines)

    for view in hyena_rows[:15]:
        list_g = view.estimated_total_g
        mk = view.machine_key or "?"
        hit = hyena_by_dai.get(str(view.cd_dai))
        pri = getattr(hit, "priority", "?") if hit is not None else "?"
        label = ""
        g_header = ""
        detail_parts: list[str] = []
        if hit is not None:
            label = getattr(hit, "label", "") or getattr(hit, "rule_id", "")
            fg = getattr(hit, "final_game", None)
            if fg is not None:
                g_header = f" · **現在G {fg}**"
            tg = getattr(hit, "total_g", None)
            if tg is not None:
                detail_parts.append(f"累計G {tg}")
        if list_g is not None:
            detail_parts.append(f"一覧~{list_g}")
        elif not detail_parts:
            detail_parts.append("G不明")
        name = (view.machine_name or "")[:16]
        lines.append(f"- 台{view.cd_dai} {name}{g_header}")
        lines.append(f"  → [{pri}] {label}")
        if detail_parts:
            lines.append(f"  {' / '.join(detail_parts)}")
    if len(hyena_rows) > 15:
        lines.append(f"- …他{len(hyena_rows) - 15}台")
    return "\n".join(lines)


def _idle_stamp_keys(tier: str) -> tuple[str, ...]:
    if tier == "instant":
        return ("last_idle_instant_notify_at",)
    if tier == "strong":
        return ("last_idle_strong_notify_at",)
    # early: 新キー + 旧キー互換
    return ("last_idle_early_notify_at", "last_idle_notify_at")


def idle_notify_cooldown_ok(
    snapshot: dict[str, Any],
    dai: str,
    *,
    now: datetime | None = None,
    cooldown_minutes: int = 30,
    tier: str = "early",
) -> bool:
    now = now or datetime.now()
    prev = (snapshot.get("dais") or {}).get(dai)
    if not isinstance(prev, dict):
        return True
    last: datetime | None = None
    for key in _idle_stamp_keys(tier):
        raw = prev.get(key)
        if not raw:
            continue
        try:
            stamp = datetime.fromisoformat(str(raw))
        except ValueError:
            continue
        if last is None or stamp > last:
            last = stamp
    if last is None:
        return True
    return now - last >= timedelta(minutes=cooldown_minutes)


def mark_idle_notified(
    dais: dict[str, dict[str, Any]],
    notified: list[str],
    *,
    now: datetime | None = None,
    tier: str = "early",
) -> dict[str, dict[str, Any]]:
    now = now or datetime.now()
    stamp = now.isoformat(timespec="seconds")
    out = {k: dict(v) for k, v in dais.items()}
    primary = _idle_stamp_keys(tier)[0]
    for dai in notified:
        if dai in out:
            out[dai][primary] = stamp
            if tier == "early":
                out[dai]["last_idle_notify_at"] = stamp
    return out


def preserve_idle_notify_stamps(
    prev_entry: dict[str, Any],
    entry: dict[str, Any],
) -> dict[str, Any]:
    """スナップ更新時に idle 通知印を引き継ぐ."""
    for key in (
        "last_idle_notify_at",
        "last_idle_instant_notify_at",
        "last_idle_early_notify_at",
        "last_idle_strong_notify_at",
        "last_approach_notify_at",
    ):
        if prev_entry.get(key):
            entry[key] = prev_entry[key]
    return entry


def format_approach_message(
    shop_name: str,
    hits: list[Any],
    *,
    business_date: str | None = None,
    window_g: int = APPROACH_WINDOW_G,
) -> str:
    """稼働中でも天井手前を知らせる接近アラート."""
    lines = [
        f"**{shop_name}** 接近・厚い台・稼働中",
        f"機械割108%以上（S/Aは104%〜） / あと約{window_g}G以内（移動用）",
    ]
    if business_date:
        lines.append(f"日付: `{business_date}`")
    lines.append("")
    lines.append("※店に行けるとき用。空いたら「座れる？」通知を優先")
    lines.append("")
    for hit in hits[:12]:
        dai = getattr(hit, "cd_dai", "?")
        name = str(getattr(hit, "machine_name", "") or "")[:16]
        label = getattr(hit, "label", "") or getattr(hit, "rule_id", "")
        fg = getattr(hit, "final_game", None)
        tg = getattr(hit, "total_g", None)
        g_header = f" · **現在G {fg}**" if fg is not None else " · 現在G不明"
        detail = f"累計G {tg}" if tg is not None else ""
        lines.append(f"- 台{dai} {name}{g_header}")
        lines.append(f"  → {label}" + (f" · {detail}" if detail else ""))
    if len(hits) > 12:
        lines.append(f"- …他{len(hits) - 12}台")
    return "\n".join(lines)
