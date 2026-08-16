#!/usr/bin/env python3
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from slot_analyzer.minrepo_match import machine_names_match

PROJECT = Path(__file__).resolve().parents[1]
omega = [
    row[0]
    for row in sqlite3.connect(PROJECT / "data/slot_analyzer.db").execute(
        """
        SELECT DISTINCT machine_name
        FROM ptown_machine_daily
        WHERE shop_key = 'entertainment_omega_teramachi'
        ORDER BY machine_name
        """
    )
]

payload = json.loads((PROJECT / "_ptown_samples/m03-002.json").read_text(encoding="utf-8"))
shin_models = [
    (str(item["nmk_kisyu"]), str((item.get("cd_kisyu") or [""])[0]))
    for item in payload.get("Ki", [])
    if int(item.get("cd_ps", 0)) == 2
]

matched: list[tuple[str, str, str, int]] = []
unmatched: list[str] = []
for om in omega:
    hits = [(name, cd) for name, cd in shin_models if machine_names_match(om, name)]
    if hits:
        matched.append((om, hits[0][0], hits[0][1], len(hits)))
    else:
        unmatched.append(om)

print(f"omega={len(omega)} shin={len(shin_models)} matched={len(matched)} unmatched={len(unmatched)}")
print("--- unmatched ---")
for name in unmatched:
    print(name)
print("--- ambiguous ---")
for om, hit, cd, n in matched:
    if n > 1:
        print(om, "->", n, "hits", hit, cd)

# check m05 toku0.max availability for matched cd_kisyu
m05 = json.loads((PROJECT / "_ptown_samples/m05-003_0.json").read_text(encoding="utf-8"))
sample_max = None
for table in m05.get("Dai", []):
    d0 = table.get("D0") or {}
    toku = d0.get("toku0") or {}
    if toku.get("max"):
        sample_max = toku
        break
print("sample toku0", sample_max)

# rows coverage if matched names only
conn = sqlite3.connect(PROJECT / "data/slot_analyzer.db")
matched_names = {m[0] for m in matched}
rows = conn.execute(
    """
    SELECT machine_name, COUNT(*)
    FROM ptown_machine_daily
    WHERE shop_key = 'entertainment_omega_teramachi'
    GROUP BY machine_name
    """
).fetchall()
cover = sum(n for name, n in rows if name in matched_names)
print(f"row coverage by name match: {cover}/{sum(n for _,n in rows)}")
