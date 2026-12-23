# Wochenplan Neukirchen an der Enknach

Zeigt die Termine aus dem jeweils aktuellen Wochenplan-PDF der Pfarre als einfache Webseite.

## So funktioniert es

1. GitHub Actions startet 3x täglich `scraper.py`.
2. Das Skript öffnet die Pfarrseite und sucht den Link „WOCHENPLAN …“. Die PDF-Adresse ändert sich mit jedem Plan, deshalb ist sie nirgends fest eingetragen.
3. Es liest das PDF aus und schreibt `site/termine.js`.
4. `site/index.html` zeigt die Daten an, gehostet auf GitHub Pages.

Findet das Skript keinen Link oder zu wenige Termine, bricht es ab. Die letzte gute Version bleibt online und GitHub meldet den Fehler per E-Mail.

## Einrichten

1. Neues GitHub-Repository anlegen (Branch `main`) und diesen Ordner hochladen, samt `.github`.
2. Settings → Pages → Source: **GitHub Actions**.
3. Actions → „Wochenplan aktualisieren“ → **Run workflow**.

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
