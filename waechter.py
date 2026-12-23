"""Prüft auf GitHub, ob alles in Ordnung ist. Schlägt das fehl, schickt GitHub eine E-Mail.

  python waechter.py alter 26      Letzte Prüfung der Pfarrseite höchstens 26 Stunden her?
  python waechter.py warnungen     Hat der Scraper beim aktuellen Plan etwas Auffälliges gemeldet?
"""
import datetime as dt
import json
import sys
from pathlib import Path

SITE = Path(__file__).parent / "site"


def lade(name):
    text = (SITE / name).read_text(encoding="utf-8")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def alter(stunden):
    vorbei = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(lade("status.js")["geprueft"])
    print(f"Letzte Prüfung vor {vorbei.total_seconds() / 3600:.1f} Stunden")
    if vorbei > dt.timedelta(hours=stunden):
        return ["Der Wochenplan wird nicht mehr aktualisiert. Auf dem Server nachsehen: journalctl --user -u wochenplan"]
    return []


if __name__ == "__main__":
    probleme = alter(float(sys.argv[2])) if sys.argv[1] == "alter" else lade("termine.js")["warnungen"]
    for p in probleme:
        print("::error::" + p)
    sys.exit(bool(probleme))
