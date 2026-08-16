#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import CONFIG_DIR
from slot_analyzer.machine_spec_builder import enrich_theoretical_values


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="機種マスタの設定1/6理論値を補完する")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    machines_dir = CONFIG_DIR / "machines"
    updated = 0
    for path in sorted(machines_dir.glob("*.yaml")):
        if path.name.startswith("_") or path.name == "theoretical_presets.yaml":
            continue
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not payload.get("cd_kisyu"):
            continue
        before = yaml.safe_dump(payload, sort_keys=True)
        enriched = enrich_theoretical_values(payload)
        after = yaml.safe_dump(enriched, sort_keys=True)
        if before == after:
            continue
        updated += 1
        if not args.dry_run:
            with path.open("w", encoding="utf-8") as handle:
                yaml.safe_dump(enriched, handle, allow_unicode=True, sort_keys=False)
        print(f"UPDATED {path.name}", flush=True)
    print(f"updated={updated}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
