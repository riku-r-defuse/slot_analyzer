from __future__ import annotations

from dataclasses import dataclass

from slot_analyzer.parsers.ptown_parser import MachineModel


@dataclass(frozen=True)
class IslandCluster:
    island_id: str
    cd_kisyu: str
    machine_name: str
    cluster_index: int
    cd_dai_list: tuple[str, ...]


@dataclass(frozen=True)
class IslandMapping:
    cd_dai: str
    island_id: str
    cd_kisyu: str
    machine_name: str
    note: str


M03_AUTO_NOTE = "m03:auto"


def cluster_dai_numbers(cd_dai_list: list[str] | tuple[str, ...]) -> list[tuple[str, ...]]:
    """台番の連続区間ごとにクラスタリングする。"""
    if not cd_dai_list:
        return []

    sorted_dai = sorted({str(cd_dai) for cd_dai in cd_dai_list}, key=int)
    clusters: list[list[str]] = []
    current = [sorted_dai[0]]

    for cd_dai in sorted_dai[1:]:
        if int(cd_dai) - int(current[-1]) == 1:
            current.append(cd_dai)
        else:
            clusters.append(current)
            current = [cd_dai]
    clusters.append(current)
    return [tuple(cluster) for cluster in clusters]


def build_island_clusters(models: list[MachineModel]) -> list[IslandCluster]:
    clusters: list[IslandCluster] = []
    for model in models:
        for index, cd_dai_list in enumerate(cluster_dai_numbers(model.table_numbers), start=1):
            clusters.append(
                IslandCluster(
                    island_id=f"{model.cd_kisyu}_{index:02d}",
                    cd_kisyu=model.cd_kisyu,
                    machine_name=model.machine_name,
                    cluster_index=index,
                    cd_dai_list=cd_dai_list,
                )
            )
    return clusters


def build_island_mappings(models: list[MachineModel]) -> list[IslandMapping]:
    mappings: list[IslandMapping] = []
    for cluster in build_island_clusters(models):
        note = f"{M03_AUTO_NOTE}|{cluster.machine_name}"
        for cd_dai in cluster.cd_dai_list:
            mappings.append(
                IslandMapping(
                    cd_dai=cd_dai,
                    island_id=cluster.island_id,
                    cd_kisyu=cluster.cd_kisyu,
                    machine_name=cluster.machine_name,
                    note=note,
                )
            )
    return mappings
