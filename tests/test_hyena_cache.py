from __future__ import annotations

from datetime import date

from slot_analyzer.hyena_cache import load_cached_god_by_kisyu


def test_load_cached_god_falls_back_to_latest_date() -> None:
    records, resolved = load_cached_god_by_kisyu(
        "super_dome_shinhorikawa",
        "99120358",
        date(2099, 1, 1),
    )
    assert records
    assert resolved < date(2099, 1, 1)
    assert all(r.cd_kisyu == "99120358" for r in records.values())
