from __future__ import annotations

from datetime import date

from slot_analyzer.daily_fetch_report import (
    ShopFetchSummary,
    _assess_status,
    _short_date,
    format_morning_discord_message,
    format_shop_line,
)


def test_short_date() -> None:
    assert _short_date("2026-07-15") == "7/15"
    assert _short_date(None) == "-"


def test_shops_needing_retry_ignores_aux_exit() -> None:
    from slot_analyzer.daily_fetch_report import shops_needing_retry

    aux_fail = ShopFetchSummary(
        shop_key="super_dome_shinhorikawa",
        label="新堀川",
        exit_code=1,
        has_machine_data=True,
        backend="ptown",
        slot_count=280,
        minrepo_latest="2026-08-16",
        minrepo_days=3,
        list_latest="2026-08-16",
        list_machines=278,
        detail_machines=278,
        detail_pct=100,
        minrepo_ok=False,
        list_ok=True,
        detail_ok=True,
        status="ok",
    )
    list_fail = ShopFetchSummary(
        shop_key="kyoto_ekimae_lucky",
        label="駅前ラッキー",
        exit_code=0,
        has_machine_data=True,
        backend="ptown",
        slot_count=126,
        minrepo_latest="2026-08-16",
        minrepo_days=3,
        list_latest=None,
        list_machines=0,
        detail_machines=0,
        detail_pct=0,
        minrepo_ok=True,
        list_ok=False,
        detail_ok=False,
        status="ng",
    )
    assert shops_needing_retry([aux_fail]) == []
    assert shops_needing_retry([aux_fail, list_fail]) == ["kyoto_ekimae_lucky"]
    assert _assess_status(exit_code=1, has_machine_data=True, minrepo_ok=True, list_ok=True, detail_ok=True) == "ok"
    assert _assess_status(exit_code=0, has_machine_data=True, minrepo_ok=False, list_ok=True, detail_ok=True) == "warn"
    assert _assess_status(exit_code=0, has_machine_data=True, minrepo_ok=True, list_ok=False, detail_ok=True) == "ng"
    assert _assess_status(exit_code=0, has_machine_data=False, minrepo_ok=True, list_ok=False, detail_ok=False) == "ok"


def test_format_shop_line_ng() -> None:
    summary = ShopFetchSummary(
        shop_key="king_kawaramachi",
        label="キング",
        exit_code=2,
        has_machine_data=True,
        backend="ptown",
        slot_count=144,
        minrepo_latest=None,
        minrepo_days=0,
        list_latest=None,
        list_machines=0,
        detail_machines=0,
        detail_pct=0,
        minrepo_ok=False,
        list_ok=False,
        detail_ok=False,
        status="ng",
    )
    assert format_shop_line(summary) == (
        "キング: NG 取得失敗(exit=2) 台別データ: 取得できず"
    )


def test_format_shop_line_ok() -> None:
    summary = ShopFetchSummary(
        shop_key="super_dome_shinhorikawa",
        label="新堀川",
        exit_code=0,
        has_machine_data=True,
        backend="ptown",
        slot_count=280,
        minrepo_latest="2026-07-15",
        minrepo_days=3,
        list_latest="2026-07-15",
        list_machines=278,
        detail_machines=238,
        detail_pct=86,
        minrepo_ok=True,
        list_ok=True,
        detail_ok=True,
        status="ok",
    )
    line = format_shop_line(summary)
    assert "みん7/15OK" in line
    assert "一覧7/15 278台" in line
    assert "台別データ: 取得OK 238/278台(86%)" in line


def test_format_morning_discord_message_warn() -> None:
    ok = ShopFetchSummary(
        shop_key="a",
        label="新堀川",
        exit_code=0,
        has_machine_data=True,
        backend="ptown",
        slot_count=280,
        minrepo_latest="2026-07-15",
        minrepo_days=3,
        list_latest="2026-07-15",
        list_machines=278,
        detail_machines=238,
        detail_pct=86,
        minrepo_ok=True,
        list_ok=True,
        detail_ok=True,
        status="ok",
    )
    warn = ShopFetchSummary(
        shop_key="b",
        label="キング",
        exit_code=0,
        has_machine_data=True,
        backend="ptown",
        slot_count=144,
        minrepo_latest="2026-07-15",
        minrepo_days=3,
        list_latest="2026-07-15",
        list_machines=144,
        detail_machines=10,
        detail_pct=7,
        minrepo_ok=True,
        list_ok=True,
        detail_ok=False,
        status="warn",
    )
    message = format_morning_discord_message([ok, warn], elapsed_min=42, days=3)
    assert message.startswith("【朝取得】完了（自動で直せなかった点あり）")
    assert "台別データ: 不足 10/144台(7%)" in message
    assert "自動で直せなかった点:" in message
    assert "バックフィル後も不足" in message
    assert "所要: 42分" in message


def test_collect_unfixed_issues_residual_day_gap() -> None:
    from slot_analyzer.daily_fetch_report import collect_unfixed_issues

    summary = ShopFetchSummary(
        shop_key="super_dome_shinhorikawa",
        label="新堀川",
        exit_code=0,
        has_machine_data=True,
        backend="ptown",
        slot_count=280,
        minrepo_latest="2026-08-04",
        minrepo_days=3,
        list_latest="2026-08-04",
        list_machines=278,
        detail_machines=250,
        detail_pct=90,
        minrepo_ok=True,
        list_ok=True,
        detail_ok=True,
        status="warn",
        residual_detail_gaps=(("2026-08-02", 40, 280),),
    )
    issues = collect_unfixed_issues([summary])
    assert len(issues) == 1
    assert issues[0].kind == "residual_day_gap"
    assert "8/2" in issues[0].plain


def test_collect_unfixed_issues_empty_when_ok() -> None:
    from slot_analyzer.daily_fetch_report import collect_unfixed_issues

    ok = ShopFetchSummary(
        shop_key="a",
        label="新堀川",
        exit_code=0,
        has_machine_data=True,
        backend="ptown",
        slot_count=280,
        minrepo_latest="2026-07-15",
        minrepo_days=3,
        list_latest="2026-07-15",
        list_machines=278,
        detail_machines=238,
        detail_pct=86,
        minrepo_ok=True,
        list_ok=True,
        detail_ok=True,
        status="ok",
    )
    assert collect_unfixed_issues([ok]) == []


def test_business_target_ignores_today_empty_shells(tmp_path) -> None:
    """PAPIMO 当日空殻を最新と誤認しない。"""
    import sqlite3
    from datetime import date

    from slot_analyzer.config import PapimoConfig, ShopConfig
    from slot_analyzer.daily_fetch_report import (
        business_target_date,
        shops_needing_retry,
        summarize_shop,
    )

    assert business_target_date(date(2026, 8, 15)) == date(2026, 8, 14)

    db = tmp_path / "t.db"
    conn = sqlite3.connect(db)
    conn.execute(
        """
        CREATE TABLE minrepo_daily (
            shop_key TEXT, date TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE ptown_machine_daily (
            shop_key TEXT, date TEXT, cd_dai TEXT,
            total_g INTEGER, estimated_total_g INTEGER,
            toku_count INTEGER, toku_ratio REAL
        )
        """
    )
    shop_key = "entertainment_omega_teramachi"
    conn.execute(
        "INSERT INTO minrepo_daily VALUES (?, ?)",
        (shop_key, "2026-08-14"),
    )
    # 昨日は詳細OK、当日は空殻（台数は最低閾値20を超える）
    for i in range(25):
        conn.execute(
            "INSERT INTO ptown_machine_daily VALUES (?,?,?,?,?,?,?)",
            (shop_key, "2026-08-14", f"{1000+i}", 1000, 1000, 5, 0.1),
        )
        conn.execute(
            "INSERT INTO ptown_machine_daily VALUES (?,?,?,?,?,?,?)",
            (shop_key, "2026-08-15", f"{1000+i}", None, None, None, None),
        )
    conn.commit()

    shop = ShopConfig(
        key=shop_key,
        name="オメガ",
        prefecture="京都",
        slot_count=25,
        event_days=[],
        minrepo_tag_url="https://example.com",
        minrepo_tag_slug="omega",
        papimo=PapimoConfig(store_code="00062031"),
    )
    summary = summarize_shop(
        conn,
        shop,
        exit_code=0,
        days=3,
        as_of=date(2026, 8, 15),
    )
    assert summary.list_latest == "2026-08-14"
    assert summary.detail_machines == 25
    assert summary.detail_pct == 100
    assert summary.detail_ok is True
    assert summary.list_ok is True
    assert summary.status == "ok"
    assert shops_needing_retry([summary]) == []
    conn.close()
