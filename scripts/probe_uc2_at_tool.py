#!/usr/bin/env python3
"""Probe UC2 AT tool app.js entries and keys."""
from __future__ import annotations

import json
import re
import urllib.request

URL = "https://wosaru.github.io/unicornkakusei_AT_UNebTWMXcwWWUuTw_20260605/app.js"


def main() -> None:
    text = urllib.request.urlopen(URL, timeout=30).read().decode("utf-8")
    chunk = text.split("const data = [", 1)[1].split("];", 1)[0]
    entries: list[dict] = []
    for block in re.findall(r"\{[^{}]+\}", chunk):
        try:
            entries.append(json.loads(block))
        except json.JSONDecodeError:
            continue
    print(f"entries: {len(entries)}")
    if entries:
        print("keys:", sorted(entries[0].keys()))
    # unique values per key
    keys = set()
    for e in entries:
        keys.update(e.keys())
    for k in sorted(keys):
        if k == "src":
            continue
        vals = sorted({str(e.get(k, "")) for e in entries})
        print(f"\n{k} ({len(vals)}):")
        for v in vals[:15]:
            print(f"  {v}")
        if len(vals) > 15:
            print(f"  ... +{len(vals)-15} more")


if __name__ == "__main__":
    main()
