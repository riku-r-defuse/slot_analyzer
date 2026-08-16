"""設置研究対象店の自動昇格。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from slot_analyzer.setting_improve_shops import (
    resolve_setting_improve_shops,
    shop_ready_for_improve,
)


def test_shop_ready_requires_min_days(monkeypatch):
    import slot_analyzer.setting_improve_shops as mod

    monkeypatch.setattr(mod, "enriched_day_count", lambda _s: 6)
    ok, reason, detail = shop_ready_for_improve(
        "kyoto_ekimae_lucky",
        as_of=date(2026, 8, 7),
        auto={"min_enriched_days": 14},
    )
    assert ok is False
    assert "日数不足" in reason
    assert detail["enriched_days"] == 6


def test_shop_ready_when_days_and_label_ok(monkeypatch):
    import slot_analyzer.setting_improve_shops as mod

    monkeypatch.setattr(mod, "enriched_day_count", lambda _s: 20)

    def fake_gate(*, shops, as_of, lookback_days):
        shop = shops[0]
        return {
            "status": "provisional",
            "per_shop": {shop: {"usable_days": 6, "checked_days": 7}},
        }

    monkeypatch.setattr(
        "slot_analyzer.setting_research.assert_label_health",
        fake_gate,
    )
    ok, reason, _ = shop_ready_for_improve(
        "big_dipper_kyoto_ekimae",
        as_of=date(2026, 8, 7),
        auto={
            "min_enriched_days": 14,
            "min_usable_days": 5,
            "allow_label_provisional": True,
        },
    )
    assert ok is True
    assert "ready" in reason


def test_resolve_promotes_and_persists(tmp_path, monkeypatch):
    rollout = tmp_path / "shop_rollout.yaml"
    rollout.write_text(
        """
daily_fetch: []
setting_improve:
  - super_dome_shinhorikawa
  - entertainment_omega_teramachi
setting_improve_candidates:
  - kyoto_ekimae_lucky
  - big_dipper_kyoto_ekimae
setting_improve_auto:
  min_enriched_days: 14
  min_usable_days: 5
  allow_label_provisional: true
  deny_label_fail: true
""",
        encoding="utf-8",
    )

    def fake_ready(shop_key, *, as_of=None, auto=None):
        if shop_key == "kyoto_ekimae_lucky":
            return True, "ready", {"enriched_days": 20, "usable_days": 6}
        return False, "データ日数不足 (10/14日)", {"enriched_days": 10}

    monkeypatch.setattr(
        "slot_analyzer.setting_improve_shops.shop_ready_for_improve",
        fake_ready,
    )
    monkeypatch.setattr(
        "slot_analyzer.setting_improve_shops.PROMOTE_LOG",
        tmp_path / "promotions.yaml",
    )

    out = resolve_setting_improve_shops(
        as_of=date(2026, 8, 7),
        persist=True,
        notify=False,
        path=rollout,
    )
    assert "kyoto_ekimae_lucky" in out["shops"]
    assert out["newly_promoted"] == ["kyoto_ekimae_lucky"]
    assert "big_dipper_kyoto_ekimae" in out["candidates_left"]

    saved = yaml.safe_load(rollout.read_text(encoding="utf-8"))
    assert "kyoto_ekimae_lucky" in saved["setting_improve"]
    assert saved["setting_improve_candidates"] == ["big_dipper_kyoto_ekimae"]
