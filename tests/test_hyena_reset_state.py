from __future__ import annotations

from datetime import date

from slot_analyzer.hyena_reset import (
    clear_install_date_cache,
    detect_is_reset,
    detect_is_reset_for_notify,
    detect_reset_verdict,
    is_reset_for_notify,
    notify_tier_for_machine,
    resolve_reset_for_notify,
)
from slot_analyzer.hyena_state import load_notified_keys, save_notified_keys


def test_low_total_g_is_not_auto_reset() -> None:
    clear_install_date_cache()
    assert not detect_is_reset(
        "super_dome_shinhorikawa",
        "0601",
        date(2026, 7, 17),
        total_g=150,
        fg_new=0,
    )
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0601",
        date(2026, 7, 17),
        total_g=150,
        fg_new=0,
    )
    assert v.confidence == "low"
    assert v.is_reset is False
    assert any("総回転" in r for r in v.reasons)


def test_detect_is_reset_by_fg_new() -> None:
    clear_install_date_cache()
    assert detect_is_reset(
        "super_dome_shinhorikawa",
        "0602",
        date(2026, 7, 17),
        total_g=900,
        fg_new=1,
    )
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0602",
        date(2026, 7, 17),
        total_g=900,
        fg_new=1,
    )
    assert v.confidence == "high"
    assert v.is_reset is True


def test_not_reset_on_normal_day() -> None:
    clear_install_date_cache()
    assert not detect_is_reset(
        "super_dome_shinhorikawa",
        "0603",
        date(2026, 7, 17),
        total_g=800,
        fg_new=0,
    )


def test_god_first_data_day_is_medium_auto() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "1005",
        date(2026, 7, 17),
        total_g=800,
        fg_new=0,
        cd_kisyu="99120358",
        machine_name="Lﾐﾘｵﾝｺﾞｯﾄﾞ神々の軌跡",
        days_since_first=1,
    )
    assert v.confidence == "medium"
    assert v.is_reset is True
    assert v.machine_rule_id == "million_god_kiseki"


def test_prev_deep_shallow_at_is_low_hint_not_reset() -> None:
    """前日500G+×当日AT300G → リセ/据えどちらも打ちやすい hint（is_reset にはしない）。"""
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0702",
        date(2026, 7, 17),
        total_g=400,
        fg_new=0,
        machine_name="Lスマスロ北斗",
        days_since_first=10,
        prev_final_game=520,
        first_at_hit_game=300,
    )
    assert v.confidence == "low"
    assert v.is_reset is False
    assert any("500G+" in r and "AT" in r for r in v.reasons)


def test_prev_deep_without_shallow_hit_only_single_hint() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0703",
        date(2026, 7, 17),
        total_g=800,
        fg_new=0,
        days_since_first=10,
        prev_final_game=520,
        first_at_hit_game=600,
    )
    assert v.is_reset is False
    assert any("500" in r for r in v.reasons)
    assert not any("×当日AT" in r for r in v.reasons)


def test_first_data_day_applies_to_any_machine_via_defaults() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0201",
        date(2026, 7, 17),
        total_g=800,
        fg_new=0,
        machine_name="未知の適当な機種XYZ",
        days_since_first=1,
    )
    assert v.confidence == "medium"
    assert v.is_reset is True
    assert any("初見" in r for r in v.reasons)


def test_prev_deep_hamari_is_low_hint_only() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0202",
        date(2026, 7, 17),
        total_g=800,
        fg_new=0,
        machine_name="未知の適当な機種XYZ",
        days_since_first=5,
        prev_final_game=620,
    )
    assert v.confidence == "low"
    assert v.is_reset is False
    assert any("500" in r for r in v.reasons)


def test_ghoul_cz_first_hit_around_230_is_medium_reset() -> None:
    """リセCZ200＋前兆 → CZ初当だいたい230Gはリセ確定（medium）。"""
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0501",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="L東京喰種",
        first_cz_hit_game=230,
    )
    assert v.machine_rule_id == "tokyo_ghoul"
    assert v.confidence == "medium"
    assert v.is_reset is True
    assert any("CZ" in r for r in v.reasons)


def test_kaguya_at_ceiling_band_is_medium_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0801",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="Lかぐや様は告らせたい",
        first_at_hit_game=820,
        days_since_first=10,
    )
    assert v.machine_rule_id == "kaguya_love_war"
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_tokyo_revengers_at_ceiling_band_is_medium_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0802",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="スマスロ 東京リベンジャーズ",
        cd_kisyu="99120327",
        first_at_hit_game=900,
        days_since_first=10,
    )
    assert v.machine_rule_id == "tokyo_revengers"
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_god_eater_at_ceiling_band_is_medium_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0803",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="Lゴッドイーター リザレクション",
        first_at_hit_game=620,
        days_since_first=10,
    )
    assert v.machine_rule_id == "god_eater_resurrection"
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_toaru_index2_cz_band_is_medium_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0810",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="Lとある魔術の禁書目録2",
        cd_kisyu="99120381",
        first_cz_hit_game=230,
        days_since_first=10,
    )
    assert v.machine_rule_id == "toaru_index2"
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_koukaku_cz_band_is_medium_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0811",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="L攻殻機動隊",
        first_cz_hit_game=400,
        days_since_first=10,
    )
    assert v.machine_rule_id == "koukaku_shell"
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_takt_cz_band_is_medium_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0812",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="Lタクトオーパス デスティニー",
        first_cz_hit_game=300,
        days_since_first=10,
    )
    assert v.machine_rule_id == "takt_op_destiny"
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_gundam_uc_cz_band_is_medium_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0813",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="L機動戦士ガンダムユニコーン 覚醒DRIVE",
        first_cz_hit_game=420,
        days_since_first=10,
    )
    assert v.machine_rule_id == "gundam_unicorn_kakusei_drive"
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_sao2_cz_256_band_is_medium_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0814",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="Lソードアート・オンラインII",
        cd_kisyu="99120371",
        first_cz_hit_game=256,
        days_since_first=10,
    )
    assert v.machine_rule_id == "sao2_online2"
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_kaguya_reg_noise_does_not_auto_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0804",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="かぐや様",
        first_at_hit_game=5,
        days_since_first=10,
    )
    assert v.machine_rule_id == "kaguya_love_war"
    assert v.is_reset is False


def test_ghoul_reg_first_hit_does_not_auto_reset() -> None:
    """REG初当だけではグールのCZ帯ルールは発火しない。"""
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0501",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="L東京喰種",
        first_hit_game=5,
        first_reg_hit_game=5,
        first_cz_hit_game=None,
    )
    assert v.machine_rule_id == "tokyo_ghoul"
    assert v.is_reset is False


def test_ghoul_cz_first_hit_over_250_does_not_auto_reset() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0502",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="東京グール",
        first_cz_hit_game=280,
    )
    assert v.machine_rule_id == "tokyo_ghoul"
    assert v.confidence == "none"
    assert v.is_reset is False


def test_ghoul_late_cz_hit_keeps_first_data_day_medium() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0503",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="東京喰種",
        days_since_first=1,
        first_cz_hit_game=280,
    )
    assert v.confidence == "medium"
    assert v.is_reset is True


def test_monkey_turn_at_ceiling_band_is_low_hint_only() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0601",
        date(2026, 7, 17),
        total_g=900,
        fg_new=0,
        machine_name="LモンキーターンV",
        first_at_hit_game=520,
        days_since_first=5,
    )
    assert v.machine_rule_id == "monkey_turn_v"
    assert v.confidence == "low"
    assert v.is_reset is False
    assert any("495G" in r or "545" in r for r in v.reasons)


def test_notify_tier_main_allows_is_reset_on_first_data_day() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "1001",
        date(2026, 7, 17),
        machine_name="L東京喰種",
        cd_kisyu="99120279",
        days_since_first=1,
    )
    assert v.machine_rule_id == "tokyo_ghoul"
    assert notify_tier_for_machine(machine_key=v.machine_rule_id) == "main"
    assert is_reset_for_notify(v) is True


def test_notify_tier_sub_blocks_is_reset_even_on_first_data_day() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "1002",
        date(2026, 7, 17),
        machine_name="L革命機ヴァルヴレイヴ2",
        cd_kisyu="99120336",
        days_since_first=1,
    )
    assert v.machine_rule_id == "valvrave2"
    assert notify_tier_for_machine(machine_key=v.machine_rule_id) == "sub"
    assert v.is_reset is True
    assert is_reset_for_notify(v) is False
    assert detect_is_reset_for_notify(
        "super_dome_shinhorikawa",
        "1002",
        date(2026, 7, 17),
        machine_name="L革命機ヴァルヴレイヴ2",
        cd_kisyu="99120336",
        days_since_first=1,
    ) is False


def test_reset_judgment_uses_actual_machine_not_article_key() -> None:
    """通知路径は記事 machine_key ではなく台の実機種名/CDでリセ判定する。"""
    clear_install_date_cache()
    forced = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "1003",
        date(2026, 7, 17),
        machine_name="Lジャグラー",
        machine_key="tokyo_ghoul",
        first_cz_hit_game=230,
    )
    actual, notify = resolve_reset_for_notify(
        "super_dome_shinhorikawa",
        "1003",
        date(2026, 7, 17),
        machine_name="Lジャグラー",
        first_cz_hit_game=230,
    )
    assert forced.machine_rule_id == "tokyo_ghoul"
    assert forced.is_reset is True
    assert actual.machine_rule_id == "juggler_family"
    assert actual.is_reset is False
    assert notify is False


def test_halfwidth_katakana_machine_name_matches() -> None:
    clear_install_date_cache()
    v = detect_reset_verdict(
        "super_dome_shinhorikawa",
        "0701",
        date(2026, 7, 17),
        total_g=800,
        fg_new=0,
        machine_name="L東京ﾘﾍﾞﾝｼﾞｬｰｽ",
        cd_kisyu="99120327",
        days_since_first=1,
    )
    assert v.machine_rule_id == "tokyo_revengers"
    assert v.is_reset is True


def test_source_audit_machines_stay_non_medium_without_hist() -> None:
    """記事に短縮Gがあっても、ぱちタウン等の裏付けなしでは medium にしない。"""
    clear_install_date_cache()
    cases = [
        ("biohazard_re3", "LﾊﾞｲｵﾊｻﾞｰﾄﾞRE：3", 650, None),
        ("sengoku_otome5", "L戦国乙女5", 650, None),
        ("bigdream", "Lﾋﾞｯｸﾞﾄﾞﾘｰﾑ", 999, "99120367"),
        ("tondemo_skill", "Lとんでもスキルで異世界放浪メシ", 650, "99120386"),
        ("nangoku_sp", "L南国育ちSPECIAL", 500, None),
    ]
    for rule_id, name, hit_g, cd in cases:
        v = detect_reset_verdict(
            "super_dome_shinhorikawa",
            "0901",
            date(2026, 7, 17),
            total_g=1200,
            fg_new=0,
            machine_name=name,
            cd_kisyu=cd,
            first_at_hit_game=hit_g,
            days_since_first=10,
        )
        assert v.machine_rule_id == rule_id, name
        assert v.confidence != "medium", name
        assert v.is_reset is False, name


def test_notified_keys_roundtrip(tmp_path, monkeypatch) -> None:
    import slot_analyzer.hyena_state as state_mod

    monkeypatch.setattr(state_mod, "STATE_DIR", tmp_path)
    biz = date(2026, 7, 17)
    save_notified_keys("test_shop", biz, {"101:god_final_g_conservative"})
    loaded = load_notified_keys("test_shop", biz)
    assert loaded == {"101:god_final_g_conservative"}
