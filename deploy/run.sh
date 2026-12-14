#!/bin/zsh
# Fetch Erin's next shifts and push to TRMNL. Invoked by launchd every 30 min.
# Secrets live in .env next to this script's parent dir (never committed).
set -euo pipefail
cd "${0:A:h:h}"
set -a; source ./.env; set +a
print -r -- "── $(date '+%Y-%m-%d %H:%M:%S')"
exec ./.venv/bin/python fetch.py
