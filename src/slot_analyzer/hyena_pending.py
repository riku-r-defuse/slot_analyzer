"""ハイエナ手入力待ち候補の永続化."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from slot_analyzer.config import CONFIG_DIR
from slot_analyzer.hyena_eval import MachineContext

PENDING_DIR = CONFIG_DIR.parent / "data" / "hyena" / "pending"


@dataclass
class PendingCandidate:
    shop_key: str
    business_date: str
    cd_dai: str
    machine_key: str
    machine_name: str
    final_game: int | None
    diff_coins: int | None
    prev_at_payout_proxy: int | None
    prev_at_zone_g_proxy: int | None
    is_reset: bool | None
    cd_kisyu: str | None
    needs_check: list[str]
    updated_at: str
    prev_prev_at_payout_proxy: int | None = None
    prev_prev_at_zone_g_proxy: int | None = None

    def to_context(self) -> MachineContext:
        return MachineContext(
            cd_dai=self.cd_dai,
            machine_name=self.machine_name,
            final_game=self.final_game,
            diff_coins=self.diff_coins,
            is_reset=self.is_reset,
            cd_kisyu=self.cd_kisyu,
            prev_at_payout_proxy=self.prev_at_payout_proxy,
            prev_at_zone_g_proxy=self.prev_at_zone_g_proxy,
            prev_prev_at_payout_proxy=self.prev_prev_at_payout_proxy,
            prev_prev_at_zone_g_proxy=self.prev_prev_at_zone_g_proxy,
        )


def _path(shop_key: str, business_date: date) -> Path:
    return PENDING_DIR / f"{shop_key}_{business_date.isoformat()}.json"


def _load_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"candidates": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"candidates": {}}


def save_pending_candidate(candidate: PendingCandidate) -> None:
    biz = date.fromisoformat(candidate.business_date)
    path = _path(candidate.shop_key, biz)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _load_file(path)
    payload.setdefault("shop_key", candidate.shop_key)
    payload.setdefault("business_date", candidate.business_date)
    candidates = payload.setdefault("candidates", {})
    candidates[candidate.cd_dai] = asdict(candidate)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_pending_candidate(
    shop_key: str,
    cd_dai: str,
    business_date: date | None = None,
) -> PendingCandidate | None:
    biz = business_date or date.today()
    payload = _load_file(_path(shop_key, biz))
    raw = (payload.get("candidates") or {}).get(cd_dai)
    if not raw:
        return None
    return PendingCandidate(**raw)


def list_pending_candidates(
    shop_key: str,
    business_date: date | None = None,
) -> list[PendingCandidate]:
    biz = business_date or date.today()
    payload = _load_file(_path(shop_key, biz))
    out: list[PendingCandidate] = []
    for raw in (payload.get("candidates") or {}).values():
        try:
            out.append(PendingCandidate(**raw))
        except TypeError:
            continue
    return sorted(out, key=lambda c: c.cd_dai)


def register_hits_as_pending(
    shop_key: str,
    business_date: date,
    *,
    machine_key: str,
    details: dict[str, Any],
) -> int:
    """manual_check 付きヒットを pending に登録."""
    from slot_analyzer.hyena_eval import evaluate_machine
    from slot_analyzer.hyena_reset import detect_is_reset_for_notify

    saved = 0
    now = datetime.now().isoformat(timespec="seconds")
    for cd_dai, record in details.items():
        biz: date = record.business_date  # type: ignore[attr-defined]
        ctx = MachineContext(
            cd_dai=str(cd_dai),
            machine_name=getattr(record, "machine_name", ""),
            final_game=getattr(record, "final_game", None),
            diff_coins=getattr(record, "diff_coins", None),
            is_reset=detect_is_reset_for_notify(
                shop_key,
                str(cd_dai),
                biz,
                total_g=getattr(record, "total_g", None),
                fg_new=getattr(record, "fg_new", None),
                cd_kisyu=getattr(record, "cd_kisyu", None),
                machine_name=getattr(record, "machine_name", None),
                days_since_first=getattr(record, "days_since_first", None),
                install_date=getattr(record, "install_date", None),
                first_hit_game=getattr(record, "first_hit_game_proxy", None),
                first_cz_hit_game=getattr(record, "first_cz_hit_game_proxy", None),
                first_at_hit_game=getattr(record, "first_at_hit_game_proxy", None),
                first_reg_hit_game=getattr(record, "first_reg_hit_game_proxy", None),
            ),
            cd_kisyu=getattr(record, "cd_kisyu", None),
            prev_at_payout_proxy=getattr(record, "prev_at_payout_proxy", None),
            prev_at_zone_g_proxy=getattr(record, "prev_at_zone_g_proxy", None),
            prev_prev_at_payout_proxy=getattr(record, "prev_prev_at_payout_proxy", None),
            prev_prev_at_zone_g_proxy=getattr(record, "prev_prev_at_zone_g_proxy", None),
        )
        hits = evaluate_machine(ctx, machine_key=machine_key)
        needs: set[str] = set()
        for hit in hits:
            if hit.status == "visual":
                needs.add("lcd")
                if machine_key == "tokyo_revengers":
                    needs.add("cycle")
                    needs.add("revenge")
            if hit.manual_check:
                if "V" in hit.label or any("V" in m for m in hit.manual_check):
                    needs.add("v")
                if "1G" in hit.label or any("1G" in m for m in hit.manual_check):
                    needs.add("1g")
        if not needs:
            continue
        save_pending_candidate(
            PendingCandidate(
                shop_key=shop_key,
                business_date=business_date.isoformat(),
                cd_dai=str(cd_dai),
                machine_key=machine_key,
                machine_name=ctx.machine_name,
                final_game=ctx.final_game,
                diff_coins=ctx.diff_coins,
                prev_at_payout_proxy=ctx.prev_at_payout_proxy,
                prev_at_zone_g_proxy=ctx.prev_at_zone_g_proxy,
                is_reset=ctx.is_reset,
                cd_kisyu=ctx.cd_kisyu,
                needs_check=sorted(needs),
                updated_at=now,
                prev_prev_at_payout_proxy=ctx.prev_prev_at_payout_proxy,
                prev_prev_at_zone_g_proxy=ctx.prev_prev_at_zone_g_proxy,
            )
        )
        saved += 1
    return saved
