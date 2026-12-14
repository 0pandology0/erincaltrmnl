# Notes

## How it runs

- `fetch.py` runs on memento-mori every 30 min (launchd
  `com.mementomori.erincaltrmnl`, :12 and :42, offset from trmnl3layer).
  Deploy with `deploy/deploy.sh`. Secrets live in
  `~/Services/erincaltrmnl/.env` on that host, never in the repo (see
  `.env.example`).
- Shifts come from the "Erin Work" calendar through the calendarapp MCP server
  behind memento-mori's local mcp-gateway, the same path trmnl3layer uses.
  All-day entries (POST CALL, PTO) and events without a location are not
  shifts and are skipped.
- `template.html` is pasted into the TRMNL private plugin's markup editor
  (Full layout) by hand. The repo copy is the source of truth. One template
  serves both devices: the base styles target the OG and `.screen--lg` / `lg:`
  modifiers target the X.
- The map follows the top card (the live shift, or else the next one). Maps
  are static PNGs in `docs/maps/`, served by GitHub Pages at `MAP_BASE_URL`.

## Adding a clinic

1. Add the address to `clinics.json`. The key is the street line in
   lowercase, e.g. `"300 halket st"`. Look up lat/lon on
   openstreetmap.org (right-click → "Show address").
2. `.venv/bin/python tools/render_maps.py <slug>` renders `<slug>-og.png`
   (4 greys, 1x) and `<slug>-x.png` (4 greys, 2x).
3. Commit and push so Pages serves the maps, then `deploy/deploy.sh` so the
   fetcher knows the address.

Until then the card still shows, and the map pane reads "No map for this
address". The fetch log warns with the unknown key.

## Previews

`.venv/bin/python tools/preview.py [scenario ...]` renders the template for
both devices from `fixtures/events-dec-2026.json` (a saved `calendar_list_events`
result, gitignored because it is Erin's real schedule) into `.cache/preview/`. It
downloads the TRMNL framework into `.cache/fw/` on first run.

- The framework scales `.screen` by `--pixel-ratio` itself, so the X shot is a
  1872×1404 window at scale 1. It is not 1040×780 at 1.8.
- Lil TRMNL is the 2-bit OG (`og_plus`: `screen--ogv2 screen--2bit`). OG maps
  are shown 1:1 (`object-fit: none`) so their pixels aren't resampled.
- The physical X may render labels in TRMNL's pixel fonts (see trmnl3layer
  NOTES.md), so photo-check the device after layout changes.

## Map caveat

West Mifflin (275 Clairton Blvd) geocoded to the street, not the building, so
its star may be a few hundred metres off. Correct the lat/lon in
`clinics.json` and re-render if it matters.
