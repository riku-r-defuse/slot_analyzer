from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from slot_analyzer.machine_master import MachineSpec, find_spec_for_record

SettingScoreMethod = Literal["theory", "relative", "none"]

PROB_PATTERN = re.compile(r"1\s*/\s*([\d.]+)")

INDICATOR_WEIGHTS: dict[str, float] = {
    "combined_prob": 0.5,
    "bb_prob": 0.3,
    "reg_prob": 0.2,
    "toku_ratio": 0.7,
}

THEORY_KEY_MAP: dict[str, str] = {
    "bb_prob": "bb",
    "reg_prob": "reg",
    "combined_prob": "combined",
    "toku_ratio": "toku_ratio",
}


@dataclass(frozen=True)
class SettingScoreResult:
    setting_score: float | None
    estimated_setting: float | None
    setting_rank_pct: float | None
    setting_score_method: SettingScoreMethod
    setting_score_reason: str | None = None


IdentifiabilityLevel = Literal["high", "medium", "low", "none"]

# 相対設定差（設定1→6）の重み。payout/機械割はスペック未整備のため予約のみ。
_IDENT_METRIC_WEIGHTS: dict[str, float] = {
    "combined": 1.0,
    "bb": 0.85,
    "reg": 0.85,
    "toku_max": 0.55,
}


@dataclass(frozen=True)
class SettingIdentifiability:
    """機種スペックから見た『設定を見分けやすさ』（予測加点そのものではない）。"""

    score: float
    level: IdentifiabilityLevel
    reasons: tuple[str, ...]
    spreads: dict[str, float]
    proxy_toku: bool
    scorable_metrics: tuple[str, ...]


def parse_prob(value: str | float | int | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    text = str(value).strip()
    if not text:
        return None
    match = PROB_PATTERN.search(text)
    if match:
        return float(match.group(1))
    try:
        parsed = float(text)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def theoretical_combined(bb: float, reg: float) -> float:
    return 1.0 / (1.0 / bb + 1.0 / reg)


def resolve_theory_value(
    spec: MachineSpec,
    setting: int,
    theory_key: str,
) -> float | None:
    values = spec.theoretical.get(setting)
    if values is None:
        return None
    if theory_key in values:
        return values[theory_key]
    if theory_key == "combined":
        bb = values.get("bb")
        reg = values.get("reg")
        if bb is not None and reg is not None:
            return theoretical_combined(bb, reg)
    return None


def interpolate_setting_from_denominator(
    observed: float,
    spec: MachineSpec,
    theory_key: str,
) -> float | None:
    settings = sorted(spec.theoretical)
    if not settings:
        return None

    points: list[tuple[int, float]] = []
    for setting in settings:
        value = resolve_theory_value(spec, setting, theory_key)
        if value is not None:
            points.append((setting, value))
    if len(points) < 2:
        return None

    low_setting, high_n = points[0]
    high_setting, low_n = points[-1]
    if observed >= high_n:
        return float(low_setting)
    if observed <= low_n:
        return float(high_setting)

    for index in range(len(points) - 1):
        setting_left, n_left = points[index]
        setting_right, n_right = points[index + 1]
        if n_right <= observed <= n_left:
            if n_left == n_right:
                return float(setting_right)
            ratio = (observed - n_right) / (n_left - n_right)
            return setting_right + ratio * (setting_left - setting_right)
    return None


def setting_to_score(estimated_setting: float) -> float:
    clamped = max(1.0, min(6.0, estimated_setting))
    return (clamped - 1.0) / 5.0 * 100.0


def _relative_spread(low_setting_value: float, high_setting_value: float) -> float | None:
    """設定1側と設定6側の相対差。分母系・toku_max とも大きいほど見分けやすい。"""
    a = float(low_setting_value)
    b = float(high_setting_value)
    if a <= 0 or b <= 0:
        return None
    # 通常は設定6の方が良い（分母小 / toku_max 小）。向きは絶対差で見る。
    return abs(a - b) / max(a, b)


def toku_max_looks_derived(spec: MachineSpec) -> bool:
    """toku_max が combined 比から作った代理値っぽいか。"""
    settings = sorted(spec.theoretical)
    if len(settings) < 2:
        return False
    s_lo, s_hi = settings[0], settings[-1]
    t_lo = (spec.theoretical.get(s_lo) or {}).get("toku_max")
    t_hi = (spec.theoretical.get(s_hi) or {}).get("toku_max")
    c_lo = resolve_theory_value(spec, s_lo, "combined")
    c_hi = resolve_theory_value(spec, s_hi, "combined")
    if t_lo and t_hi and c_lo and c_hi and c_lo > 0:
        expected = float(t_lo) * (float(c_hi) / float(c_lo))
        if abs(expected - float(t_hi)) / max(float(t_lo), 1.0) <= 0.06:
            return True
    # combined/bb/reg がなく toku_max だけ
    keys: set[str] = set()
    for bucket in spec.theoretical.values():
        keys |= set(bucket.keys())
    if keys and keys <= {"toku_max"}:
        return True
    return False


def compute_setting_identifiability(spec: MachineSpec | None) -> SettingIdentifiability:
    """S1–S6 の理論差から設定判別力を返す。機械割は未実装のため加算しない。"""
    if spec is None or not spec.theoretical:
        return SettingIdentifiability(
            score=0.0,
            level="none",
            reasons=("理論値なし",),
            spreads={},
            proxy_toku=False,
            scorable_metrics=(),
        )

    settings = sorted(spec.theoretical)
    if len(settings) < 2:
        return SettingIdentifiability(
            score=0.0,
            level="none",
            reasons=("設定点が1つしかない",),
            spreads={},
            proxy_toku=False,
            scorable_metrics=(),
        )

    s_lo, s_hi = settings[0], settings[-1]
    proxy = toku_max_looks_derived(spec)
    spreads: dict[str, float] = {}
    weighted: list[tuple[float, float]] = []
    reasons: list[str] = []

    for metric, weight in _IDENT_METRIC_WEIGHTS.items():
        v_lo = resolve_theory_value(spec, s_lo, metric)
        v_hi = resolve_theory_value(spec, s_hi, metric)
        if v_lo is None or v_hi is None:
            continue
        if metric == "toku_max" and proxy:
            weight = weight * 0.35
            reasons.append("toku_maxは代理指標のため割引")
        spread = _relative_spread(v_lo, v_hi)
        if spread is None:
            continue
        spreads[metric] = round(spread, 4)
        weighted.append((weight, spread))

    if not weighted:
        return SettingIdentifiability(
            score=0.0,
            level="none",
            reasons=("比較可能な理論指標なし",),
            spreads={},
            proxy_toku=proxy,
            scorable_metrics=(),
        )

    wsum = sum(w for w, _ in weighted)
    raw = sum(w * s for w, s in weighted) / wsum
    # 独立指標が複数あると信頼しやすい
    n_metrics = len(weighted)
    if n_metrics >= 3:
        raw = min(1.0, raw * 1.12)
        reasons.append("複数指標で設定差あり")
    elif n_metrics == 1:
        raw *= 0.85
        reasons.append("単一指標のみ")

    score = round(max(0.0, min(1.0, raw)), 4)
    if score >= 0.40:
        level: IdentifiabilityLevel = "high"
    elif score >= 0.22:
        level = "medium"
    elif score > 0.0:
        level = "low"
    else:
        level = "none"

    top = max(spreads.items(), key=lambda kv: kv[1])
    reasons.append(f"最大設定差={top[0]}:{top[1]:.0%}")
    if score < 0.22:
        reasons.append("設定差が小さくラベルは低信頼")
    # 将来用: payout / 機械割はスペック未整備
    reasons.append("機械割は未接続")

    return SettingIdentifiability(
        score=score,
        level=level,
        reasons=tuple(reasons),
        spreads=spreads,
        proxy_toku=proxy,
        scorable_metrics=tuple(spreads.keys()),
    )


def identifiability_by_cd_kisyu(
    specs: dict[str, MachineSpec] | None = None,
) -> dict[str, SettingIdentifiability]:
    from slot_analyzer.machine_master import load_machine_specs

    catalog = specs if specs is not None else load_machine_specs()
    return {cd: compute_setting_identifiability(spec) for cd, spec in catalog.items()}


def is_scorable(
    *,
    total_g: int | None,
    confidence: str | None,
    machine_type: str | None,
) -> bool:
    if machine_type not in ("bb_rb", "at"):
        return False
    if total_g is None:
        return False
    return confidence in ("medium", "high")


def compute_bb_rb_raw_signal(
    *,
    combined_prob: str | None,
    bb_prob: str | None,
    reg_prob: str | None,
) -> float | None:
    combined = parse_prob(combined_prob)
    if combined is not None:
        return -combined
    bb = parse_prob(bb_prob)
    reg = parse_prob(reg_prob)
    if bb is not None and reg is not None:
        return -theoretical_combined(bb, reg)
    if bb is not None:
        return -bb
    if reg is not None:
        return -reg
    return None


def compute_at_raw_signal(
    *,
    toku_ratio: float | None,
    combined_prob: str | None = None,
    reg_prob: str | None = None,
) -> float | None:
    parts: list[tuple[float, float]] = []
    if toku_ratio is not None and toku_ratio > 0:
        parts.append((0.7, 130.0 - toku_ratio))
    combined = parse_prob(combined_prob)
    if combined is not None:
        parts.append((0.2, -combined))
    reg = parse_prob(reg_prob)
    if reg is not None:
        parts.append((0.1, -reg))
    if not parts:
        return None
    weight_sum = sum(weight for weight, _ in parts)
    return sum(weight * value for weight, value in parts) / weight_sum


def compute_theory_score(
    *,
    machine_type: str,
    spec: MachineSpec,
    total_g: int,
    bb_prob: str | None = None,
    reg_prob: str | None = None,
    combined_prob: str | None = None,
    toku_ratio: float | None = None,
) -> SettingScoreResult | None:
    if total_g < spec.min_games:
        return None

    estimates: list[tuple[float, float]] = []
    for indicator in spec.indicators:
        theory_key = THEORY_KEY_MAP.get(indicator)
        weight = INDICATOR_WEIGHTS.get(indicator, 1.0)
        if theory_key is None:
            continue

        observed: float | None
        if indicator == "toku_ratio":
            observed = toku_ratio
        else:
            observed = parse_prob(locals().get(indicator))

        if observed is None:
            continue

        if indicator == "toku_ratio":
            estimates.append((weight, _score_toku_ratio_from_theory(observed, spec)))
            continue

        estimated = interpolate_setting_from_denominator(observed, spec, theory_key)
        if estimated is not None:
            estimates.append((weight, estimated))

    if not estimates:
        return None

    weight_sum = sum(weight for weight, _ in estimates)
    estimated_setting = sum(weight * value for weight, value in estimates) / weight_sum
    return SettingScoreResult(
        setting_score=round(setting_to_score(estimated_setting), 1),
        estimated_setting=round(estimated_setting, 2),
        setting_rank_pct=None,
        setting_score_method="theory",
    )


def _score_toku_ratio_from_theory(observed_ratio: float, spec: MachineSpec) -> float:
    """設定別 toku_max から期待比率を作り、観測 toku_ratio と照合する。"""
    settings = sorted(spec.theoretical)
    base_max = spec.theoretical[settings[0]].get("toku_max")
    if base_max is None or base_max <= 0:
        return _score_toku_ratio_heuristic(observed_ratio)

    ratios: list[tuple[int, float]] = []
    for setting in settings:
        toku_max = spec.theoretical[setting].get("toku_max")
        if toku_max is not None:
            ratios.append((setting, toku_max / base_max * 100.0))
    if len(ratios) < 2:
        return _score_toku_ratio_heuristic(observed_ratio)

    low_setting, high_expected = ratios[0]
    high_setting, low_expected = ratios[-1]
    if observed_ratio <= low_expected:
        return float(high_setting)
    if observed_ratio >= high_expected:
        return float(low_setting)

    for index in range(len(ratios) - 1):
        setting_left, expected_left = ratios[index]
        setting_right, expected_right = ratios[index + 1]
        if expected_right <= observed_ratio <= expected_left:
            if expected_left == expected_right:
                return float(setting_right)
            ratio = (observed_ratio - expected_right) / (expected_left - expected_right)
            return setting_right + ratio * (setting_left - setting_right)
    return _score_toku_ratio_heuristic(observed_ratio)


def _score_toku_ratio_heuristic(toku_ratio: float) -> float:
    """toku_ratio から 1〜6 の連続設定を推定（理論値なし時の補助）。"""
    score_0_100 = max(0.0, min(100.0, (130.0 - toku_ratio) / 40.0 * 100.0))
    return 1.0 + score_0_100 / 100.0 * 5.0


def compute_row_setting_score(
    *,
    machine_type: str | None,
    confidence: str | None,
    total_g: int | None,
    cd_kisyu: str,
    bb_prob: str | None = None,
    reg_prob: str | None = None,
    combined_prob: str | None = None,
    toku_ratio: float | None = None,
    spec: MachineSpec | None = None,
) -> tuple[SettingScoreResult, float | None]:
    """1行分のスコアと相対ランク用 raw signal を返す。"""
    if not is_scorable(total_g=total_g, confidence=confidence, machine_type=machine_type):
        reason = "low_games" if confidence in ("none", "low") else "no_data"
        if machine_type == "unknown":
            reason = "unknown_type"
        elif total_g is None:
            reason = "no_detail"
        return (
            SettingScoreResult(
                setting_score=None,
                estimated_setting=None,
                setting_rank_pct=None,
                setting_score_method="none",
                setting_score_reason=reason,
            ),
            None,
        )

    assert machine_type in ("bb_rb", "at")
    assert total_g is not None

    if spec is not None and spec.theoretical:
        theory = compute_theory_score(
            machine_type=machine_type,
            spec=spec,
            total_g=total_g,
            bb_prob=bb_prob,
            reg_prob=reg_prob,
            combined_prob=combined_prob,
            toku_ratio=toku_ratio,
        )
        if theory is not None:
            raw = (
                compute_bb_rb_raw_signal(
                    combined_prob=combined_prob,
                    bb_prob=bb_prob,
                    reg_prob=reg_prob,
                )
                if machine_type == "bb_rb"
                else compute_at_raw_signal(
                    toku_ratio=toku_ratio,
                    combined_prob=combined_prob,
                    reg_prob=reg_prob,
                )
            )
            return theory, raw

    raw = (
        compute_bb_rb_raw_signal(
            combined_prob=combined_prob,
            bb_prob=bb_prob,
            reg_prob=reg_prob,
        )
        if machine_type == "bb_rb"
        else compute_at_raw_signal(
            toku_ratio=toku_ratio,
            combined_prob=combined_prob,
            reg_prob=reg_prob,
        )
    )
    if raw is None:
        return (
            SettingScoreResult(
                setting_score=None,
                estimated_setting=None,
                setting_rank_pct=None,
                setting_score_method="none",
                setting_score_reason="no_indicator",
            ),
            None,
        )

    return (
        SettingScoreResult(
            setting_score=None,
            estimated_setting=None,
            setting_rank_pct=None,
            setting_score_method="relative",
        ),
        raw,
    )


def percentile_rank(values: list[float | None], index: int) -> float | None:
    value = values[index]
    if value is None:
        return None
    valid = [item for item in values if item is not None]
    if len(valid) < 2:
        return 50.0
    lower = sum(1 for item in valid if item < value)
    equal = sum(1 for item in valid if item == value)
    return round((lower + 0.5 * equal) / len(valid) * 100.0, 1)


def apply_relative_ranks(
    results: list[SettingScoreResult],
    raw_signals: list[float | None],
    group_keys: list[tuple[str, str, str]],
) -> list[SettingScoreResult]:
    groups: dict[tuple[str, str, str], list[int]] = {}
    for index, key in enumerate(group_keys):
        groups.setdefault(key, []).append(index)

    updated = list(results)
    for indices in groups.values():
        signals = [raw_signals[index] for index in indices]
        for position, index in enumerate(indices):
            rank_pct = percentile_rank(signals, position)
            if rank_pct is None:
                continue
            result = updated[index]
            if result.setting_score_method == "relative":
                updated[index] = SettingScoreResult(
                    setting_score=rank_pct,
                    estimated_setting=None,
                    setting_rank_pct=rank_pct,
                    setting_score_method="relative",
                )
            elif result.setting_score_method == "theory":
                updated[index] = SettingScoreResult(
                    setting_score=result.setting_score,
                    estimated_setting=result.estimated_setting,
                    setting_rank_pct=rank_pct,
                    setting_score_method="theory",
                )
    return updated


def compute_setting_scores(
    rows: list[dict[str, object]],
    specs: dict[str, MachineSpec],
) -> list[SettingScoreResult]:
    results: list[SettingScoreResult] = []
    raw_signals: list[float | None] = []
    group_keys: list[tuple[str, str, str]] = []

    for row in rows:
        shop_key = str(row["shop_key"])
        business_date = str(row["date"])
        cd_kisyu = str(row["cd_kisyu"])
        machine_type = row.get("machine_type")
        machine_name = str(row.get("machine_name") or "")
        spec = find_spec_for_record(
            machine_name=machine_name,
            papimo_cd_kisyu=cd_kisyu,
            specs=specs,
        )

        result, raw = compute_row_setting_score(
            machine_type=str(machine_type) if machine_type is not None else None,
            confidence=str(row["confidence"]) if row.get("confidence") is not None else None,
            total_g=row.get("total_g"),  # type: ignore[arg-type]
            cd_kisyu=cd_kisyu,
            bb_prob=row.get("bb_prob"),  # type: ignore[arg-type]
            reg_prob=row.get("reg_prob"),  # type: ignore[arg-type]
            combined_prob=row.get("combined_prob"),  # type: ignore[arg-type]
            toku_ratio=row.get("toku_ratio"),  # type: ignore[arg-type]
            spec=spec,
        )
        results.append(result)
        raw_signals.append(raw)
        group_keys.append((shop_key, business_date, cd_kisyu))

    return apply_relative_ranks(results, raw_signals, group_keys)
