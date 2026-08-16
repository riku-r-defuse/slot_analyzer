#!/usr/bin/env python3
"""Find God AT ceiling Wasaru tool URL and probe app.js."""
from __future__ import annotations

import json
import re
import urllib.request

NOTE = (
    "https://note.com/preview/n4b0c34a01248"
    "?prev_access_key=98f258bb56e938ded1ccb83d45d88b19"
)


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")


def main() -> None:
    html = fetch(NOTE)
    urls = sorted(set(re.findall(r"https://wosaru\.github\.io/[^\s\"'<>]+", html)))
    print("wosaru urls from note:")
    for u in urls:
        print(" ", u)

    # brute common god/kiseki patterns if note doesn't expose
    candidates = [
        *urls,
        "https://wosaru.github.io/",
    ]
    for base_guess in [
        "kiseki_AT",
        "milliongod_AT",
        "milliongodkiseki_AT",
        "kiseki_at",
        "godkiseki_AT",
    ]:
        candidates.append(f"https://wosaru.github.io/{base_guess}/app.js")

    # also search html for github.io links
    for u in sorted(set(re.findall(r"https://[^\s\"'<>]*github\.io[^\s\"'<>]*", html))):
        if u not in candidates:
            candidates.append(u)

    seen: set[str] = set()
    for url in candidates:
        if url in seen or not url.endswith((".io/", "app.js")) and "app.js" not in url:
            if "wosaru.github.io" in url and not url.endswith("/"):
                url = url.rstrip("/") + "/app.js"
        seen.add(url)
        if "app.js" not in url:
            continue
        try:
            text = fetch(url)
        except Exception as exc:  # noqa: BLE001
            continue
        if len(text) < 500 or '"src"' not in text:
            print(f"skip {url} ({len(text)} bytes)")
            continue
        print(f"\n=== FOUND app.js: {url} ({len(text)} bytes) ===")
        out_path = __file__.replace("probe_god_at_tool.py", "../data/hyena/tmp_god_at_app.js")
        from pathlib import Path

        Path(out_path).write_text(text, encoding="utf-8")
        entries: list[dict] = []
        for block in re.findall(r"\{[^{}]+\}", text):
            if '"src"' not in block:
                continue
            try:
                entries.append(json.loads(block))
            except json.JSONDecodeError:
                continue
        print(f"entries: {len(entries)}")
        if entries:
            print("keys:", list(entries[0].keys())[:15])
            print("sample:", entries[0])
        break
    else:
        print("\nNo app.js found yet")


if __name__ == "__main__":
    main()
