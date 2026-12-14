#!/usr/bin/env python3
"""
Render template.html for the TRMNL OG and X locally and screenshot it.

Builds payloads with fetch.build_payload from fixtures/events-dec-2026.json
at several moments, renders the Liquid markup inside the TRMNL framework
(cached in .cache/fw), and screenshots it with headless Chromium. The OG
shot is reduced to 4 greys (2-bit OG) and the X shot reduced to 16 greys to
approximate the panels. Maps load from docs/ instead of GitHub Pages.

  .venv/bin/python tools/preview.py [OUT_DIR] [scenario ...]

Labels render in the framework's fonts here; the physical X may swap in its
pixel faces (see trmnl3layer NOTES.md), so photo-check the device too.
"""

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import requests
from liquid import parse
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import fetch  # noqa: E402

FW = ROOT / ".cache" / "fw"
FW_BASE = "https://trmnl.com"
CHROMIUM = "/Applications/Chromium.app/Contents/MacOS/Chromium"

SCREENS = {
    "og": ("screen screen--ogv2 screen--md screen--density-1x screen--2bit screen--landscape", 800, 480, 1),
    "x":  ("screen screen--v2 screen--lg screen--density-2x screen--4bit screen--landscape", 1872, 1404, 1),  # framework scales .screen by 1.8
}

# name: (now, events transform)
SCENARIOS = {
    "active-day":    ("2026-12-14T07:45", None),   # Day Call live; two shifts tomorrow
    "today-later":   ("2026-12-15T09:00", None),   # clinic this afternoon, night call tonight
    "active-night":  ("2026-12-15T22:00", None),   # overnight call live
    "days-away":     ("2026-12-19T12:00", None),
    "one-shift":     ("2026-12-24T12:00", None),
    "unknown-site":  ("2026-12-14T07:45", "unknown"),
}


def ensure_framework() -> None:
    css = FW / "plugins.css"
    if css.exists():
        return
    FW.mkdir(parents=True, exist_ok=True)
    print("[info] downloading TRMNL framework into .cache/fw", file=sys.stderr)
    text = requests.get(f"{FW_BASE}/css/latest/plugins.css", timeout=60).text
    (FW / "plugins.js").write_text(requests.get(f"{FW_BASE}/js/latest/plugins.js", timeout=60).text)
    for path in sorted(set(re.findall(r'url\("(/fonts/[^"]+)"\)', text))):
        dest = FW / path.lstrip("/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(FW_BASE + path, timeout=60)
        if r.ok:
            dest.write_bytes(r.content)
    css.write_text(text.replace('url("/fonts/', 'url("fonts/'))


def payload_for(now_s: str, transform: str | None) -> dict:
    raw = json.loads((ROOT / "fixtures" / "events-dec-2026.json").read_text())
    if transform == "unknown":
        for ev in raw:
            if ev.get("location", "").startswith("300 Halket"):
                ev["location"] = "4401 Penn Ave, Pittsburgh, PA 15224"
                ev["title"] = "Children's — Consult"
    now = datetime.fromisoformat(now_s).replace(tzinfo=fetch.TZ)
    vars_ = fetch.build_payload(now, raw)["merge_variables"]
    vars_["base"] = (ROOT / "docs").as_uri()
    return vars_


def page(markup: str, classes: str) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="{(FW / 'plugins.css').as_uri()}">
<script src="{(FW / 'plugins.js').as_uri()}"></script>
<style>html,body{{margin:0;padding:0}}</style>
</head><body class="environment trmnl">
<div class="{classes}"><div class="view view--full">{markup}</div></div>
</body></html>"""


def shoot(html: Path, png: Path, w: int, h: int, dpr: float) -> None:
    subprocess.run([
        CHROMIUM, "--headless=new", "--hide-scrollbars", "--allow-file-access-from-files",
        f"--window-size={w},{h}", f"--force-device-scale-factor={dpr}",
        "--virtual-time-budget=4000", f"--screenshot={png}", html.as_uri(),
    ], check=True, capture_output=True)


def panelise(png: Path, screen: str) -> None:
    img = Image.open(png).convert("L")
    if screen == "og":  # OG (2-bit): 4 greys
        img = img.point(lambda v: round(v / 85) * 85)
    else:
        img = img.point(lambda v: round(v / 17) * 17)
    img.save(png)


def main() -> None:
    args = sys.argv[1:]
    out = Path(args.pop(0)) if args and not args[0] in SCENARIOS else ROOT / ".cache" / "preview"
    names = args or list(SCENARIOS)
    out.mkdir(parents=True, exist_ok=True)
    ensure_framework()
    tpl = parse((ROOT / "template.html").read_text())
    for name in names:
        now_s, transform = SCENARIOS[name]
        markup = tpl.render(payload_for(now_s, transform))
        for screen, (classes, w, h, dpr) in SCREENS.items():
            html = out / f"{name}-{screen}.html"
            png = out / f"{name}-{screen}.png"
            html.write_text(page(markup, classes))
            shoot(html, png, w, h, dpr)
            panelise(png, screen)
            print(f"[info] {png}")


if __name__ == "__main__":
    main()
