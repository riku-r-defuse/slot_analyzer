#!/usr/bin/env python3
from __future__ import annotations

import io
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from PIL import Image

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

OUT = PROJECT_ROOT / "_probe_detail" / "papimo_slp_1041.png"
config = load_config()
client = CurlCffiClient(config.scraping)
url = "https://papimo.jp/h/slp/00061922/1041/226060006/20260713/43/0/18.png"
resp = client.get(url)
OUT.write_bytes(resp.content)
img = Image.open(io.BytesIO(resp.content))
print("size", img.size, "mode", img.mode)
# sample right side column pixels average
w, h = img.size
right = img.crop((w - 40, 0, w, h))
right.save(PROJECT_ROOT / "_probe_detail" / "papimo_slp_1041_right.png")
# find non-background pixels on right edge strip
pixels = list(img.getdata())
print("first pixels", pixels[:10])
