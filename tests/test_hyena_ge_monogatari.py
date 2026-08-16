from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine


def test_ge_normal_590_and_700():
    shallow = MachineContext(
        cd_dai="100",
        machine_name="Lゴッドイーター リザレクション",
        final_game=590,
        cd_kisyu="99120230",
    )
    deep = MachineContext(
        cd_dai="101",
        machine_name="Lゴッドイーター リザレクション",
        final_game=700,
        cd_kisyu="99120230",
    )
    shallow_ids = {h.rule_id for h in evaluate_machine(shallow, machine_key="god_eater_resurrection")}
    deep_ids = {h.rule_id for h in evaluate_machine(deep, machine_key="god_eater_resurrection")}
    assert "ge_gap_590" in shallow_ids
    assert "ge_gap_700" not in shallow_ids
    assert "ge_gap_590" in deep_ids
    assert "ge_gap_700" in deep_ids


def test_ge_reset_and_kakenuke():
    reset = MachineContext(
        cd_dai="100",
        machine_name="Lゴッドイーター リザレクション",
        final_game=180,
        cd_kisyu="99120230",
        is_reset=True,
    )
    kakenuke = MachineContext(
        cd_dai="101",
        machine_name="Lゴッドイーター リザレクション",
        final_game=180,
        cd_kisyu="99120230",
        prev_at_payout_proxy=40,
    )
    normal = MachineContext(
        cd_dai="102",
        machine_name="Lゴッドイーター リザレクション",
        final_game=180,
        cd_kisyu="99120230",
        prev_at_payout_proxy=400,
    )
    reset_ids = {h.rule_id for h in evaluate_machine(reset, machine_key="god_eater_resurrection")}
    kake_ids = {h.rule_id for h in evaluate_machine(kakenuke, machine_key="god_eater_resurrection")}
    normal_ids = {h.rule_id for h in evaluate_machine(normal, machine_key="god_eater_resurrection")}
    assert "ge_reset_180" in reset_ids
    assert "ge_kakenuke_170" in kake_ids
    assert "ge_reset_180" not in normal_ids
    assert "ge_kakenuke_170" not in normal_ids


def test_ge_prev970_zone100():
    hit = MachineContext(
        cd_dai="100",
        machine_name="Lゴッドイーター リザレクション",
        final_game=80,
        cd_kisyu="99120230",
        prev_at_payout_proxy=1000,
    )
    miss = MachineContext(
        cd_dai="101",
        machine_name="Lゴッドイーター リザレクション",
        final_game=200,
        cd_kisyu="99120230",
        prev_at_payout_proxy=1000,
    )
    hit_ids = {h.rule_id for h in evaluate_machine(hit, machine_key="god_eater_resurrection")}
    miss_ids = {h.rule_id for h in evaluate_machine(miss, machine_key="god_eater_resurrection")}
    assert "ge_prev970_zone100" in hit_ids
    assert "ge_prev970_zone100" not in miss_ids


def test_monogatari_ceiling_and_reset():
    gap = MachineContext(
        cd_dai="100",
        machine_name="L化物語",
        final_game=600,
        cd_kisyu="99120339",
    )
    reset = MachineContext(
        cd_dai="101",
        machine_name="L化物語",
        final_game=200,
        cd_kisyu="99120339",
        is_reset=True,
    )
    zone = MachineContext(
        cd_dai="102",
        machine_name="L化物語",
        final_game=300,
        cd_kisyu="99120339",
    )
    gap_ids = {h.rule_id for h in evaluate_machine(gap, machine_key="monogatari")}
    reset_ids = {h.rule_id for h in evaluate_machine(reset, machine_key="monogatari")}
    zone_ids = {h.rule_id for h in evaluate_machine(zone, machine_key="monogatari")}
    assert "mono_gap_550" in gap_ids
    assert "mono_gap_600" in gap_ids
    assert "mono_gap_750" not in gap_ids
    assert "mono_reset_150" in reset_ids
    assert "mono_reset_200" in reset_ids
    assert "mono_cz_zone_280" in zone_ids
    assert "mono_gap_550" not in zone_ids
