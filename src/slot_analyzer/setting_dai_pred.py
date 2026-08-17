"""台別の高設定予測・検証。

目標は「その店で、その朝 Discord に出した本命台が翌日当たったか」。
研究用に重みを掛け直した精度は補助。本番の得点ではない。

店の見送り判定ではなく、各台の「今日高設定になりやすさ」を順位付けする。
予測は営業日前日までのデータのみ使用（リークなし）。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from slot_analyzer.config import PROJECT_ROOT, load_config

CSV_DIR = PROJECT_ROOT / "data" / "csv"
PRED_DIR = PROJECT_ROOT / "data" / "setting_dai_preds"
WEIGHTS_PATH = PROJECT_ROOT / "config" / "setting_dai_weights.yaml"
SHOP_WEIGHTS_DIR = PROJECT_ROOT / "config" / "setting_dai_weights_shops"
EVAL_METRICS_PATH = PROJECT_ROOT / "config" / "setting_eval_metrics.yaml"
WEEKDAY_JP = ("月", "火", "水", "木", "金", "土", "日")

DEFAULT_SHOPS = (
    "super_dome_shinhorikawa",
    "entertainment_omega_teramachi",
    "amuse_kawaramachi_marutamachi",
)

# 高設定ラベル:
# 固定 score>=70 は機種で意味が壊れる（バイオは過半が70超、一部機種はほぼ0）
# → 機種ごとの過去スコア上位帯（分位点）で定義
HIGH_SCORE = 70.0  # サンプル不足時のフォールバック
HIGH_QUANTILE = 0.85  # 機種内およそ上位15%
HIGH_QUANTILE_MIN_SAMPLES = 25
# 直近priorの半減期（日）
PRIOR_HALF_LIFE_DAYS = 7.0
# topに出す最低スコア
MIN_PRED_SCORE = 42.0
# 構造シグナル必須（据え置き単独を落とす）
REQUIRE_STRUCTURAL_REASON = True
_STRUCT_REASON_MARKERS = ("島厚", "台歴厚", "機種厚")
# スコア分布が潰れているとみなす「最高点の占有率」
COLLAPSE_TOP_RATE = 0.30
COLLAPSE_MIN_UNIQUE = 4
# 朝 Discord に出す本命の上限（凍結対象）
MAX_MORNING_PICKS = 3


@dataclass(frozen=True)
class HighLabelConfig:
    """機種別の高設定ラベル定義。

    理論値が一点に寄る機種は setting_score の代わりに
    setting_rank_pct / estimated_setting を使う。
    """

    thresholds: dict[str, float]
    signals: dict[str, str] = field(default_factory=dict)

    @property
    def fallback(self) -> float:
        return float(self.thresholds.get("_fallback", HIGH_SCORE))


@dataclass(frozen=True)
class ScoreWeights:
    """予測スコアの加点重み（実験・採用用）。"""

    tail_mult: float = 0.5
    tail_min: float = -4.0
    tail_max: float = 8.0
    island_mult: float = 1.4
    island_min: float = -8.0
    island_max: float = 22.0
    machine_mult: float = 1.2
    machine_min: float = -6.0
    machine_max: float = 18.0
    dai_mult: float = 1.3
    dai_min: float = -8.0
    dai_max: float = 20.0
    prev_score_mult: float = 0.10
    prev_high_bonus: float = 3.0
    prev_diff_ge_2000: float = -8.0
    prev_diff_ge_1000: float = -3.0
    calendar_event_boost: float = 3.0
    ptown_boost_scale: float = 1.0
    reason_tail_lift: float = 0.08
    reason_island_lift: float = 0.06
    reason_machine_lift: float = 0.06
    reason_dai_lift: float = 0.08
    # 設定判別力が低い機種の「機種厚」寄与を縮小する係数（1=従来どおり）
    # 実効スケール = floor + (1-floor)*identifiability 。この値が 0 なら無効。
    identifiability_machine_trust: float = 0.0
    identifiability_scale_floor: float = 0.25


def default_score_weights() -> ScoreWeights:
    return ScoreWeights()


def shop_weights_path(shop_key: str) -> Path:
    return SHOP_WEIGHTS_DIR / f"{shop_key}.yaml"


def resolve_weights_path(shop_key: str | None = None) -> Path:
    """店専用ファイルがあればそれ。なければ共有デフォルト。"""
    if shop_key:
        shop_path = shop_weights_path(shop_key)
        if shop_path.exists():
            return shop_path
    return WEIGHTS_PATH


def load_score_weights(
    path: Path | None = None,
    *,
    shop_key: str | None = None,
) -> ScoreWeights:
    p = path or resolve_weights_path(shop_key)
    base = default_score_weights()
    if not p.exists():
        return base
    with p.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        return base
    fields = {f.name for f in ScoreWeights.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    kwargs = {k: float(v) for k, v in raw.items() if k in fields and k != "_doc"}
    return replace(base, **kwargs)


def save_score_weights(
    weights: ScoreWeights,
    path: Path | None = None,
    *,
    shop_key: str | None = None,
) -> Path:
    if path is None and shop_key:
        p = shop_weights_path(shop_key)
    else:
        p = path or WEIGHTS_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = "台別予測スコア重み。setting_improve causal が改善時に更新する。"
    if shop_key:
        doc = f"店専用の台別予測スコア重み（{shop_key}）。他店と共有しない。"
    payload = {"_doc": doc, **asdict(weights)}
    with p.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
    return p


@dataclass(frozen=True)
class EvalMetricConfig:
    """当たり判定・精度指標の定義（重みとは別。自動修正の対象）。"""

    high_quantile: float = HIGH_QUANTILE
    collapse_top_rate: float = COLLAPSE_TOP_RATE
    min_samples: int = HIGH_QUANTILE_MIN_SAMPLES
    # 閾値が作れなかった機種を精度判定から外す（無視= hit None）
    exclude_collapsed_machines: bool = False
    # 改善判定の主指標: lift | precision
    primary_objective: str = "lift"
    # 店の base_high_rate がこれを超えたら「うますぎ」側
    suspicious_base_rate: float = 0.35
    # 健全な base_high_rate の目安帯
    healthy_base_lo: float = 0.08
    healthy_base_hi: float = 0.28
    # 理論設定差（判別力）が低い機種をラベル閾値から外す／縮小する
    use_identifiability: bool = False
    identifiability_min: float = 0.22


def default_eval_metrics() -> EvalMetricConfig:
    return EvalMetricConfig()


def load_eval_metrics(path: Path | None = None) -> EvalMetricConfig:
    p = path or EVAL_METRICS_PATH
    base = default_eval_metrics()
    if not p.exists():
        return base
    with p.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        return base
    fields = {f.name for f in EvalMetricConfig.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    kwargs: dict[str, Any] = {}
    for k, v in raw.items():
        if k not in fields or k == "_doc":
            continue
        if k in {"exclude_collapsed_machines", "use_identifiability"}:
            kwargs[k] = bool(v)
        elif k in {"primary_objective"}:
            kwargs[k] = str(v)
        elif k in {"min_samples"}:
            kwargs[k] = int(v)
        else:
            kwargs[k] = float(v)
    return replace(base, **kwargs)


def save_eval_metrics(cfg: EvalMetricConfig, path: Path | None = None) -> Path:
    p = path or EVAL_METRICS_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "_doc": (
            "当たり判定・評価指標。research の指標仮説が"
            "探索+ホールドアウト通過で自動更新する。"
        ),
        **asdict(cfg),
    }
    with p.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
    return p


@dataclass(frozen=True)
class DaiPick:
    shop_key: str
    dai: str
    machine: str
    rank: int
    pred_score: float
    reasons: tuple[str, ...]
    features: dict[str, Any]


def _enriched_path(shop_key: str) -> Path:
    return CSV_DIR / f"{shop_key}_ptown_machine_daily_enriched.csv"


def load_enriched(shop_key: str) -> pd.DataFrame:
    path = _enriched_path(shop_key)
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, low_memory=False)
    if "date" not in df.columns or "cd_dai" not in df.columns:
        return pd.DataFrame()
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df["cd_dai"] = df["cd_dai"].astype(str).str.zfill(4)
    if "cd_kisyu" in df.columns:
        df["cd_kisyu"] = df["cd_kisyu"].astype(str)
    for col in ("setting_score", "diff_coins", "estimated_setting", "toku_ratio"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "dai_tail" in df.columns:
        df["dai_tail"] = (
            pd.to_numeric(df["dai_tail"], errors="coerce").fillna(-1).astype(int).astype(str)
        )
        df.loc[df["dai_tail"] == "-1", "dai_tail"] = ""
    if "high_setting_score" in df.columns:
        df["high_setting_score"] = pd.to_numeric(df["high_setting_score"], errors="coerce").fillna(0)
    else:
        df["high_setting_score"] = 0
    # 仮。正式な is_high は apply_machine_is_high で機種別閾値を当てる
    df["is_high"] = df["setting_score"] >= HIGH_SCORE
    from slot_analyzer.hyena_reset import annotate_reset_columns

    return annotate_reset_columns(df)


def _series_collapsed(
    values: pd.Series,
    *,
    max_top_rate: float = COLLAPSE_TOP_RATE,
    min_unique: int = COLLAPSE_MIN_UNIQUE,
) -> bool:
    s = pd.to_numeric(values, errors="coerce").dropna()
    if len(s) < 5:
        return True
    if int(s.nunique()) < min_unique:
        return True
    top_rate = float((s >= float(s.max())).mean())
    return top_rate > max_top_rate


def resolve_label_signal(group: pd.DataFrame) -> tuple[str, pd.Series]:
    """機種グループのラベル用連続信号を選ぶ。

    優先順:
    1. setting_score（潰れていなければ）
    2. setting_rank_pct（理論値が一点でも日内相対で分かれる）
    3. estimated_setting
    4. 諦めて setting_score
    """
    index = group.index
    score = pd.to_numeric(group.get("setting_score"), errors="coerce")
    if score is None:
        score = pd.Series(float("nan"), index=index)
    else:
        score = score.reindex(index)

    if not _series_collapsed(score):
        return "setting_score", score

    if "setting_rank_pct" in group.columns:
        rank = pd.to_numeric(group["setting_rank_pct"], errors="coerce").reindex(index)
        if int(rank.notna().sum()) >= 10 and not _series_collapsed(rank):
            return "setting_rank_pct", rank

    if "estimated_setting" in group.columns:
        est = pd.to_numeric(group["estimated_setting"], errors="coerce").reindex(index)
        if int(est.dropna().nunique()) >= COLLAPSE_MIN_UNIQUE and not _series_collapsed(
            est, min_unique=COLLAPSE_MIN_UNIQUE
        ):
            return "estimated_setting", est

    # rank が多少潰れても score 一点張りよりマシなら使う
    if "setting_rank_pct" in group.columns:
        rank = pd.to_numeric(group["setting_rank_pct"], errors="coerce").reindex(index)
        if int(rank.dropna().nunique()) >= 3:
            return "setting_rank_pct", rank

    return "setting_score", score


def _threshold_from_series(
    values: pd.Series,
    *,
    quantile: float,
    max_high_rate: float,
) -> float | None:
    s = pd.to_numeric(values, errors="coerce").dropna()
    if s.empty:
        return None
    if _series_collapsed(s, max_top_rate=max_high_rate):
        return None
    thr = float(s.quantile(quantile))
    rate = float((s >= thr).mean())
    top_val = float(s.max())
    while rate > max_high_rate:
        higher = s[s > thr]
        if higher.empty:
            thr = top_val
            break
        thr = float(higher.min())
        rate = float((s >= thr).mean())
    # それでも高設定率が壊れそうなら採用しない
    if float((s >= thr).mean()) > max_high_rate:
        return None
    return thr


def machine_high_label_config(
    hist: pd.DataFrame,
    *,
    quantile: float | None = None,
    min_samples: int | None = None,
    fallback: float = HIGH_SCORE,
    max_high_rate: float | None = None,
    eval_cfg: EvalMetricConfig | None = None,
) -> HighLabelConfig:
    """機種別の高設定ラベル設定（信号＋閾値）。"""
    from slot_analyzer.machine_master import load_machine_specs
    from slot_analyzer.setting_score import compute_setting_identifiability

    ev = eval_cfg or load_eval_metrics()
    q = float(ev.high_quantile if quantile is None else quantile)
    mins = int(ev.min_samples if min_samples is None else min_samples)
    max_rate = float(ev.collapse_top_rate if max_high_rate is None else max_high_rate)
    thresholds: dict[str, float] = {"_fallback": float(fallback)}
    signals: dict[str, str] = {}
    if hist.empty or "cd_kisyu" not in hist.columns:
        return HighLabelConfig(thresholds=thresholds, signals=signals)

    specs = load_machine_specs() if ev.use_identifiability else {}
    for kisyu, g in hist.groupby("cd_kisyu", dropna=False):
        key = str(kisyu)
        if ev.use_identifiability:
            ident = compute_setting_identifiability(specs.get(key))
            if ident.score < float(ev.identifiability_min):
                # 設定差が薄い機種は経験ラベルを作らない（島・機種厚の根拠から外す）
                continue
        signal_name, series = resolve_label_signal(g)
        valid = pd.to_numeric(series, errors="coerce").dropna()
        if len(valid) < mins:
            continue
        thr = _threshold_from_series(
            valid, quantile=q, max_high_rate=max_rate
        )
        if thr is None:
            continue
        thresholds[key] = float(thr)
        signals[key] = signal_name
    return HighLabelConfig(thresholds=thresholds, signals=signals)


def machine_high_thresholds(
    hist: pd.DataFrame,
    *,
    quantile: float = HIGH_QUANTILE,
    min_samples: int = HIGH_QUANTILE_MIN_SAMPLES,
    fallback: float = HIGH_SCORE,
    max_high_rate: float = 0.30,
) -> dict[str, float]:
    """機種ごとの高設定スコア閾値（過去分布の分位点）。

    互換API。中身は machine_high_label_config。
    理論値潰れ機種は setting_rank_pct 等へ自動フォールバックする。
    """
    return machine_high_label_config(
        hist,
        quantile=quantile,
        min_samples=min_samples,
        fallback=fallback,
        max_high_rate=max_high_rate,
    ).thresholds


def _label_value_for_row(
    row: pd.Series,
    *,
    signal: str,
) -> float:
    raw = row.get(signal, row.get("setting_score"))
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return float("nan")
    if val != val:  # NaN
        return float("nan")
    return val


def apply_machine_is_high(
    df: pd.DataFrame,
    thresholds: dict[str, float] | HighLabelConfig,
    *,
    signals: dict[str, str] | None = None,
) -> pd.DataFrame:
    """機種別閾値で is_high を付け直す。

    thresholds が dict だけの旧呼び出しでも動く。
    HighLabelConfig か signals を渡すと、機種ごとに別信号で判定する。
    """
    if df.empty:
        return df
    if isinstance(thresholds, HighLabelConfig):
        cfg = thresholds
    else:
        cfg = HighLabelConfig(thresholds=thresholds, signals=signals or {})

    out = df.copy()
    fb = cfg.fallback
    if "cd_kisyu" not in out.columns:
        scores = pd.to_numeric(out.get("setting_score"), errors="coerce")
        out["label_score"] = scores
        out["label_signal"] = "setting_score"
        out["high_threshold"] = fb
        out["is_high"] = scores.notna() & (scores >= fb)
        return out

    label_scores: list[float] = []
    label_signals: list[str] = []
    thr_vals: list[float] = []
    for _, row in out.iterrows():
        kisyu = str(row.get("cd_kisyu") or "")
        signal = cfg.signals.get(kisyu, "setting_score")
        thr = float(cfg.thresholds.get(kisyu, fb))
        val = _label_value_for_row(row, signal=signal)
        label_scores.append(val)
        label_signals.append(signal)
        thr_vals.append(thr)

    out["label_score"] = label_scores
    out["label_signal"] = label_signals
    out["high_threshold"] = thr_vals
    scores = pd.Series(label_scores, index=out.index, dtype=float)
    thr_series = pd.Series(thr_vals, index=out.index, dtype=float)
    out["is_high"] = scores.notna() & (scores >= thr_series)
    return out


def _is_event_day(shop_key: str, business_date: date) -> bool:
    shop = load_config().shops.get(shop_key)
    if not shop:
        return False
    day = business_date.day
    for marker in shop.event_days:
        if marker == day:
            return True
        if 0 <= marker <= 9 and day % 10 == marker:
            return True
    return False


_PTOWN_TYPE_BOOST = {
    "visitor": 8.0,
    "syuzai": 7.0,
    "award": 5.0,
    "other": 3.0,
}
_PTOWN_TYPE_JP = {
    "visitor": "来店",
    "syuzai": "取材",
    "award": "アワード",
    "other": "告知",
}


def load_ptown_visit_events(
    shop_key: str,
    business_date: date,
) -> list[dict[str, Any]]:
    """DBに保存済みのぱちタウン最新情報（当日分）."""
    try:
        from slot_analyzer.storage.sqlite_store import SqliteStore

        path = load_config().storage.sqlite_path
        if not Path(path).exists():
            return []
        return SqliteStore(Path(path)).list_ptown_visit_events(
            shop_key, business_date=business_date
        )
    except Exception:
        return []


def summarize_ptown_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    """当日のぱちタウン告知をブースト量・表示用にまとめる."""
    if not events:
        return {
            "active": False,
            "boost": 0.0,
            "reason": None,
            "summary": None,
            "event_type": None,
            "titles": (),
        }
    best_type = "other"
    best_boost = 0.0
    for ev in events:
        et = str(ev.get("event_type") or "other")
        boost = float(_PTOWN_TYPE_BOOST.get(et, 3.0))
        if boost >= best_boost:
            best_boost = boost
            best_type = et
    titles: list[str] = []
    for ev in events:
        title = str(ev.get("event_title") or "").strip()
        visitor = str(ev.get("visitor_name") or "").strip()
        label = visitor or title
        if label and label not in titles:
            titles.append(label)
    type_jp = _PTOWN_TYPE_JP.get(best_type, best_type)
    summary = f"{type_jp}: {' / '.join(titles[:2])}"
    return {
        "active": True,
        "boost": best_boost,
        "reason": type_jp,
        "summary": summary,
        "event_type": best_type,
        "titles": tuple(titles[:3]),
    }


def _history(df: pd.DataFrame, business_date: date) -> pd.DataFrame:
    if df.empty:
        return df
    return df[df["date"] < business_date].copy()


# 台詳細の取りこぼし率。取得失敗日は精度計測から外す（ゲート全体を止めない）
DAY_UNUSABLE_NO_DETAIL_RATE = 0.25
DAY_DEGRADED_NO_DETAIL_RATE = 0.10


def day_data_quality(
    df: pd.DataFrame,
    business_date: date,
    *,
    unusable_rate: float = DAY_UNUSABLE_NO_DETAIL_RATE,
    degraded_rate: float = DAY_DEGRADED_NO_DETAIL_RATE,
) -> dict[str, Any]:
    """その日の取得品質。ラベル定義の良し悪しとは分けて扱う。

    good: 精度計測に使える
    degraded: 詳細の取りこぼしが多い。計測から外す
    unusable: 当日データなし／ほぼ全滅（取得失敗）
    """
    if df is None or df.empty:
        return {"date": business_date.isoformat(), "quality": "unusable", "reason": "enrichedなし"}
    day = df[df["date"] == business_date]
    n = len(day)
    if n == 0:
        return {"date": business_date.isoformat(), "quality": "unusable", "reason": "当日データなし"}

    reason_col = day["setting_score_reason"] if "setting_score_reason" in day.columns else None
    conf_col = day["confidence"] if "confidence" in day.columns else None
    no_detail = 0
    for i in day.index:
        reason = str(reason_col.loc[i]) if reason_col is not None else ""
        conf = str(conf_col.loc[i]) if conf_col is not None else ""
        if reason == "no_detail" or conf == "none":
            no_detail += 1
    rate = no_detail / n

    if rate >= unusable_rate:
        quality, reason = "unusable", f"詳細取得失敗({no_detail}/{n})"
    elif rate >= degraded_rate:
        quality, reason = "degraded", f"詳細の取りこぼし({no_detail}/{n})"
    else:
        quality, reason = "good", ""
    return {
        "date": business_date.isoformat(),
        "quality": quality,
        "reason": reason,
        "n": n,
        "no_detail": no_detail,
        "no_detail_rate": round(rate, 4),
    }


def unusable_dates_in_range(
    shop_key: str,
    start: date,
    end: date,
) -> set[date]:
    """精度計測から外すべき日（取得失敗・取りこぼし過多）。"""
    df = load_enriched(shop_key)
    out: set[date] = set()
    d = start
    while d <= end:
        if day_data_quality(df, d).get("quality") != "good":
            out.add(d)
        d += timedelta(days=1)
    return out


def _latest_day(hist: pd.DataFrame) -> date | None:
    dates = sorted({d for d in hist["date"].dropna().tolist()})
    return dates[-1] if dates else None


def _recency_high_rate(
    hist: pd.DataFrame,
    group_col: str,
    business_date: date,
    *,
    half_life_days: float = PRIOR_HALF_LIFE_DAYS,
    min_weight: float = 3.0,
    min_count: int = 3,
    key_zfill: int | None = None,
) -> dict[str, float]:
    """グループ別の高設定率（直近ほど重い指数減衰）。"""
    if hist.empty or group_col not in hist.columns or "is_high" not in hist.columns:
        return {}
    h = hist.dropna(subset=[group_col, "date"]).copy()
    if h.empty:
        return {}
    age_days = h["date"].map(lambda d: max(0, (business_date - d).days))
    weight = (0.5 ** (age_days / float(half_life_days))).astype(float)
    h = h.assign(_w=weight, _high=h["is_high"].astype(float))
    out: dict[str, float] = {}
    for key, g in h.groupby(group_col, dropna=False):
        if len(g) < min_count:
            continue
        wsum = float(g["_w"].sum())
        if wsum < min_weight:
            continue
        rate = float((g["_high"] * g["_w"]).sum() / wsum)
        k = str(key)
        if key_zfill is not None:
            k = k.zfill(key_zfill)
        out[k] = rate
    return out


def _has_structural_reason(reasons: list[str] | tuple[str, ...]) -> bool:
    text = " ".join(reasons)
    return any(m in text for m in _STRUCT_REASON_MARKERS)


def _confidence_label(score: float, *, reasons: list[str]) -> str:
    struct_n = sum(1 for r in reasons if any(m in r for m in _STRUCT_REASON_MARKERS))
    if struct_n >= 2 and score >= 55:
        return "high"
    if struct_n >= 1 and score >= 48:
        return "medium"
    return "low"


def _clip(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def score_dai_contributions(
    *,
    dai: str,
    kisyu: str,
    island: str,
    tail: str,
    prev_score: float | None,
    prev_high: int,
    prev_diff: float | None,
    weekday: str,
    base_rate: float,
    tail_rate: dict[str, float],
    island_rate: dict[str, float],
    machine_rate: dict[str, float],
    dai_rate: dict[str, float],
    calendar_event: bool,
    ptown_info: dict[str, Any],
    weights: ScoreWeights,
    identifiability: float | None = None,
) -> tuple[float, dict[str, float], list[str]]:
    """1台の予測スコアと寄与内訳を返す。"""
    w = weights
    contrib: dict[str, float] = {
        "末尾": 0.0,
        "島厚": 0.0,
        "機種厚": 0.0,
        "台歴厚": 0.0,
        "前日補助": 0.0,
        "前日高設定ボーナス": 0.0,
        "前日差枚減点": 0.0,
        "イベント": 0.0,
    }
    reasons: list[str] = []

    tr = tail_rate.get(tail)
    if tr is not None:
        lift = (tr - base_rate) * 100
        pts = _clip(lift * w.tail_mult, w.tail_min, w.tail_max)
        contrib["末尾"] = pts
        if tr >= base_rate + w.reason_tail_lift:
            reasons.append(f"{weekday}末尾{tail}厚({tr:.0%})")

    ir = island_rate.get(island)
    if ir is not None:
        lift = (ir - base_rate) * 100
        pts = _clip(lift * w.island_mult, w.island_min, w.island_max)
        contrib["島厚"] = pts
        if ir >= base_rate + w.reason_island_lift:
            reasons.append(f"島厚({ir:.0%})")

    mr = machine_rate.get(kisyu)
    if mr is not None:
        lift = (mr - base_rate) * 100
        pts = _clip(lift * w.machine_mult, w.machine_min, w.machine_max)
        # 判別力を信頼度として機種厚のみ縮小（翌日の初当りそのものは加点しない）
        if (
            float(w.identifiability_machine_trust) > 0
            and identifiability is not None
        ):
            floor = float(w.identifiability_scale_floor)
            scale = floor + (1.0 - floor) * max(0.0, min(1.0, float(identifiability)))
            # trust=1 でフル適用、0 で無効。中間は線形。
            mix = float(w.identifiability_machine_trust)
            pts = pts * ((1.0 - mix) + mix * scale)
        contrib["機種厚"] = pts
        if mr >= base_rate + w.reason_machine_lift:
            reasons.append(f"機種厚({mr:.0%})")

    dr = dai_rate.get(dai)
    if dr is not None:
        lift = (dr - base_rate) * 100
        pts = _clip(lift * w.dai_mult, w.dai_min, w.dai_max)
        contrib["台歴厚"] = pts
        if dr >= base_rate + w.reason_dai_lift:
            reasons.append(f"台歴厚({dr:.0%})")

    if prev_score is not None and prev_score == prev_score:  # not NaN
        ps = float(prev_score)
        pts = ps * w.prev_score_mult
        contrib["前日補助"] = pts
        if ps >= 80:
            reasons.append(f"前日補助{ps:.0f}")
    if prev_high == 1:
        contrib["前日高設定ボーナス"] = float(w.prev_high_bonus)

    if prev_diff is not None and prev_diff == prev_diff:
        pdv = float(prev_diff)
        if pdv >= 2000:
            contrib["前日差枚減点"] = float(w.prev_diff_ge_2000)
            reasons.append("前日大勝減点")
        elif pdv >= 1000:
            contrib["前日差枚減点"] = float(w.prev_diff_ge_1000)

    if ptown_info.get("active"):
        contrib["イベント"] = float(ptown_info.get("boost") or 0) * w.ptown_boost_scale
        if ptown_info.get("reason"):
            reasons.append(str(ptown_info["reason"]))
    elif calendar_event:
        contrib["イベント"] = float(w.calendar_event_boost)
        reasons.append("イベント")

    score = float(sum(contrib.values()))
    if not reasons:
        reasons.append("総合点")
    return score, {k: round(v, 2) for k, v in contrib.items()}, reasons


def build_prior_context(
    shop_key: str,
    business_date: date,
    *,
    weights: ScoreWeights | None = None,
    eval_cfg: EvalMetricConfig | None = None,
) -> dict[str, Any] | None:
    """リークなしの事前統計。寄与分解・予測で共有する。"""
    _ = weights  # reserved for future prior params
    df = load_enriched(shop_key)
    hist = _history(df, business_date)
    if hist.empty:
        return None
    cfg = machine_high_label_config(hist, eval_cfg=eval_cfg)
    hist = apply_machine_is_high(hist, cfg)
    weekday = WEEKDAY_JP[business_date.weekday()]
    calendar_event = _is_event_day(shop_key, business_date)
    ptown_info = summarize_ptown_events(
        load_ptown_visit_events(shop_key, business_date)
    )
    ref = _latest_day(hist)
    if ref is None:
        return None

    if "weekday" not in hist.columns:
        hist = hist.copy()
        hist["weekday"] = hist["date"].map(lambda d: WEEKDAY_JP[d.weekday()])

    tail_wd = (
        hist[hist["weekday"] == weekday]
        .groupby("dai_tail")["is_high"]
        .agg(["mean", "count"])
        .reset_index()
    )
    tail_wd = tail_wd[tail_wd["count"] >= 8]
    tail_rate = {str(r.dai_tail): float(r["mean"]) for _, r in tail_wd.iterrows()}
    island_rate = _recency_high_rate(
        hist, "island_id", business_date, min_count=8, min_weight=4.0
    )
    machine_rate = _recency_high_rate(
        hist, "cd_kisyu", business_date, min_count=8, min_weight=4.0
    )
    dai_rate = _recency_high_rate(
        hist, "cd_dai", business_date, min_count=3, min_weight=2.5, key_zfill=4
    )
    age_days = hist["date"].map(lambda d: max(0, (business_date - d).days))
    ww = (0.5 ** (age_days / PRIOR_HALF_LIFE_DAYS)).astype(float)
    base_rate = (
        float((hist["is_high"].astype(float) * ww).sum() / ww.sum())
        if float(ww.sum()) > 0
        else 0.12
    )
    last = hist[hist["date"] == ref].copy()
    if last.empty:
        return None
    from slot_analyzer.setting_score import identifiability_by_cd_kisyu

    ident_map = {
        cd: float(v.score) for cd, v in identifiability_by_cd_kisyu().items()
    }
    return {
        "df": df,
        "hist": hist,
        "thresholds": cfg.thresholds,
        "label_config": cfg,
        "weekday": weekday,
        "calendar_event": calendar_event,
        "ptown_info": ptown_info,
        "event": bool(calendar_event or ptown_info["active"]),
        "ref": ref,
        "tail_rate": tail_rate,
        "island_rate": island_rate,
        "machine_rate": machine_rate,
        "dai_rate": dai_rate,
        "base_rate": base_rate,
        "last": last,
        "identifiability": ident_map,
    }


def predict_shop_dais(
    shop_key: str,
    business_date: date,
    *,
    top_n: int = 10,
    weights: ScoreWeights | None = None,
    eval_cfg: EvalMetricConfig | None = None,
) -> list[DaiPick]:
    """営業日前日までのデータで、当日の高設定候補台を順位付け。"""
    w = weights or load_score_weights(shop_key=shop_key)
    ctx = build_prior_context(shop_key, business_date, weights=w, eval_cfg=eval_cfg)
    if ctx is None:
        return []

    thresholds = ctx["thresholds"]
    last = ctx["last"]
    picks: list[tuple[float, DaiPick]] = []
    for _, row in last.iterrows():
        dai = str(row["cd_dai"]).zfill(4)
        machine = str(row.get("machine_name") or "")[:28]
        prev_score_raw = row.get("setting_score")
        prev_score = None if pd.isna(prev_score_raw) else float(prev_score_raw)
        kisyu = str(row.get("cd_kisyu") or "")
        thr = float(thresholds.get(kisyu, thresholds.get("_fallback", HIGH_SCORE)))
        prev_high = int(prev_score is not None and prev_score >= thr)
        prev_diff_raw = row.get("diff_coins")
        prev_diff = None if pd.isna(prev_diff_raw) else float(prev_diff_raw)
        tail = str(row.get("dai_tail") or "")
        island = str(row.get("island_id") or "")

        score, contrib, reasons = score_dai_contributions(
            dai=dai,
            kisyu=kisyu,
            island=island,
            tail=tail,
            prev_score=prev_score,
            prev_high=prev_high,
            prev_diff=prev_diff,
            weekday=ctx["weekday"],
            base_rate=ctx["base_rate"],
            tail_rate=ctx["tail_rate"],
            island_rate=ctx["island_rate"],
            machine_rate=ctx["machine_rate"],
            dai_rate=ctx["dai_rate"],
            calendar_event=ctx["calendar_event"],
            ptown_info=ctx["ptown_info"],
            weights=w,
            identifiability=(ctx.get("identifiability") or {}).get(kisyu),
        )
        conf = _confidence_label(score, reasons=reasons)
        pick = DaiPick(
            shop_key=shop_key,
            dai=dai,
            machine=machine,
            rank=0,
            pred_score=round(score, 1),
            reasons=tuple(reasons[:5]),
            features={
                "prev_score": None if prev_score is None else round(prev_score, 1),
                "prev_high": prev_high,
                "prev_diff": None if prev_diff is None else int(prev_diff),
                "dai_tail": tail,
                "ref_date": ctx["ref"].isoformat(),
                "event_day": ctx["event"],
                "calendar_event_day": ctx["calendar_event"],
                "ptown_event": bool(ctx["ptown_info"]["active"]),
                "ptown_event_type": ctx["ptown_info"].get("event_type"),
                "ptown_event_summary": ctx["ptown_info"].get("summary"),
                "confidence": conf,
                "high_threshold": round(thr, 1),
                "contributions": contrib,
                "cd_kisyu": kisyu,
                "island_id": island,
            },
        )
        picks.append((score, pick))

    picks.sort(key=lambda x: x[0], reverse=True)

    filtered: list[tuple[float, DaiPick]] = []
    for score, pick in picks:
        if score < MIN_PRED_SCORE:
            continue
        if REQUIRE_STRUCTURAL_REASON and not _has_structural_reason(pick.reasons):
            continue
        filtered.append((score, pick))

    out: list[DaiPick] = []
    for i, (_, pick) in enumerate(filtered[:top_n], start=1):
        out.append(
            DaiPick(
                shop_key=pick.shop_key,
                dai=pick.dai,
                machine=pick.machine,
                rank=i,
                pred_score=pick.pred_score,
                reasons=pick.reasons,
                features=pick.features,
            )
        )
    return out


def predict_all_scored(
    shop_key: str,
    business_date: date,
    *,
    weights: ScoreWeights | None = None,
) -> list[DaiPick]:
    """フィルタ前の全台スコア（取りこぼし比較用）。"""
    w = weights or load_score_weights(shop_key=shop_key)
    # top_n を大きくして実質全件。MIN/構造フィルタは predict 内にあるので
    # ここでは内部ロジックを再利用するため一時的に広い top を取る。
    # ただし filtered されるので、別経路で全件を返す。
    ctx = build_prior_context(shop_key, business_date, weights=w)
    if ctx is None:
        return []
    thresholds = ctx["thresholds"]
    last = ctx["last"]
    scored: list[tuple[float, DaiPick]] = []
    for _, row in last.iterrows():
        dai = str(row["cd_dai"]).zfill(4)
        machine = str(row.get("machine_name") or "")[:28]
        prev_score_raw = row.get("setting_score")
        prev_score = None if pd.isna(prev_score_raw) else float(prev_score_raw)
        kisyu = str(row.get("cd_kisyu") or "")
        thr = float(thresholds.get(kisyu, thresholds.get("_fallback", HIGH_SCORE)))
        prev_high = int(prev_score is not None and prev_score >= thr)
        prev_diff_raw = row.get("diff_coins")
        prev_diff = None if pd.isna(prev_diff_raw) else float(prev_diff_raw)
        tail = str(row.get("dai_tail") or "")
        island = str(row.get("island_id") or "")
        score, contrib, reasons = score_dai_contributions(
            dai=dai,
            kisyu=kisyu,
            island=island,
            tail=tail,
            prev_score=prev_score,
            prev_high=prev_high,
            prev_diff=prev_diff,
            weekday=ctx["weekday"],
            base_rate=ctx["base_rate"],
            tail_rate=ctx["tail_rate"],
            island_rate=ctx["island_rate"],
            machine_rate=ctx["machine_rate"],
            dai_rate=ctx["dai_rate"],
            calendar_event=ctx["calendar_event"],
            ptown_info=ctx["ptown_info"],
            weights=w,
            identifiability=(ctx.get("identifiability") or {}).get(kisyu),
        )
        scored.append(
            (
                score,
                DaiPick(
                    shop_key=shop_key,
                    dai=dai,
                    machine=machine,
                    rank=0,
                    pred_score=round(score, 1),
                    reasons=tuple(reasons[:5]),
                    features={
                        "prev_score": None if prev_score is None else round(prev_score, 1),
                        "prev_high": prev_high,
                        "prev_diff": None if prev_diff is None else int(prev_diff),
                        "dai_tail": tail,
                        "contributions": contrib,
                        "cd_kisyu": kisyu,
                        "island_id": island,
                        "high_threshold": round(thr, 1),
                        "confidence": _confidence_label(score, reasons=reasons),
                    },
                ),
            )
        )
    scored.sort(key=lambda x: x[0], reverse=True)
    out: list[DaiPick] = []
    for i, (_, pick) in enumerate(scored, start=1):
        out.append(
            DaiPick(
                shop_key=pick.shop_key,
                dai=pick.dai,
                machine=pick.machine,
                rank=i,
                pred_score=pick.pred_score,
                reasons=pick.reasons,
                features=pick.features,
            )
        )
    return out


def evaluate_range_metrics(
    *,
    start: date,
    end: date,
    shop_key: str,
    top_n: int = 5,
    weights: ScoreWeights | None = None,
    eval_cfg: EvalMetricConfig | None = None,
    skip_damaged_days: bool = True,
) -> dict[str, Any]:
    """ファイルを汚さず精度・リフトを計算（因果実験用）。"""
    w = weights or load_score_weights(shop_key=shop_key)
    ev = eval_cfg or load_eval_metrics()
    precs: list[float] = []
    hits_list: list[int] = []
    base_rates: list[float] = []
    days = 0
    skipped: list[str] = []
    quality_df = load_enriched(shop_key) if skip_damaged_days else None
    d = start
    while d <= end:
        if quality_df is not None:
            q = day_data_quality(quality_df, d)
            if q.get("quality") == "unusable" and q.get("reason") != "当日データなし":
                skipped.append(d.isoformat())
                d += timedelta(days=1)
                continue
            if q.get("quality") == "degraded":
                skipped.append(d.isoformat())
                d += timedelta(days=1)
                continue
        picks = predict_shop_dais(shop_key, d, top_n=top_n, weights=w, eval_cfg=ev)
        if not picks:
            d += timedelta(days=1)
            continue
        results = verify_picks(shop_key, d, picks, eval_cfg=ev)
        judged = [r for r in results if r.get("hit") is not None]
        hits = [r for r in judged if r.get("hit") is True]
        if judged:
            precs.append(len(hits) / len(judged))
            hits_list.append(len(hits))
            days += 1
        df = load_enriched(shop_key)
        hist = _history(df, d)
        label_cfg = machine_high_label_config(hist, eval_cfg=ev)
        day = apply_machine_is_high(df[df["date"] == d].copy(), label_cfg)
        if not day.empty and "is_high" in day.columns:
            scored = day[day["setting_score"].notna()] if "setting_score" in day.columns else day
            if ev.exclude_collapsed_machines and "cd_kisyu" in scored.columns:
                scored = scored[
                    scored["cd_kisyu"].map(lambda k: str(k) in label_cfg.thresholds)
                ]
            if not scored.empty:
                base_rates.append(float(scored["is_high"].mean()))
        d += timedelta(days=1)

    avg_prec = (sum(precs) / len(precs)) if precs else None
    avg_hits = (sum(hits_list) / len(hits_list)) if hits_list else None
    base = (sum(base_rates) / len(base_rates)) if base_rates else None
    lift = (avg_prec / base) if (avg_prec is not None and base and base > 0) else None
    return {
        "shop_key": shop_key,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "top_n": top_n,
        "days": days,
        "skipped_days": len(skipped),
        "skipped_dates": skipped[:10],
        "precision": avg_prec,
        "avg_hits": avg_hits,
        "base_high_rate": base,
        "lift": lift,
        "eval_primary": ev.primary_objective,
    }


def verify_picks(
    shop_key: str,
    business_date: date,
    picks: list[DaiPick],
    *,
    eval_cfg: EvalMetricConfig | None = None,
) -> list[dict[str, Any]]:
    ev = eval_cfg or load_eval_metrics()
    df = load_enriched(shop_key)
    hist = _history(df, business_date)
    cfg = machine_high_label_config(hist, eval_cfg=ev)
    day = apply_machine_is_high(df[df["date"] == business_date].copy(), cfg)
    results: list[dict[str, Any]] = []
    if day.empty:
        for p in picks:
            results.append(
                {
                    "dai": p.dai,
                    "rank": p.rank,
                    "hit": None,
                    "setting_score": None,
                    "diff_coins": None,
                    "high_threshold": None,
                    "note": "当日データなし",
                }
            )
        return results

    by_dai = {str(r.cd_dai).zfill(4): r for _, r in day.iterrows()}
    for p in picks:
        row = by_dai.get(p.dai)
        if row is None:
            results.append(
                {
                    "dai": p.dai,
                    "rank": p.rank,
                    "hit": False,
                    "setting_score": None,
                    "diff_coins": None,
                    "high_threshold": None,
                    "note": "台データなし",
                }
            )
            continue
        score = row.get("setting_score")
        diff = row.get("diff_coins")
        thr = row.get("high_threshold")
        reason = str(row.get("setting_score_reason") or "")
        conf = str(row.get("confidence") or "")
        kisyu = str(row.get("cd_kisyu") or "")
        if ev.exclude_collapsed_machines and kisyu not in cfg.thresholds:
            results.append(
                {
                    "dai": p.dai,
                    "rank": p.rank,
                    "hit": None,
                    "setting_score": None if pd.isna(score) else round(float(score), 1),
                    "diff_coins": None if pd.isna(diff) else int(diff),
                    "high_threshold": None if pd.isna(thr) else round(float(thr), 1),
                    "note": "潰れ機種のため採点対象外",
                }
            )
            continue
        # 低回転などで設定スコアを意図的に出していない台は採点対象外
        if pd.isna(score):
            ignore = reason in {"low_games", "no_data"} or conf in {"low", "none"}
            results.append(
                {
                    "dai": p.dai,
                    "rank": p.rank,
                    "hit": None if ignore else False,
                    "setting_score": None,
                    "diff_coins": None if pd.isna(diff) else int(diff),
                    "high_threshold": None if pd.isna(thr) else round(float(thr), 1),
                    "note": "低回転のため採点対象外" if ignore else "スコアなし",
                    "setting_score_reason": reason or None,
                }
            )
            continue
        high = bool(row.get("is_high"))
        results.append(
            {
                "dai": p.dai,
                "rank": p.rank,
                "hit": high,
                "setting_score": round(float(score), 1),
                "diff_coins": None if pd.isna(diff) else int(diff),
                "high_threshold": None if pd.isna(thr) else round(float(thr), 1),
                "note": "高設定寄り" if high else "未達",
            }
        )
    return results


def pred_path(business_date: date) -> Path:
    return PRED_DIR / f"{business_date.isoformat()}.yaml"


def _now_stamp() -> str:
    return datetime.now().replace(microsecond=0).isoformat(timespec="seconds")


def _conf_rank(conf: str) -> int:
    return {"high": 0, "medium": 1, "low": 2}.get(str(conf or "low"), 9)


def dai_picks_from_shop_payload(shop_key: str, shop: dict[str, Any]) -> list[DaiPick]:
    out: list[DaiPick] = []
    for p in shop.get("picks") or []:
        out.append(
            DaiPick(
                shop_key=shop_key,
                dai=str(p.get("dai") or "").zfill(4),
                machine=str(p.get("machine") or ""),
                rank=int(p.get("rank") or 0),
                pred_score=float(p.get("pred_score") or 0),
                reasons=tuple(p.get("reasons") or ()),
                features=dict(p.get("features") or {}),
            )
        )
    return [p for p in out if p.dai and p.dai != "0000"]


def picks_for_dais(
    shop_key: str,
    shop: dict[str, Any],
    dais: list[str],
) -> list[DaiPick]:
    by = {p.dai: p for p in dai_picks_from_shop_payload(shop_key, shop)}
    out: list[DaiPick] = []
    for i, dai in enumerate(dais, start=1):
        key = str(dai).zfill(4)
        if key in by:
            out.append(by[key])
            continue
        out.append(
            DaiPick(
                shop_key=shop_key,
                dai=key,
                machine="",
                rank=i,
                pred_score=0.0,
                reasons=(),
                features={},
            )
        )
    return out


def inferred_morning_dais(shop: dict[str, Any], *, max_n: int = MAX_MORNING_PICKS) -> list[str]:
    """本命記録が無い古い日: 信頼highの上位を代用。"""
    out: list[str] = []
    for p in shop.get("picks") or []:
        feats = p.get("features") or {}
        if _conf_rank(str(feats.get("confidence") or "low")) > 0:
            continue
        dai = str(p.get("dai") or "").zfill(4)
        if dai and dai != "0000" and dai not in out:
            out.append(dai)
        if len(out) >= max_n:
            break
    return out


def published_spec(shop: dict[str, Any]) -> dict[str, Any]:
    pub = shop.get("published")
    if isinstance(pub, dict):
        if pub.get("skipped"):
            return {"kind": "skipped", "dais": [], "source": pub.get("source")}
        dais = [str(x).zfill(4) for x in (pub.get("dais") or []) if x]
        kind = "inferred" if str(pub.get("source") or "").startswith("inferred") else "published"
        return {"kind": kind, "dais": dais, "source": pub.get("source")}
    inferred = inferred_morning_dais(shop)
    if inferred:
        return {"kind": "inferred", "dais": inferred, "source": "inferred_high"}
    return {"kind": "missing", "dais": [], "source": None}


def freeze_published(
    business_date: date,
    shop_key: str,
    *,
    dais: list[str] | None = None,
    skipped: bool | None = None,
    min_confidence: str = "high",
    max_morning_picks: int = MAX_MORNING_PICKS,
    overwrite: bool = False,
    source: str = "discord_morning",
    sit_plain: list[str] | None = None,
    sit_dropped: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """朝出した本命を YAML に固定する。再予測しても上書きしない。"""
    path = pred_path(business_date)
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        payload = yaml.safe_load(handle) or {}
    shops = payload.setdefault("shops", {})
    shop = shops.get(shop_key)
    if not isinstance(shop, dict):
        return None
    existing = shop.get("published")
    if isinstance(existing, dict) and not overwrite:
        return existing
    if dais is None:
        morning = filter_picks_by_confidence(
            dai_picks_from_shop_payload(shop_key, shop),
            min_confidence=min_confidence,
        )[:max_morning_picks]
        dais = [p.dai for p in morning]
    dais_n = [str(x).zfill(4) for x in dais if x]
    is_skip = bool(skipped) if skipped is not None else not dais_n
    shop["published"] = {
        "at": _now_stamp(),
        "source": source,
        "min_confidence": min_confidence,
        "max_morning_picks": max_morning_picks,
        "dais": [] if is_skip else dais_n,
        "skipped": is_skip,
        "picks": [
            {
                "rank": p.rank,
                "dai": p.dai,
                "machine": p.machine,
                "pred_score": p.pred_score,
                "reasons": list(p.reasons),
                "features": p.features,
            }
            for p in picks_for_dais(shop_key, shop, [] if is_skip else dais_n)
        ],
        "sit_plain": list(sit_plain or []),
        "sit_dropped": list(sit_dropped or []),
    }
    payload["updated_at"] = _now_stamp()
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
    return shop["published"]


def save_day_prediction(
    business_date: date,
    *,
    shops: tuple[str, ...] = DEFAULT_SHOPS,
    top_n: int = 10,
    merge: bool = True,
) -> Path:
    """台別予測を保存。

    merge=True（既定）なら既存ファイルの他店を残し、指定店だけ更新する。
    朝凍結した published は消さない（研究のやり直しで本命がすり替わらない）。
    """
    PRED_DIR.mkdir(parents=True, exist_ok=True)
    path = pred_path(business_date)
    payload: dict[str, Any]
    if merge and path.exists():
        with path.open(encoding="utf-8") as handle:
            payload = yaml.safe_load(handle) or {}
    else:
        payload = {}
    payload.setdefault("date", business_date.isoformat())
    payload["updated_at"] = _now_stamp()
    if "created_at" not in payload:
        payload["created_at"] = payload["updated_at"]
    payload["target"] = "dai_high_setting"
    payload["high_def"] = (
        f"per-machine score>=q{HIGH_QUANTILE:.2f} (fallback {HIGH_SCORE})"
    )
    payload.setdefault("shops", {})
    for shop_key in shops:
        existing = payload["shops"].get(shop_key) or {}
        if not isinstance(existing, dict):
            existing = {}
        picks = predict_shop_dais(shop_key, business_date, top_n=top_n)
        block: dict[str, Any] = {
            "picks": [
                {
                    "rank": p.rank,
                    "dai": p.dai,
                    "machine": p.machine,
                    "pred_score": p.pred_score,
                    "reasons": list(p.reasons),
                    "features": p.features,
                }
                for p in picks
            ],
            "verification": None,
        }
        if existing.get("published") is not None:
            block["published"] = existing["published"]
        if existing.get("published_verification") is not None:
            block["published_verification"] = existing["published_verification"]
        payload["shops"][shop_key] = block
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
    return path


def _write_pick_verification(
    shop_key: str,
    business_date: date,
    picks: list[DaiPick],
) -> dict[str, Any]:
    results = verify_picks(shop_key, business_date, picks)
    hits = [r for r in results if r.get("hit") is True]
    judged = [r for r in results if r.get("hit") is not None]
    return {
        "graded_at": _now_stamp(),
        "hits": len(hits),
        "judged": len(judged),
        "precision": (len(hits) / len(judged)) if judged else None,
        "results": results,
    }


def verify_day(
    business_date: date,
    *,
    force: bool = False,
    shop_keys: tuple[str, ...] | list[str] | None = None,
) -> Path | None:
    """当日データで採点する。

    verification = 保存 picks のやり直し（研究用）。
    published_verification = 朝出した本命だけの答え合わせ（目標）。
    """
    path = pred_path(business_date)
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        payload = yaml.safe_load(handle) or {}
    wanted = set(shop_keys) if shop_keys else None
    for shop_key, shop in (payload.get("shops") or {}).items():
        if wanted is not None and shop_key not in wanted:
            continue
        if not isinstance(shop, dict):
            continue
        replay_done = bool(shop.get("verification")) and not force
        pub_done = bool(shop.get("published_verification")) and not force
        if replay_done and pub_done:
            continue
        if not replay_done:
            shop["verification"] = _write_pick_verification(
                shop_key,
                business_date,
                dai_picks_from_shop_payload(shop_key, shop),
            )
        if not pub_done:
            spec = published_spec(shop)
            if spec["kind"] == "skipped":
                shop["published_verification"] = {
                    "kind": "skipped",
                    "graded_at": _now_stamp(),
                    "hits": 0,
                    "judged": 0,
                    "precision": None,
                    "results": [],
                }
            elif spec["kind"] == "missing" and not spec["dais"]:
                shop["published_verification"] = {
                    "kind": "missing",
                    "graded_at": _now_stamp(),
                    "hits": 0,
                    "judged": 0,
                    "precision": None,
                    "results": [],
                }
            else:
                pub_picks = picks_for_dais(shop_key, shop, spec["dais"])
                graded = _write_pick_verification(
                    shop_key, business_date, pub_picks
                )
                graded["kind"] = spec["kind"]
                shop["published_verification"] = graded
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
    return path


def run_backtest(
    *,
    start: date,
    end: date,
    shops: tuple[str, ...] = ("super_dome_shinhorikawa",),
    top_n: int = 5,
) -> str:
    lines = [
        f"# 台別高設定予測バックテスト {start}〜{end}",
        f"top{top_n} / 高設定定義: 機種別 score>=q{HIGH_QUANTILE:.2f}（不足時{HIGH_SCORE}）",
        "",
    ]
    # baseline: random top_n precision ≈ base high rate
    stats: dict[str, list[float]] = {s: [] for s in shops}
    hit_counts: dict[str, list[int]] = {s: [] for s in shops}
    base_rates: dict[str, float] = {}

    d = start
    while d <= end:
        save_day_prediction(d, shops=shops, top_n=top_n)
        verify_day(d, force=True)
        path = pred_path(d)
        with path.open(encoding="utf-8") as handle:
            payload = yaml.safe_load(handle) or {}
        lines.append(f"## {d.isoformat()} ({WEEKDAY_JP[d.weekday()]})")
        names = {k: s.name for k, s in load_config().shops.items()}
        for shop_key in shops:
            shop = (payload.get("shops") or {}).get(shop_key) or {}
            ver = shop.get("verification") or {}
            prec = ver.get("precision")
            hits = ver.get("hits")
            judged = ver.get("judged")
            name = names.get(shop_key, shop_key)
            if prec is not None:
                stats[shop_key].append(float(prec))
                hit_counts[shop_key].append(int(hits or 0))
            # baseline
            df = load_enriched(shop_key)
            hist = _history(df, d)
            day = apply_machine_is_high(
                df[df["date"] == d].copy(), machine_high_label_config(hist)
            )
            if not day.empty:
                base_rates[shop_key] = float(day["is_high"].mean())
            lines.append(
                f"### {name}  top{top_n}命中 {hits}/{judged}"
                + (f" ({prec:.0%})" if prec is not None else "")
            )
            for p in (shop.get("picks") or [])[:top_n]:
                dai = p.get("dai")
                res = next(
                    (r for r in (ver.get("results") or []) if r.get("dai") == dai),
                    {},
                )
                mark = "○" if res.get("hit") else ("?" if res.get("hit") is None else "×")
                sc = res.get("setting_score")
                lines.append(
                    f"- #{p.get('rank')} {mark} {p.get('machine')} #{dai} "
                    f"予測{p.get('pred_score')} → 当日スコア{sc} "
                    f"[{', '.join(p.get('reasons') or [])}]"
                )
            lines.append("")
        d += timedelta(days=1)

    lines.append("# まとめ")
    for shop_key in shops:
        name = load_config().shops.get(shop_key).name if shop_key in load_config().shops else shop_key
        vals = stats[shop_key]
        if not vals:
            continue
        avg = sum(vals) / len(vals)
        avg_hits = sum(hit_counts[shop_key]) / len(hit_counts[shop_key])
        base = base_rates.get(shop_key)
        # better: mean of daily base rates across period
        df = load_enriched(shop_key)
        period = df[(df["date"] >= start) & (df["date"] <= end)]
        base_all = float(period["is_high"].mean()) if not period.empty else None
        lines.append(
            f"- {name}: top{top_n}平均精度 {avg:.0%} "
            f"(平均命中台数 {avg_hits:.1f}/{top_n})"
            + (f" / 店全体の高設定率 {base_all:.0%}" if base_all is not None else "")
            + (f" / リフト {avg/base_all:.1f}x" if base_all and base_all > 0 else "")
        )
    text = "\n".join(lines) + "\n"
    out = (
        PROJECT_ROOT
        / "data"
        / "reports"
        / f"setting_dai_backtest_{start}_{end}_top{top_n}.md"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return f"{out}\n\n{text}"


def filter_picks_by_confidence(
    picks: list[DaiPick],
    *,
    min_confidence: str = "high",
) -> list[DaiPick]:
    """confidence が min 以上の候補だけ残す（high < medium < low）。"""
    order = {"high": 0, "medium": 1, "low": 2}
    need = order.get(min_confidence, 0)
    kept: list[DaiPick] = []
    for p in picks:
        conf = str((p.features or {}).get("confidence") or "low")
        if order.get(conf, 9) <= need:
            kept.append(p)
    # rank を振り直す
    return [
        DaiPick(
            shop_key=p.shop_key,
            dai=p.dai,
            machine=p.machine,
            rank=i,
            pred_score=p.pred_score,
            reasons=p.reasons,
            features=p.features,
        )
        for i, p in enumerate(kept, start=1)
    ]


def format_discord_picks(
    business_date: date,
    *,
    shop_key: str,
    top_n: int = 5,
    min_confidence: str = "high",
    max_morning_picks: int = MAX_MORNING_PICKS,
) -> str:
    """朝一向けDiscord文.

    既定は信頼highのみ（機種内で厚い候補＋構造が重なった台）。
    highが0なら見送りを明示する。
    ここで出した台を YAML の published に凍結する（再計算しない）。
    """
    path = pred_path(business_date)
    shop: dict[str, Any] = {}
    if path.exists():
        with path.open(encoding="utf-8") as handle:
            payload = yaml.safe_load(handle) or {}
        raw = (payload.get("shops") or {}).get(shop_key)
        if isinstance(raw, dict):
            shop = raw
    if shop.get("picks"):
        picks = dai_picks_from_shop_payload(shop_key, shop)
    else:
        picks = predict_shop_dais(shop_key, business_date, top_n=max(top_n, 10))
    pub = shop.get("published") if isinstance(shop.get("published"), dict) else None
    sit_plains: list[str] = list((pub or {}).get("sit_plain") or [])
    dropped_rows: list[dict[str, Any]] = list((pub or {}).get("sit_dropped") or [])
    if pub:
        if pub.get("skipped"):
            morning: list[DaiPick] = []
        elif pub.get("picks"):
            morning = dai_picks_from_shop_payload(shop_key, {"picks": pub.get("picks")})
        else:
            morning = picks_for_dais(
                shop_key,
                shop,
                [str(x).zfill(4) for x in (pub.get("dais") or []) if x],
            )
    else:
        morning = filter_picks_by_confidence(picks, min_confidence=min_confidence)
        from slot_analyzer.setting_sit import apply_sit_rules, load_sit_rules

        kept, dropped, sit_plains = apply_sit_rules(
            morning, shop_key, load_sit_rules()
        )
        morning = kept[:max_morning_picks]
        dropped_rows = [
            {
                "dai": getattr(p, "dai", None),
                "machine": getattr(p, "machine", None),
                "rule": (rule or {}).get("plain"),
            }
            for p, rule in dropped
        ]
        if shop:
            pub = freeze_published(
                business_date,
                shop_key,
                dais=[p.dai for p in morning],
                skipped=not morning,
                min_confidence=min_confidence,
                max_morning_picks=max_morning_picks,
                sit_plain=sit_plains,
                sit_dropped=dropped_rows,
            )
    name = load_config().shops.get(shop_key).name if shop_key in load_config().shops else shop_key
    ptown_info = summarize_ptown_events(
        load_ptown_visit_events(shop_key, business_date)
    )
    short = {
        "super_dome_shinhorikawa": "新堀川",
        "entertainment_omega_teramachi": "オメガ",
        "big_dipper_kyoto_ekimae": "ディッパー",
        "kyoto_ekimae_lucky": "ラッキー",
    }.get(shop_key, name)
    lines = [
        f"【朝一・台別本命】{business_date} {short}",
        f"条件: 信頼{min_confidence}のみ / 最大{max_morning_picks}台",
        "（薄い候補は出さない。昨日の理由で座らない台は落とす）",
    ]
    if sit_plains:
        lines.append("今日の座り: " + " / ".join(str(x) for x in sit_plains[:2]))
    if ptown_info["active"] and ptown_info["summary"]:
        lines.append(f"告知: {ptown_info['summary']}")
    elif _is_event_day(shop_key, business_date):
        lines.append(f"告知: 定例イベント日（日付{business_date.day}）")
    lines.append("")
    if not morning:
        lines.append("本命なし → 今日は座らない")
        if sit_plains:
            lines.append("理由: " + " / ".join(str(x) for x in sit_plains[:2]))
        lines.append("（無理に座らない）")
        return "\n".join(lines)
    lines.append("座る")
    for i, p in enumerate(morning, start=1):
        thr = (p.features or {}).get("high_threshold")
        thr_s = f" 閾値{thr}" if thr is not None else ""
        lines.append(
            f"{i}. #{p.dai} {p.machine} 点{p.pred_score}{thr_s}"
        )
        lines.append(f"   {', '.join(p.reasons)}")
    if dropped_rows:
        lines.append("")
        lines.append("座らない")
        for row in dropped_rows[:4]:
            lines.append(
                f"・#{row.get('dai')} {row.get('machine') or ''} {row.get('rule') or ''}".rstrip()
            )
    lines.append("")
    lines.append("ヤメ基準は先に決めてから座る。保証ではない。")
    return "\n".join(lines)
