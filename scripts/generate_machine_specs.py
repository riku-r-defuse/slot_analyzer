#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import CONFIG_DIR, load_config
from slot_analyzer.machine_spec_builder import (
    PtownMachineRef,
    build_minimal_spec_payload,
    enrich_theoretical_values,
    extract_m05_toku_meta,
    find_ptown_candidates,
    pick_best_ptown_match,
)
from slot_analyzer.pscube_client import CurlCffiClient, build_machine_page_urls, build_pscube_urls
from slot_analyzer.scrapers.ptown import PtownScraper

REFERENCE_SHOPS = ("super_dome_shinhorikawa", "king_kawaramachi")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ぱちタウン m03/m05 から機種マスタと PAPIMO 紐付けを生成する",
    )
    parser.add_argument("--target-shop", default="entertainment_omega_teramachi")
    parser.add_argument("--reference-shop", default=None)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def load_target_machines(sqlite_path: Path, shop_key: str) -> list[tuple[str, str]]:
    with sqlite3.connect(sqlite_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT machine_name, cd_kisyu
            FROM ptown_machine_daily
            WHERE shop_key = ?
            ORDER BY machine_name
            """,
            (shop_key,),
        ).fetchall()
    return [(row[0], row[1]) for row in rows]


def write_yaml(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    target = config.shops.get(args.target_shop)
    if target is None:
        print("Unknown shop key", file=sys.stderr)
        return 1

    reference_keys = (
        (args.reference_shop,)
        if args.reference_shop
        else REFERENCE_SHOPS
    )
    ptown_models: list[PtownMachineRef] = []
    client = None
    primary_shop_url = ""
    for reference_key in reference_keys:
        reference = config.shops.get(reference_key)
        if reference is None or reference.ptown is None or not reference.ptown.has_machine_data:
            print(f"SKIP reference without machine data: {reference_key}", flush=True)
            continue
        ptown_scraper = PtownScraper(config, reference)
        if client is None:
            client = ptown_scraper._client  # noqa: SLF001
            primary_shop_url = reference.ptown.shop_url
        for model in ptown_scraper.fetch_machine_models():
            ptown_models.append(
                PtownMachineRef(
                    machine_name=model.machine_name,
                    cd_kisyu=model.cd_kisyu,
                    bai=model.bai,
                )
            )

    if client is None:
        print("No reference shop with pscube machine data", file=sys.stderr)
        return 1

    target_machines = load_target_machines(config.storage.sqlite_path, target.key)
    machines_dir = CONFIG_DIR / "machines"
    papimo_map: dict[str, str] = {}
    papimo_names: dict[str, str] = {}
    created = 0
    skipped = 0
    unmatched: list[str] = []

    for omega_name, papimo_cd_kisyu in target_machines:
        candidates = find_ptown_candidates(omega_name, ptown_models)
        match = pick_best_ptown_match(omega_name, candidates)
        if match is None:
            spec_payload = enrich_theoretical_values(
                {
                    "cd_kisyu": papimo_cd_kisyu,
                    "name": omega_name,
                    "machine_type": None,
                    "indicators": None,
                    "min_games": 2000,
                    "theoretical": {},
                }
            )
            out_path = machines_dir / f"{papimo_cd_kisyu}.yaml"
            if not args.dry_run:
                write_yaml(out_path, spec_payload)
            created += 1
            unmatched.append(omega_name)
            print(f"PRESET {omega_name} papimo={papimo_cd_kisyu}", flush=True)
            continue

        reference = next(
            shop
            for shop_key, shop in config.shops.items()
            if shop_key in reference_keys
            and shop.ptown is not None
            and shop.ptown.has_machine_data
            and shop.ptown.pscube_uid
        )
        pscube_uid = reference.ptown.pscube_uid  # type: ignore[union-attr]
        view_url, data_url = build_machine_page_urls(
            pscube_uid,
            machine_name=match.machine_name,
            bai=match.bai,
        )
        client.get(view_url, headers={"Referer": primary_shop_url})
        payload = client.get(
            data_url,
            headers={"Referer": view_url, "X-Requested-With": "XMLHttpRequest"},
        ).json()
        toku_meta = extract_m05_toku_meta(payload)
        if toku_meta.toku_max is None:
            skipped += 1
            print(f"SKIP no toku_max: {omega_name} -> {match.machine_name}", flush=True)
            continue

        spec_payload = build_minimal_spec_payload(
            cd_kisyu=match.cd_kisyu,
            name=omega_name,
            toku_meta=toku_meta,
        )
        out_path = machines_dir / f"{match.cd_kisyu}.yaml"
        if out_path.exists():
            existing = yaml.safe_load(out_path.read_text(encoding="utf-8")) or {}
            if existing.get("theoretical"):
                spec_payload["theoretical"] = {
                    **existing.get("theoretical", {}),
                    **spec_payload.get("theoretical", {}),
                }
                spec_payload["machine_type"] = existing.get(
                    "machine_type",
                    spec_payload["machine_type"],
                )
                spec_payload["indicators"] = existing.get(
                    "indicators",
                    spec_payload["indicators"],
                )
            spec_payload = enrich_theoretical_values(spec_payload)

        papimo_map[papimo_cd_kisyu] = match.cd_kisyu
        papimo_names[papimo_cd_kisyu] = omega_name
        if not args.dry_run:
            write_yaml(out_path, spec_payload)
        created += 1
        print(
            f"OK {omega_name} papimo={papimo_cd_kisyu} pscube={match.cd_kisyu} "
            f"max={toku_meta.toku_max}",
            flush=True,
        )

    map_payload = {
        "papimo_cd_kisyu_to_pscube_cd_kisyu": papimo_map,
        "papimo_cd_kisyu_to_machine_name": papimo_names,
    }
    if not args.dry_run:
        write_yaml(CONFIG_DIR / "papimo_kisyu_map.yaml", map_payload)

    print(f"created={created} skipped={skipped} unmatched={len(unmatched)}", flush=True)
    for name in unmatched:
        print(f"UNMATCHED {name}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
