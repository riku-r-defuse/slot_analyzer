from slot_analyzer.parsers.ptown_hist import (
    extract_bio3_hist,
    extract_earliest_at_hit_game,
    extract_earliest_cz_hit_game,
    extract_earliest_reg_hit_game,
)


def test_bio3_fof_8g_marks_upper():
    hist = [
        {"bonusId": 3, "nmk_status": "AT/ART", "ren": 1, "game": 40, "sum_dedama": 400, "fg_end": 1},
        {"bonusId": 2, "nmk_status": "REG", "ren": 1, "game": 8, "sum_dedama": 0, "fg_end": 1},
        {"bonusId": 1, "nmk_status": "AT/ART", "ren": 1, "game": 20, "sum_dedama": 200, "fg_end": 1},
    ]
    proxy = extract_bio3_hist(hist)
    assert proxy.applicable
    assert proxy.upper_after_proxy is True
    assert proxy.ceiling_win_proxy is False


def test_bio3_high_payout_marks_upper():
    hist = [
        {
            "bonusId": 1,
            "nmk_status": "AT/ART",
            "ren": 1,
            "game": 50,
            "sum_dedama": 2500,
            "fg_end": 1,
        }
    ]
    proxy = extract_bio3_hist(hist)
    assert proxy.upper_after_proxy is True


def test_bio3_ceiling_zone_901():
    hist = [
        {
            "bonusId": 1,
            "nmk_status": "AT/ART",
            "ren": 1,
            "game": 950,
            "sum_dedama": 300,
            "fg_end": 1,
        }
    ]
    proxy = extract_bio3_hist(hist)
    assert proxy.ceiling_win_proxy is True
    assert proxy.upper_after_proxy is False


def test_bio3_normal_at_not_upper():
    hist = [
        {
            "bonusId": 2,
            "nmk_status": "AT/ART",
            "ren": 1,
            "game": 120,
            "sum_dedama": 350,
            "fg_end": 1,
        },
        {"bonusId": 1, "nmk_status": "REG", "ren": 1, "game": 80, "sum_dedama": 0, "fg_end": 1},
    ]
    proxy = extract_bio3_hist(hist)
    assert proxy.upper_after_proxy is False
    assert proxy.ceiling_win_proxy is False


def test_bio3_reg_counts_as_cz_first_hit():
    """バイオRE3: REG≈CZ。AT は AT/ART のみ。"""
    hist = [
        {"bonusId": 2, "nmk_status": "AT/ART", "ren": 1, "game": 420, "sum_dedama": 300, "fg_end": 1},
        {"bonusId": 1, "nmk_status": "REG", "ren": 1, "game": 80, "sum_dedama": 0, "fg_end": 1},
    ]
    name = "LﾊﾞｲｵﾊｻﾞｰﾄﾞRE：3"
    cd = "99120365"
    assert extract_earliest_cz_hit_game(hist, machine_name=name, cd_kisyu=cd) == 80
    assert extract_earliest_at_hit_game(hist, machine_name=name, cd_kisyu=cd) == 420
    assert extract_earliest_reg_hit_game(hist, machine_name=name, cd_kisyu=cd) == 80
    # 汎用機種では REG を CZ にしない
    assert extract_earliest_cz_hit_game(hist, machine_name="別機種", cd_kisyu="0") is None


def test_bio3_at_ignores_ren_and_loop_noise():
    """連荘中 ren>1 の AT/ART も拾い、0-10G ループは除外。"""
    hist = [
        {"bonusId": 5, "nmk_status": "REG", "ren": 5, "game": 1, "sum_dedama": 0, "fg_end": 1},
        {"bonusId": 4, "nmk_status": "AT/ART", "ren": 4, "game": 1, "sum_dedama": 200, "fg_end": 0},
        {"bonusId": 3, "nmk_status": "REG", "ren": 3, "game": 1, "sum_dedama": 0, "fg_end": 0},
        {"bonusId": 2, "nmk_status": "AT/ART", "ren": 2, "game": 480, "sum_dedama": 300, "fg_end": 0},
        {"bonusId": 1, "nmk_status": "REG", "ren": 1, "game": 160, "sum_dedama": 0, "fg_end": 0},
    ]
    name = "LﾊﾞｲｵﾊｻﾞｰﾄﾞRE：3"
    cd = "99120365"
    assert extract_earliest_at_hit_game(hist, machine_name=name, cd_kisyu=cd) == 480
    assert extract_earliest_cz_hit_game(hist, machine_name=name, cd_kisyu=cd) == 1
