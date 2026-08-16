from __future__ import annotations

from slot_analyzer.hyena_fetch import filter_models_for_machines
from slot_analyzer.parsers.ptown_parser import MachineModel


def _model(name: str, code: str) -> MachineModel:
    return MachineModel(
        machine_name=name,
        cd_kisyu=code,
        bai=4.0,
        table_numbers=("1",),
    )


def test_filter_models_keeps_code_match(monkeypatch) -> None:
    monkeypatch.setattr(
        "slot_analyzer.hyena_fetch.machine_cd_kisyu_list",
        lambda key: ["99120358"] if key == "million_god_kiseki" else [],
    )
    monkeypatch.setattr(
        "slot_analyzer.hyena_fetch._collect_patterns",
        lambda key: ["ミリオンゴッド"] if key == "million_god_kiseki" else [],
    )
    models = [
        _model("ミリオンゴッド-神々の凱旋-", "99120358"),
        _model("関係ない機種", "99999999"),
    ]
    got = filter_models_for_machines(models, ["million_god_kiseki"])
    assert len(got) == 1
    assert got[0].cd_kisyu == "99120358"


def test_filter_models_keeps_name_match_without_code(monkeypatch) -> None:
    monkeypatch.setattr(
        "slot_analyzer.hyena_fetch.machine_cd_kisyu_list",
        lambda key: [],
    )
    monkeypatch.setattr(
        "slot_analyzer.hyena_fetch._collect_patterns",
        lambda key: ["北斗", "転生"] if key == "hokuto_tenseisyo2" else [],
    )
    models = [
        _model("ぱちスロ北斗の拳 転生の章2", "111"),
        _model("ジャグラー", "222"),
    ]
    got = filter_models_for_machines(models, ["hokuto_tenseisyo2"])
    assert len(got) == 1
    assert "北斗" in got[0].machine_name


def test_filter_models_drops_unrelated(monkeypatch) -> None:
    monkeypatch.setattr(
        "slot_analyzer.hyena_fetch.machine_cd_kisyu_list",
        lambda key: ["1"],
    )
    monkeypatch.setattr(
        "slot_analyzer.hyena_fetch._collect_patterns",
        lambda key: ["ゴッド"],
    )
    models = [_model("ジャグラー", "9"), _model("ハナハナ", "8")]
    assert filter_models_for_machines(models, ["million_god_kiseki"]) == []
