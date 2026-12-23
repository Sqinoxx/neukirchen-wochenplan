#!/bin/bash
# Läuft auf dem Ubuntu-Server: neuesten Stand holen, Pfarrseite auslesen, Ergebnis nach GitHub pushen.
# Schlägt etwas fehl, wird nichts gepusht. Der Wächter auf GitHub merkt das und löst eine E-Mail aus.
set -euo pipefail
cd "$(dirname "$0")/.."

git fetch -q origin main
git reset -q --hard origin/main          # dieser Ordner gehört nur dem Dienst, hier nichts bearbeiten

if ! cmp -s requirements.txt .venv/installiert.txt; then
  .venv/bin/python -m pip install -q -r requirements.txt
  cp requirements.txt .venv/installiert.txt
fi

.venv/bin/python scraper.py

git add site/termine.js site/status.js
if git diff --cached --quiet -- site/termine.js; then text="Geprüft, keine Änderung"; else text="Neue Termine"; fi
git commit -q -m "$text"
git push -q origin HEAD:main
echo "$text"
