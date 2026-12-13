"""Shrink the console screenshots in docs/images to a README-friendly size.

Each PNG is reduced to a 256-colour palette (no dithering, so flat UI stays flat); if it is
still over the budget, it is scaled down in steps until it fits. Needs Pillow.

    python scripts/docs/optimize_pngs.py [--budget-kb 350]
"""
from __future__ import annotations

import argparse
import io
from pathlib import Path

from PIL import Image

IMAGES = Path(__file__).resolve().parents[2] / "docs" / "images"


def encode(img: Image.Image) -> bytes:
    pal = img.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT,
                                      dither=Image.Dither.NONE)
    buf = io.BytesIO()
    pal.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget-kb", type=int, default=350)
    args = ap.parse_args()
    budget = args.budget_kb * 1024
    for path in sorted(IMAGES.glob("console-*.png")):
        src = Image.open(path)
        src.load()
        width, height = src.size
        data = b""
        for scale in (1.0, 0.875, 0.75, 0.625, 0.5):
            img = src if scale == 1.0 else src.resize(
                (round(width * scale), round(height * scale)), Image.Resampling.LANCZOS)
            data = encode(img)
            if len(data) <= budget:
                break
        path.write_bytes(data)
        out = Image.open(io.BytesIO(data)).size
        print(f"{path.name}: {out[0]}x{out[1]}, {len(data) // 1024} KB")


if __name__ == "__main__":
    main()
