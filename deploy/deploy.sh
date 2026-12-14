#!/bin/zsh
# Deploy to memento-mori: copy code, refresh the venv, (re)load the launchd job.
# Run from Pickwick. .env on the host is left alone — edit it there directly.
set -euo pipefail
HOST=mementomori@memento-mori.hippogriff-minor.ts.net
DEST=Services/erincaltrmnl
PLIST=com.mementomori.erincaltrmnl.plist
cd "${0:A:h:h}"

rsync -a --relative fetch.py clinics.json template.html requirements.txt deploy/run.sh deploy/$PLIST "$HOST:$DEST/"
ssh "$HOST" zsh -lc "'
  set -e
  cd ~/$DEST
  [[ -d .venv ]] || /opt/homebrew/bin/python3.14 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
  [[ -f .env ]] || { print -u2 \"[deploy] ~/$DEST/.env missing — create it before the job can run\"; }
  cp deploy/$PLIST ~/Library/LaunchAgents/
  launchctl bootout gui/\$(id -u)/${PLIST:r} 2>/dev/null || true
  launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/$PLIST
  print \"[deploy] loaded ${PLIST:r}\"
'"
