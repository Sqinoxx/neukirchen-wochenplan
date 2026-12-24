# Plan: Wochenplan-Website fertig machen und online bringen

Für Claude Code. Arbeite die Schritte der Reihe nach ab und hake sie hier ab. Erkläre kurz auf Deutsch, was du tust.

## Ziel

Eine öffentliche Seite unter `https://sqinoxx.github.io/neukirchen-wochenplan/`, die die Termine aus dem aktuellen Wochenplan der Pfarre Neukirchen an der Enknach zeigt und sich ohne Zutun aktualisiert.

## Was schon da ist

| Datei | Aufgabe |
|---|---|
| `scraper.py` | Pfarrseite öffnen, neuestes PDF finden, auslesen, `site/termine.js` schreiben |
| `server/` | Ablauf und Zeitsteuerung für den Ubuntu-Server |
| `waechter.py`, `.github/workflows/waechter.yml` | E-Mail, wenn Prüfungen ausbleiben oder etwas auffällig ist |
| `site/index.html` | Fertige Seite mit Kirchenfenster je nach Kirchenjahr |
| `tests/test_scraper.py` | Tests mit erfundenen Namen |
| `.github/workflows/aktualisieren.yml` | Bei jedem Push: testen, veröffentlichen |

Quelle: https://www.dioezese-linz.at/neukirchen-enknach

**Getestet:** Live-Abruf vom Server und Veröffentlichung. Das Auslesen stimmt bei zwei echten Plänen: 6.12. bis 31.12.2026 und KW 49/2024 (aus dem Internet-Archiv).

## Regeln

- Seit 24.12.2026 auf Wunsch: Die Seite zeigt den Plan vollständig, auch Messintentionen mit Namen. In Tests weiterhin nur erfundene Namen. Keine PDFs committen.
- Die Seite bleibt als inoffiziell gekennzeichnet und verlinkt auf das Original-PDF.
- Das Design nicht ohne Rückfrage ändern.
- Höchstens 3 Abrufe am Tag im Betrieb. Sperrt die Diözese den Zugriff, nicht umgehen (keine Proxys, kein vorgetäuschter Browser), sondern Schritt 6 nehmen.
- Keine Tokens oder Passwörter in Dateien oder Commits.

## Schritte

### 1. Lokal zum Laufen bringen
- [x] Virtuelle Umgebung `.venv` anlegen, `pip install -r requirements.txt`
- [x] `python -m unittest discover tests`: alle Tests grün

### 2. Live-Abruf testen
- [x] https://www.dioezese-linz.at/robots.txt lesen. Verbietet sie den Abruf, anhalten und fragen.
- [x] `python scraper.py` ohne Argument starten
- [x] (nicht nötig, Link wurde gefunden) Wird der Link nicht gefunden: echtes HTML ansehen, `finde_plan()` anpassen, Test ergänzen
- [x] Ergebnis mit dem PDF vergleichen: jedes Datum, jede Uhrzeit, jedes „KEIN Gottesdienst“
- [x] `site/termine.js` auf Namen aus Messintentionen prüfen

### 3. Seite ansehen
- [x] `python -m http.server -d site` starten und mir http://localhost:8000 nennen
- [x] Auf mein OK warten, denn danach wird alles öffentlich

### 4. Auf GitHub laden
- [x] `gh auth status` prüfen. Fehlt das Recht `workflow`: `gh auth refresh -s workflow`
- [x] `git init -b main`, prüfen was committet wird, committen
- [x] `gh repo create Sqinoxx/neukirchen-wochenplan --public --source=. --push`
  (Gibt es das Repository schon: nur `remote` setzen und pushen, nichts überschreiben)

### 5. Website einschalten
- [x] Pages aktivieren: `gh api repos/Sqinoxx/neukirchen-wochenplan/pages -X POST -f build_type=workflow`
  (Klappt das nicht: Settings → Pages → Source → „GitHub Actions“)
- [x] `gh workflow run aktualisieren.yml`, dann mit `gh run watch` verfolgen.
  Der erste Lauf direkt nach dem Push darf scheitern, weil Pages da noch aus war.
- [x] Bei Fehlern `gh run view --log-failed` lesen, beheben, neu starten

### 6. Nur falls GitHub von der Diözese geblockt wird
Typisch: Schritt 2 klappt lokal, auf GitHub kommt Timeout oder 403.
- [x] Mir Bescheid geben und diese Wege vorschlagen:
  1. Scraper täglich auf meinem Rechner laufen lassen, der `site/termine.js` pusht. Dann im Workflow den Schritt `python scraper.py` entfernen.
  2. Bei der Pfarre oder Diözese nach einer Freigabe fragen.

**Eingetreten am 23.12.2026:** Lokal klappt der Abruf, auf GitHub kam zuerst 429 beim PDF, dann ein Timeout.
Der Abruf ist deshalb aus dem Workflow entfernt, GitHub veröffentlicht nur noch. Online sind die Daten vom 23.12.
**Gelöst mit Weg 1:** Der Ubuntu-Server holt den Plan 2x täglich und pusht das Ergebnis (Ordner `server/`, Details im README).
GitHub veröffentlicht nur noch und schickt eine E-Mail, wenn 26 Stunden lang keine Prüfung ankommt.

### 7. Abnahme
- [x] Die öffentliche Adresse lädt, zeigt den richtigen nächsten Termin und unten „Zuletzt geprüft“ von heute
- [x] Am Handy (390 px) nichts abgeschnitten, hell und dunkel lesbar
- [x] Link zum Original-PDF funktioniert
- [x] Mir die Adresse nennen und sagen, was offen ist

## Danach

- **Anfang Jänner 2027:** Sobald der nächste Wochenplan da ist, das Ergebnis einmal mit dem PDF vergleichen. Erst dann ist klar, dass der Scraper auch mit einem zweiten Plan zurechtkommt.
- **Impressum:** Steht unten auf der Seite, mit Quelle und Kontakt der Pfarre, vorerst ohne Betreiber. In Österreich kann für Websites eine Offenlegungspflicht gelten (§ 25 Mediengesetz).
- **Ideen, nur auf Wunsch:** Kalender-Abo (.ics), eigene Domain, Fenster nach einem Foto der echten Kirche.
