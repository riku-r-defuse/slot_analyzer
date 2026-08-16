from slot_analyzer.machine_spec_builder import enrich_theoretical_values


def test_enrich_juggler_adds_setting1_probabilities() -> None:
    payload = {
        "cd_kisyu": "99120312",
        "name": "ネオアイムジャグラーEX",
        "machine_type": "bb_rb",
        "indicators": ["combined_prob", "bb_prob", "reg_prob"],
        "min_games": 2000,
        "theoretical": {
            1: {"toku_max": 69.0},
            6: {"bb": 229, "reg": 268, "combined": 127},
        },
    }
    enriched = enrich_theoretical_values(payload)
    assert enriched["theoretical"][1]["bb"] == 364.0
    assert abs(enriched["theoretical"][1]["combined"] - 202.2) < 0.5


def test_enrich_at_derives_setting6_toku_max() -> None:
    payload = {
        "cd_kisyu": "99120358",
        "name": "スマスロ ミリオンゴッド-神々の軌跡-",
        "machine_type": "at",
        "indicators": ["toku_ratio", "combined_prob", "reg_prob"],
        "min_games": 2000,
        "theoretical": {1: {"toku_max": 59.0}},
    }
    enriched = enrich_theoretical_values(payload)
    assert enriched["theoretical"][1]["combined"] == 533.0
    assert enriched["theoretical"][6]["combined"] == 295.0
    assert enriched["theoretical"][6]["toku_max"] == 33.0


def test_enrich_kaguya_preset() -> None:
    payload = {
        "cd_kisyu": "224080002",
        "name": "Lパチスロ かぐや様は告らせたい",
        "machine_type": "at",
        "min_games": 2000,
        "theoretical": {},
    }
    enriched = enrich_theoretical_values(payload)
    assert enriched["theoretical"][1]["combined"] == 362.0
    assert enriched["theoretical"][6]["combined"] == 335.0
