#!/usr/bin/env python3
from __future__ import annotations

import io
from collections import defaultdict

from PIL import Image

from slot_analyzer.parsers.papimo_slump_parser import parse_slump_png_diff

PNG = "_probe_detail/papimo_slp_1041.png"
img = Image.open(PNG).convert("RGB")
w, h = img.size
reds: list[tuple[int, int]] = []
for y in range(h):
    for x in range(w):
        r, g, b = img.getpixel((x, y))
        if r > 180 and g < 80 and b < 80:
            reds.append((x, y))
print("red pixels", len(reds))
if reds:
    max_x = max(x for x, _ in reds)
    right = [(x, y) for x, y in reds if x >= max_x - 5]
    avg_y = sum(y for _, y in right) / len(right)
    print("max_x", max_x, "right cluster avg_y", avg_y, "min_y", min(y for _, y in right), "max_y", max(y for _, y in right))

parsed = parse_slump_png_diff(img)
print("parsed diff", parsed)
