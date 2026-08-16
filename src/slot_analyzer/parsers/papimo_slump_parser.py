from __future__ import annotations

import io
from typing import BinaryIO

from PIL import Image

FIXED_Y_MIN = -2000
FIXED_Y_MAX = 4000
FIXED_Y_RANGE = FIXED_Y_MAX - FIXED_Y_MIN


FIXED_ZERO_Y_RATIO = 0.631


def parse_slump_png_diff(image: Image.Image | BinaryIO | bytes) -> int | None:
    """PAPIMO 固定縦軸スランプグラフPNGから終値差枚を推定する。"""
    if isinstance(image, bytes):
        image = io.BytesIO(image)
    if not isinstance(image, Image.Image):
        image = Image.open(image)
    rgb = image.convert("RGB")
    width, height = rgb.size
    if width < 100 or height < 100:
        return None

    zero_y = _detect_zero_line_y(rgb)
    if zero_y is None:
        zero_y = int(height * FIXED_ZERO_Y_RATIO)

    end_y = _detect_line_end_y(rgb)
    if end_y is None:
        return None

    plot_top = int(height * 0.11)
    plot_bottom = int(height * 0.94)
    plot_height = plot_bottom - plot_top
    if plot_height <= 0:
        return None

    diff = round((zero_y - end_y) * FIXED_Y_RANGE / plot_height)
    return diff


def _detect_zero_line_y(image: Image.Image) -> int | None:
    width, height = image.size
    best: tuple[int, int] | None = None
    x_start = int(width * 0.10)
    x_end = int(width * 0.92)

    for y in range(int(height * 0.08), int(height * 0.92)):
        bright = 0
        for x in range(x_start, x_end):
            red, green, blue = image.getpixel((x, y))
            if red > 210 and green > 210 and blue > 210:
                bright += 1
        if bright < (x_end - x_start) * 0.25:
            continue
        if best is None or bright > best[0]:
            best = (bright, y)

    return best[1] if best else None


def _detect_line_end_y(image: Image.Image) -> int | None:
    width, height = image.size
    red_points: list[tuple[int, int]] = []
    for y in range(int(height * 0.08), int(height * 0.95)):
        for x in range(int(width * 0.08), int(width * 0.92)):
            red, green, blue = image.getpixel((x, y))
            if red > 170 and green < 90 and blue < 90 and red > green + 60:
                red_points.append((x, y))

    if not red_points:
        return None

    max_x = max(point[0] for point in red_points)
    tail = [y for x, y in red_points if x >= max_x - 4]
    if not tail:
        return None
    tail.sort()
    return tail[len(tail) // 2]
