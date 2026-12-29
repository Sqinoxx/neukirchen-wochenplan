# Wochenplan Neukirchen an der Enknach

Zeigt die Termine aus dem jeweils aktuellen Wochenplan-PDF der Pfarre als einfache Webseite.

## So funktioniert es

1. Ein eigener Ubuntu-Server startet 2x täglich (gegen 6:17 und 17:17 Uhr) `server/aktualisieren.sh`. GitHub selbst kann den Plan nicht holen: Der Server der Diözese lässt GitHub nicht zuverlässig durch (429, Timeout).
2. `scraper.py` öffnet die Pfarrseite und sucht den Link „WOCHENPLAN …“. Die PDF-Adresse ändert sich mit jedem Plan, deshalb ist sie nirgends fest eingetragen.
3. Es liest das PDF aus und schreibt `site/termine.js` und `site/status.js`. Der Server pusht beides.
4. GitHub Actions testet und veröffentlicht den Ordner `site` auf GitHub Pages.

Findet das Skript keinen Link oder zu wenige Termine, bricht es ab und die letzte gute Version bleibt online.

## Benachrichtigungen

GitHub schickt eine E-Mail, wenn
- die letzte Prüfung mehr als 26 Stunden her ist (`waechter.yml`, 2x täglich). Das deckt Serverausfall, Sperre und geändertes Layout ab.
- beim Auslesen eines neuen Plans etwas Auffälliges war, zum Beispiel ein Wochentag, der nicht zum Datum passt.

Probealarm: `gh workflow run waechter.yml -f stunden=0`

## Server

Ordner `~/neukirchen-wochenplan`, Dienst `wochenplan.timer` (ohne root). Der Deploy-Key gilt nur für dieses Repository.

    systemctl --user list-timers wochenplan.timer    # nächster Lauf
    systemctl --user start wochenplan                # jetzt ausführen
    journalctl --user -u wochenplan -n 50            # Protokoll

Der Server pusht 2x täglich. Vor Änderungen am eigenen Rechner deshalb zuerst `git pull`.

## Lokal testen

    pip install -r requirements.txt
    python scraper.py                 # live
    python scraper.py plan.pdf        # mit lokalem PDF
    python -m unittest discover tests
    python -m http.server -d site     # http://localhost:8000

## Gut zu wissen

- Aus dem Plan wird nichts weggelassen: Messintentionen samt Namen stehen beim jeweiligen Termin und damit auch öffentlich im Repository. Suchmaschinen sind per `noindex` ausgeschlossen (gilt nur für die Website, nicht für das Repository).
- Veranstaltungen in den Verlautbarungen mit Datum und Uhrzeit werden eigene Termine (`ereignisse()`).
- Erscheint ein neuer Plan früher, bleiben die offenen Tage des alten Plans stehen.
- Der Plan nennt kein Jahr. Es wird aus dem Erstelldatum des PDFs abgeleitet, der Wochentag dient als Kontrolle.
- Verlautbarungen werden gekürzt (`kurz()` in `scraper.py`). Sätze ohne passendes Muster bleiben wörtlich.
- Oben stehen die Tage als Kirchenfenster (`platz()` in `site/index.html`). Sieben sind zu sehen, die weiteren erreicht man durch Wischen oder mit den Pfeilen, bis eine Woche über das Planende hinaus („kommt noch“). Weißer Rahmen ohne Füllung heißt „kein Gottesdienst“, ohne Fenster steht nichts im Plan.
- Die Seite ist immer hell. Die eine Farbe wechselt mit dem Kirchenjahr (`kirchenjahr()`).
- Schrift: Geist (OFL), lokal eingebunden, also keine Anfrage an Google.
