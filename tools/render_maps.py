#!/usr/bin/env python3
"""
Render the grayscale clinic maps served from GitHub Pages (docs/maps/).

For every clinic in clinics.json this writes two PNGs, each centred on the
clinic so the template's centred star lands on it:

  <slug>-og.png  TRMNL OG pane: 1-bit, Floyd–Steinberg dithered
  <slug>-x.png   TRMNL X pane at 2x density: 4 grey levels

Both cover the same ~1.5 km of ground. The star is not drawn here; the
template overlays it so it stays crisp on both devices.

Run from Pickwick when a clinic is added:  .venv/bin/python tools/render_maps.py
Tiles: OpenStreetMap standard, fetched once per clinic (a few dozen tiles).
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps
from staticmap import StaticMap

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "maps"
TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
UA = {"User-Agent": "trmnl-map-render/1.0"}

# name: (width, height, zoom) — pane size in device pixels, slightly oversized
# so object-fit: cover can crop any side without exposing an edge
VARIANTS = {
    "og": (420, 460, 15),
    "x": (940, 1320, 16),
}
CREDIT = "© OpenStreetMap contributors"


def render(lat: float, lon: float, w: int, h: int, zoom: int) -> Image.Image:
    m = StaticMap(w, h, url_template=TILES, headers=UA, tile_request_timeout=20)
    img = m.render(zoom=zoom, center=[lon, lat])
    g = ImageOps.grayscale(img.convert("RGB"))
    return g


def credit(img: Image.Image, size: int) -> None:
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", size)
    except OSError:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), CREDIT, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    # Bottom-left: the pane crops the right and bottom edges least on the OG
    x, y = 30, img.height - th - 30
    d.rectangle([x - 4, y - 4, x + tw + 4, y + th + 6], fill=255)
    d.text((x, y - box[1]), CREDIT, fill=0, font=font)


def levels(g: Image.Image, lo: int, hi: int) -> Image.Image:
    """Clip pale fills to white and dark ink to black before 1-bit dithering,
    so the OG shows roads, labels and buildings instead of uniform noise."""
    lut = [0 if v <= lo else 255 if v >= hi else (v - lo) * 255 // (hi - lo) for v in range(256)]
    return g.point(lut)


def quantise_4(g: Image.Image) -> Image.Image:
    pal = Image.new("P", (1, 1))
    pal.putpalette([0, 0, 0, 85, 85, 85, 170, 170, 170, 255, 255, 255] + [0] * 756)
    return g.convert("RGB").quantize(palette=pal, dither=Image.Dither.NONE).convert("L")


def main() -> None:
    clinics = json.loads((ROOT / "clinics.json").read_text())
    only = set(sys.argv[1:])
    OUT.mkdir(parents=True, exist_ok=True)
    for c in clinics.values():
        if only and c["slug"] not in only:
            continue
        for name, (w, h, z) in VARIANTS.items():
            g = render(c["lat"], c["lon"], w, h, z)
            if name == "og":
                credit(g, 11)
                out = levels(g, 110, 225).convert("1", dither=Image.Dither.FLOYDSTEINBERG)
            else:
                credit(g, 22)
                # Stretch the pale OSM palette so blocks and roads land on
                # different grey levels instead of all rounding to white
                g = ImageEnhance.Contrast(ImageOps.autocontrast(g, cutoff=1)).enhance(1.6)
                out = quantise_4(g)
            path = OUT / f"{c['slug']}-{name}.png"
            out.save(path, optimize=True)
            print(f"[info] {path.relative_to(ROOT)} {out.size} {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
