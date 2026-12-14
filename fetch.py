#!/usr/bin/env python3
"""
Erin's work schedule on TRMNL – data fetcher.

Reads the next three shifts from the "Erin Work" calendar and POSTs them to
the TRMNL private-plugin webhook. The template shows them as three cards
beside a map of the next (or current) shift's clinic.

Runs every 30 min on memento-mori via launchd (see deploy/). Calendar events
come from the calendarapp MCP server behind memento-mori's local mcp-gateway.
Maps are pre-rendered PNGs on GitHub Pages (tools/render_maps.py).

Env vars:
  TRMNL_WEBHOOK_UUID     required  – plugin UUID from dashboard Webhook URL
  MAP_BASE_URL           required  – Pages root serving maps/<slug>-{og,x}.png
  WORK_CALENDAR          optional  – calendar name (default: Erin Work)
  CAL_GATEWAY_URL        optional  – calendar MCP endpoint (default: local gateway)
  CAL_GATEWAY_TOKEN_FILE optional  – bearer token file (default: gateway's .token)

Testing:
  fetch.py --dry-run                         print the payload, don't POST
  fetch.py --events FILE [--now ISO]         use a saved calendar_list_events
                                             result instead of the gateway
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

# ── Config ───────────────────────────────────────────────────────────────────

WEBHOOK_UUID = os.environ.get("TRMNL_WEBHOOK_UUID", "")
WEBHOOK_URL  = f"https://usetrmnl.com/api/custom_plugins/{WEBHOOK_UUID}"
MAP_BASE_URL = os.environ.get("MAP_BASE_URL", "").rstrip("/")

CAL_GATEWAY_URL = os.environ.get("CAL_GATEWAY_URL", "http://127.0.0.1:8765/calendar/mcp")
CAL_GATEWAY_TOKEN_FILE = os.environ.get(
    "CAL_GATEWAY_TOKEN_FILE", str(Path.home() / "LocalLLM/mcp-gateway/.token")
)
WORK_CALENDAR = os.environ.get("WORK_CALENDAR", "Erin Work")

TZ          = ZoneInfo("America/New_York")
CARDS       = 3    # shift cards on screen
LOOKAHEAD_D = 21   # days of calendar to search for the next CARDS shifts
CLINICS     = json.loads((Path(__file__).resolve().parent / "clinics.json").read_text())


# ── Calendar gateway (shared with trmnl3layer) ───────────────────────────────

def _mcp_result(r: requests.Response) -> dict:
    """Pull the JSON-RPC message out of a Streamable HTTP response (JSON or SSE)."""
    r.raise_for_status()
    # text/event-stream arrives without a charset, and requests would fall back
    # to ISO-8859-1 for text/* — mangling any non-ASCII in event titles.
    r.encoding = "utf-8"
    if r.headers.get("content-type", "").startswith("text/event-stream"):
        for line in r.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:])
        raise ValueError("empty SSE response from calendar gateway")
    return r.json()


def call_calendar_tool(name: str, arguments: dict) -> object:
    """Call one tool on the calendar MCP server: initialize, then tools/call."""
    token = Path(CAL_GATEWAY_TOKEN_FILE).read_text().strip()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    init = requests.post(CAL_GATEWAY_URL, headers=headers, timeout=30, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "erincaltrmnl", "version": "1"}},
    })
    _mcp_result(init)
    if sid := init.headers.get("mcp-session-id"):
        headers["Mcp-Session-Id"] = sid
    requests.post(CAL_GATEWAY_URL, headers=headers, timeout=30,
                  json={"jsonrpc": "2.0", "method": "notifications/initialized"})

    msg = _mcp_result(requests.post(CAL_GATEWAY_URL, headers=headers, timeout=60, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }))
    if "error" in msg:
        raise RuntimeError(f"{name}: {msg['error'].get('message')}")
    result = msg["result"]
    text = result["content"][0]["text"]
    if result.get("isError"):
        raise RuntimeError(f"{name}: {text}")
    return json.loads(text)


# ── Shifts → cards ───────────────────────────────────────────────────────────

def clinic_key(location: str) -> str:
    """'300 Halket St, Pittsburgh, PA 15213' → '300 halket st'."""
    return re.sub(r"\s+", " ", location.split(",")[0]).strip().lower()


def short_address(location: str) -> str:
    """Street and town, without state and ZIP: '300 Halket St, Pittsburgh'."""
    parts = [p.strip() for p in location.split(",") if p.strip()]
    return ", ".join(parts[:2])


def fmt_time(t: datetime) -> str:
    return t.strftime("%-I:%M") + ("a" if t.hour < 12 else "p")


def countdown(start: datetime, end: datetime, now: datetime) -> tuple[str, int]:
    """Card tag and active flag, counted in calendar days in TZ."""
    if start <= now < end:
        return "Now", 1
    days = (start.date() - now.date()).days
    if days == 0:
        mins = int((start - now).total_seconds() // 60)
        return (f"Today · in {mins // 60}h" if mins >= 60 else f"Today · in {mins}m"), 0
    if days == 1:
        return "Tomorrow", 0
    return f"{days} Days away", 0


def shift_cards(raw: list[dict], now: datetime) -> list[dict]:
    """The next CARDS timed shifts that haven't ended, one card per shift.

    All-day entries (POST CALL, PTO) and events without a location aren't
    shifts, so they're skipped.
    """
    shifts = []
    for ev in raw:
        if ev.get("all_day") or not (ev.get("location") or "").strip():
            continue
        if ev.get("calendar_name", WORK_CALENDAR).strip() != WORK_CALENDAR:
            continue
        # Times are local wall-clock on memento-mori (same zone as TZ)
        start = datetime.fromisoformat(ev["start"]).replace(tzinfo=TZ)
        end   = datetime.fromisoformat(ev["end"]).replace(tzinfo=TZ)
        if end <= now:
            continue
        shifts.append((start, end, ev))
    shifts.sort(key=lambda s: s[0])

    cards = []
    for start, end, ev in shifts[:CARDS]:
        cd, act = countdown(start, end, now)
        tm = f"{fmt_time(start)} – {fmt_time(end)}"
        if end.date() > start.date():
            tm += " (+1)"
        cards.append({
            "ti":  (ev["title"] or "Shift")[:28],
            "ad":  short_address(ev["location"])[:40],
            "tm":  tm,
            "dw":  start.strftime("%a"),
            "dt":  start.strftime("%b %-d"),
            "cd":  cd,
            "act": act,
            "k":   clinic_key(ev["location"]),
        })
    return cards


def fetch_raw_events(now: datetime) -> list[dict]:
    return call_calendar_tool("calendar_list_events", {
        "calendar_name": WORK_CALENDAR,
        "start_date": (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S"),
        "end_date":   (now + timedelta(days=LOOKAHEAD_D)).strftime("%Y-%m-%dT%H:%M:%S"),
        "include_read_only": True,
        "limit": 200,
    })


# ── Build payload ─────────────────────────────────────────────────────────────

def build_payload(now: datetime, raw: list[dict] | None = None) -> dict:
    if raw is None:
        raw = fetch_raw_events(now)
    cards = shift_cards(raw, now)

    # Map follows the top card: the current shift, or else the next one
    map_slug, map_name = "", ""
    if cards:
        clinic = CLINICS.get(cards[0]["k"])
        if clinic:
            map_slug, map_name = clinic["slug"], clinic["name"]
        else:
            print(f"[warn] no map for {cards[0]['k']!r}: add it to clinics.json "
                  f"and run tools/render_maps.py", file=sys.stderr)
    for c in cards:
        del c["k"]

    payload = {
        "merge_variables": {
            "cards": cards,
            "map":   map_slug,
            "mapn":  map_name,
            "base":  MAP_BASE_URL,
            "upd":   now.strftime("%-I:%M %p"),
        }
    }
    size = len(json.dumps(payload, separators=(",", ":")))
    print(f"[info] payload size: {size} bytes", file=sys.stderr)
    return payload


# ── POST to TRMNL ─────────────────────────────────────────────────────────────

def post_to_trmnl(payload: dict, retries: int = 3) -> None:
    r = None
    for attempt in range(retries):
        r = requests.post(
            WEBHOOK_URL,
            data=json.dumps(payload, separators=(",", ":")),
            headers={"Content-Type": "application/json"},
            timeout=10,
        )
        if r.ok:
            print(f"[info] TRMNL responded {r.status_code}", file=sys.stderr)
            return
        print(f"[warn] attempt {attempt + 1}/{retries} — TRMNL {r.status_code}", file=sys.stderr)
        if attempt < retries - 1:
            time.sleep(5)
    r.raise_for_status()



# ── Entry point ───────────────────────────────────────────────────────────────

def _arg(flag: str) -> str | None:
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else None


if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    events_file, now_arg = _arg("--events"), _arg("--now")

    missing = [n for n, v in (("TRMNL_WEBHOOK_UUID", WEBHOOK_UUID),
                              ("MAP_BASE_URL", MAP_BASE_URL)) if not v]
    if missing and not dry_run:
        print(f"[error] missing required env var(s): {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)

    now = datetime.fromisoformat(now_arg).replace(tzinfo=TZ) if now_arg else datetime.now(TZ)
    raw = json.loads(Path(events_file).read_text()) if events_file else None
    payload = build_payload(now, raw)
    if dry_run:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        post_to_trmnl(payload)
