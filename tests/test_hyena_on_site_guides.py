from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, format_hyena_message
from slot_analyzer.hyena_on_site_guides import format_on_site_guide, on_site_guide_title


def test_koukaku_on_site_guide():
    ctx = MachineContext(
        cd_dai="0213",
        machine_name="スマスロ 攻殻機動隊",
        final_game=3,
        reg_through_count=2,
        diff_coins=-1838,
    )
    hits = evaluate_machine(ctx, machine_key="koukaku_shell")
    guide = format_on_site_guide(hits[0], hits)
    assert on_site_guide_title("koukaku_shell") == "攻殻現場早見"
    assert any("CZ2スルー" in line for line in guide)
    assert any("左停7回" in line for line in guide)
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    # 通知本文の「早見」見出しはオフ
    assert "\n  早見\n" not in msg and not msg.strip().endswith("早見")
    assert not any(line.strip() == "早見" for line in msg.splitlines())


def test_kaguya_on_site_guide():
    ctx = MachineContext(
        cd_dai="0496",
        machine_name="Lパチスロ かぐや様は告らせたい",
        final_game=120,
        is_reset=False,
        kaguya_reg_through=0,
        kaguya_cz_through=1,
    )
    hits = evaluate_machine(ctx, machine_key="kaguya_love_war")
    guide = format_on_site_guide(hits[0], hits)
    assert any("チャンス目" in line for line in guide)
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert not any(line.strip() == "早見" for line in msg.splitlines())


def test_kabaneri_on_site_guide():
    ctx = MachineContext(
        cd_dai="3301",
        machine_name="スマスロ 甲鉄城のカバネリ 海門決戦",
        final_game=30,
        is_shortened_proxy=False,
        kokuen_absorb_count=14,
    )
    hits = evaluate_machine(ctx, machine_key="kabaneri_kaimon")
    guide = format_on_site_guide(hits[0], hits)
    assert any("オーブ" in line for line in guide)
    assert any("城" in line for line in guide)
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert not any(line.strip() == "早見" for line in msg.splitlines())


def test_revengers_on_site_guide():
    ctx = MachineContext(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=30,
        last_nmk_status="AT",
    )
    hits = evaluate_machine(ctx, machine_key="tokyo_revengers")
    if not hits:
        return
    guide = format_on_site_guide(hits[0], hits)
    assert any("周期pt" in line for line in guide) or guide == []


def test_yoshimune_on_site_guide():
    ctx = MachineContext(cd_dai="0471", machine_name="スマスロ真打吉宗", final_game=410)
    hits = evaluate_machine(ctx, machine_key="shinuchi_yoshimune")
    guide = format_on_site_guide(hits[0], hits)
    assert guide
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert not any(line.strip() == "早見" for line in msg.splitlines())


def test_karakuri_on_site_guide():
    ctx = MachineContext(
        cd_dai="0100",
        machine_name="Lパチスロからくりサーカス2",
        final_game=600,
        reg_through_count=4,
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    if not hits:
        return
    guide = format_on_site_guide(hits[0], hits)
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert not any(line.strip() == "早見" for line in msg.splitlines())


def test_otome5_on_site_guide():
    ctx = MachineContext(cd_dai="0520", machine_name="スマスロ戦国乙女5", final_game=700)
    hits = evaluate_machine(ctx, machine_key="sengoku_otome5")
    guide = format_on_site_guide(hits[0], hits)
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert not any(line.strip() == "早見" for line in msg.splitlines())


def test_monkey_on_site_guide():
    ctx = MachineContext(
        cd_dai="0484",
        machine_name="スマスロモンキーターンⅤ",
        final_game=400,
        cd_kisyu="223100009",
    )
    hits = evaluate_machine(ctx, machine_key="monkey_turn_v")
    guide = format_on_site_guide(hits[0], hits) if hits else []
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert not any(line.strip() == "早見" for line in msg.splitlines())


def test_valvrave_title():
    assert on_site_guide_title("valvrave2") == "ヴァルヴ2現場早見"


def test_enen2_on_site_guide():
    ctx = MachineContext(
        cd_dai="0401",
        machine_name="スマスロ炎炎ノ消防隊2",
        final_game=650,
    )
    hits = evaluate_machine(ctx, machine_key="enen_fireforce2")
    assert hits
    guide = format_on_site_guide(hits[0], hits)
    assert any("600G" in line for line in guide)
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert not any(line.strip() == "早見" for line in msg.splitlines())
