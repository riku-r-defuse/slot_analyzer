from __future__ import annotations

from datetime import date
from typing import Literal

Confidence = Literal["none", "low", "medium", "high"]
ConfidenceReason = Literal[
    "ok",
    "no_detail",
    "low_games",
    "low_hits",
    "hits_downgraded",
    "hits_unknown",
]

CONFIDENCE_REASON_LABELS: dict[ConfidenceReason, str] = {
    "ok": "OK",
    "no_detail": "詳細なし",
    "low_games": "G数不足",
    "low_hits": "回数不足",
    "hits_downgraded": "回数注意",
    "hits_unknown": "回数不明",
}

WEEKDAYS = ("月", "火", "水", "木", "金", "土", "日")

HIT_GATE_EXCLUDE_BELOW = 5
HIT_GATE_DOWNGRADE_BELOW = 8
HIGH_SETTING_SCORE_THRESHOLD = 70.0

_CONFIDENCE_ORDER: tuple[Confidence, ...] = ("none", "low", "medium", "high")


def weekday_from_date(value: date | str) -> str:
    if isinstance(value, str):
        value = date.fromisoformat(value)
    return WEEKDAYS[value.weekday()]


def dai_tail(cd_dai: str) -> int:
    return int(str(cd_dai)[-1])


def classify_confidence(total_g: int | None) -> Confidence:
    if total_g is None:
        return "none"
    if total_g < 500:
        return "low"
    if total_g < 2000:
        return "medium"
    return "high"


def count_scoring_hits(
    *,
    machine_type: str | None,
    bb_count: int | None = None,
    reg_count: int | None = None,
    bonus_count: int | None = None,
    toku_count: int | None = None,
) -> int | None:
    if machine_type == "bb_rb":
        if bb_count is None and reg_count is None:
            return None
        return int(bb_count or 0) + int(reg_count or 0)
    if machine_type == "at":
        if bonus_count is not None:
            return int(bonus_count)
        if toku_count is not None:
            return int(toku_count)
    return None


def apply_hit_gate(confidence: Confidence, hits: int | None) -> Confidence:
    if confidence in ("none", "low"):
        return confidence
    if hits is None:
        return confidence
    if hits < HIT_GATE_EXCLUDE_BELOW:
        return "low"
    if hits < HIT_GATE_DOWNGRADE_BELOW:
        return _downgrade_confidence(confidence)
    return confidence


def _downgrade_confidence(confidence: Confidence) -> Confidence:
    index = _CONFIDENCE_ORDER.index(confidence)
    return _CONFIDENCE_ORDER[max(0, index - 1)]


def classify_confidence_reason(
    *,
    total_g: int | None,
    g_confidence: Confidence,
    final_confidence: Confidence,
    hits: int | None,
    machine_type: str | None,
) -> ConfidenceReason:
    if total_g is None:
        return "no_detail"
    if g_confidence == "low":
        return "low_games"
    if hits is not None and hits < HIT_GATE_EXCLUDE_BELOW:
        return "low_hits"
    if (
        hits is not None
        and hits < HIT_GATE_DOWNGRADE_BELOW
        and final_confidence != g_confidence
    ):
        return "hits_downgraded"
    if machine_type in ("bb_rb", "at") and hits is None:
        return "hits_unknown"
    return "ok"


def confidence_reason_label(reason: str | None) -> str:
    if reason in CONFIDENCE_REASON_LABELS:
        return CONFIDENCE_REASON_LABELS[reason]  # type: ignore[index]
    return "-"


def is_detail_complete(total_g: int | None) -> int:
    return 1 if total_g is not None else 0


def has_meaningful_detail(total_g: int | None) -> bool:
    return total_g is not None


def days_since_first_data(
    *,
    business_date: date | str,
    first_data_date: date | str | None,
) -> int | None:
    if first_data_date is None:
        return None
    if isinstance(business_date, str):
        business_date = date.fromisoformat(business_date)
    if isinstance(first_data_date, str):
        first_data_date = date.fromisoformat(first_data_date)
    if business_date < first_data_date:
        return None
    return (business_date - first_data_date).days + 1


def compute_score_filters(
    *,
    setting_score: float | None,
    diff_coins: int | None,
    threshold: float = HIGH_SETTING_SCORE_THRESHOLD,
) -> dict[str, int]:
    high_setting_score = int(
        setting_score is not None and setting_score >= threshold
    )
    positive_diff = int(diff_coins is not None and diff_coins > 0)
    score_diff_match = int(high_setting_score == 1 and positive_diff == 1)
    return {
        "high_setting_score": high_setting_score,
        "positive_diff": positive_diff,
        "score_diff_match": score_diff_match,
    }


def compute_strong_pick(
    *,
    score_diff_match: int,
    minrepo_machine_rating: str | None,
    minrepo_tail_match: int | None,
) -> int:
    has_minrepo = bool(minrepo_machine_rating and str(minrepo_machine_rating).strip())
    has_tail = int(minrepo_tail_match or 0) == 1
    return int(score_diff_match == 1 and (has_minrepo or has_tail))


def compute_derived(
    *,
    business_date: date | str,
    cd_dai: str,
    total_g: int | None,
    machine_type: str | None = None,
    bb_count: int | None = None,
    reg_count: int | None = None,
    bonus_count: int | None = None,
    toku_count: int | None = None,
) -> dict[str, str | int]:
    g_confidence = classify_confidence(total_g)
    hits = count_scoring_hits(
        machine_type=machine_type,
        bb_count=bb_count,
        reg_count=reg_count,
        bonus_count=bonus_count,
        toku_count=toku_count,
    )
    confidence = apply_hit_gate(g_confidence, hits)
    confidence_reason = classify_confidence_reason(
        total_g=total_g,
        g_confidence=g_confidence,
        final_confidence=confidence,
        hits=hits,
        machine_type=machine_type,
    )
    return {
        "weekday": weekday_from_date(business_date),
        "dai_tail": dai_tail(cd_dai),
        "confidence": confidence,
        "confidence_reason": confidence_reason,
        "is_detail_complete": is_detail_complete(total_g),
    }
