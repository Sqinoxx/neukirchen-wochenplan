# Wochenplan Neukirchen an der Enknach

Zeigt die Termine aus dem jeweils aktuellen Wochenplan-PDF der Pfarre als einfache Webseite.

## So funktioniert es

1. `scraper.py` läuft auf einem eigenen Rechner, nicht auf GitHub: Der Server der Diözese lässt GitHub nicht zuverlässig durch (429, Timeout).
2. Das Skript öffnet die Pfarrseite und sucht den Link „WOCHENPLAN …“. Die PDF-Adresse ändert sich mit jedem Plan, deshalb ist sie nirgends fest eingetragen.
3. Es liest das PDF aus und schreibt `site/termine.js` und `site/status.js`.
4. Nach dem Push testet und veröffentlicht GitHub Actions den Ordner `site` auf GitHub Pages.

Findet das Skript keinen Link oder zu wenige Termine, bricht es ab. Die letzte gute Version bleibt online, und nach 3 Tagen ohne Prüfung weist die Seite selbst darauf hin.

## Einrichten

1. Neues GitHub-Repository anlegen (Branch `main`) und diesen Ordner hochladen, samt `.github`.
2. Settings → Pages → Source: **GitHub Actions**.
3. Actions → „Wochenplan veröffentlichen“ → **Run workflow**.

## Lokal testen

    pip install -r requirements.txt
    python scraper.py                 # live
    python scraper.py plan.pdf        # mit lokalem PDF
    python -m unittest discover tests
    python -m http.server -d site     # http://localhost:8000

## Gut zu wissen

- Messintentionen (Namen) werden weggelassen. Welche Zeilen erscheinen dürfen, steht in `ERLAUBT` in `scraper.py`.
- Der Plan nennt kein Jahr. Es wird aus dem Erstelldatum des PDFs abgeleitet, der Wochentag dient als Kontrolle.
- Verlautbarungen werden gekürzt (`kurz()` in `scraper.py`). Sätze ohne passendes Muster bleiben wörtlich.
- Das Kirchenfenster und die Grundfarbe wechseln mit dem Kirchenjahr (berechnet in `site/index.html`).
- Schriften: Grenze und Alegreya Sans (beide OFL), lokal eingebunden, also keine Anfrage an Google.
