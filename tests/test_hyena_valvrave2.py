from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, load_hyena_rules
from slot_analyzer.hyena_on_site_guides import (
    format_on_site_guide,
    on_site_guide_title,
)
from slot_analyzer.hyena_eval import HyenaHit


MACHINE = "valvrave2"
NAME_V2 = "Lパチスロ 革命機ヴァルヴレイヴ2"
NAME_V2_HALF = "L革命機ｳﾞｧﾙｳﾞﾚｲｳﾞ2"
NAME_V1 = "L革命機ｳﾞｧﾙｳﾞﾚｲｳﾞ"


def test_valvrave2_no_auto_notify():
    ctx = MachineContext(
        cd_dai="0531",
        machine_name=NAME_V2,
        final_game=200,
        reg_through_count=0,
        cd_kisyu="225090005",
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert hits == []


def test_valvrave2_in_merged_rules():
    cfg = load_hyena_rules()
    assert MACHINE in (cfg.get("machines") or {})
    entry = cfg["machines"][MACHINE]
    assert "225090005" in (entry.get("cd_kisyu_any") or [entry.get("cd_kisyu")])
    assert any("マギウス" in (a.get("title") or "") for a in entry.get("articles") or [])


def test_valvrave2_name_not_v1():
    ctx = MachineContext(cd_dai="0247", machine_name=NAME_V1, final_game=100, cd_kisyu="99120103")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert hits == []


def test_valvrave2_on_site_guide():
    # 自動ヒット無しでも現場早見関数はチェックリストを返す
    head = type(
        "H",
        (),
        {"machine_key": MACHINE, "cd_dai": "0531", "final_game": 100},
    )()
    guide = format_on_site_guide(head, [])
    assert on_site_guide_title(MACHINE) == "ヴァルヴ2現場早見"
    assert any("マギウス" in line for line in guide)
    assert any("70G" in line for line in guide)
    assert any("自動通知なし" in line for line in guide)
