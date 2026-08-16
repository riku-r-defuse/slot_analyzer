from __future__ import annotations

from slot_analyzer.island_cluster import (
    build_island_clusters,
    build_island_mappings,
    cluster_dai_numbers,
)


def test_cluster_dai_numbers_single_block() -> None:
    assert cluster_dai_numbers(["0601", "0602", "0603"]) == [("0601", "0602", "0603")]


def test_cluster_dai_numbers_with_gap() -> None:
    assert cluster_dai_numbers(["0686", "0687", "0688", "0700", "0701"]) == [
        ("0686", "0687", "0688"),
        ("0700", "0701"),
    ]


def test_build_island_clusters() -> None:
    from slot_analyzer.parsers.ptown_parser import MachineModel

    models = [
        MachineModel(
            machine_name="L炎炎ノ消防隊2",
            cd_kisyu="99120349",
            bai=21.7,
            table_numbers=("0610", "0611", "0612"),
        )
    ]
    clusters = build_island_clusters(models)
    assert len(clusters) == 1
    assert clusters[0].island_id == "99120349_01"
    assert clusters[0].cd_dai_list == ("0610", "0611", "0612")


def test_build_island_mappings_note() -> None:
    from slot_analyzer.parsers.ptown_parser import MachineModel

    models = [
        MachineModel(
            machine_name="L炎炎ノ消防隊2",
            cd_kisyu="99120349",
            bai=21.7,
            table_numbers=("0610", "0612"),
        )
    ]
    mappings = build_island_mappings(models)
    assert len(mappings) == 2
    assert mappings[0].island_id == "99120349_01"
    assert mappings[1].island_id == "99120349_02"
    assert mappings[0].note.startswith("m03:auto|")
