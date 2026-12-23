"""Tests mit nachgebautem Layout und erfundenen Namen."""
import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import scraper as s

STAND = dt.date(2026, 12, 15)
PLAN = """2. ADVENTSONNTAG - 6.12. KEIN Gottesdienst in Neukirchen!
DI 8.12./ Hochfest der ohne Erbsünde empfangenen Jungfrau
und Gottesmutter Maria / Hl. Messe
8.30 Eva Muster für †Max Muster
Fam. Beispiel für Vater zur Messe
FR 11.12. / Hl. Messe
Beichtgelegenheit ab 17 Uhr !!
18.00 Hans Muster für seine Tante
D0 17.12. /musikal. Gestaltung durch den Chor
7.00!! Roratemesse im Pfarrheim mit anschl. Frühstück
Eva Muster für †Nachbarn
FR 25.12. HOCHFEST DER GEBURT DES HERRN / W E I H N A C H T E N
8.30 Festgottesdienst für die Pfarrgemeinde
MI 6.1. / Hl. Messe / HL. DREI KÖNIGE
8.30 Auf besondere Meinung aus Spenden vom Opferstock Messen""".splitlines()


class Test(unittest.TestCase):
    def setUp(self):
        self.plan = s.lies([(14, z) for z in PLAN], STAND)
        self.tag = {t["datum"]: t for t in self.plan["tage"]}

    def test_termine(self):
        self.assertTrue(self.tag["2026-12-06"]["kein"])
        self.assertEqual(self.tag["2026-12-08"]["termine"][0]["titel"], "Hl. Messe")
        self.assertIn("Gottesmutter Maria", self.tag["2026-12-08"]["fest"])
        self.assertEqual([x["zeit"] for x in self.tag["2026-12-11"]["termine"]], ["17:00", "18:00"])
        self.assertEqual(self.tag["2026-12-25"]["fest"], "Hochfest der Geburt des Herrn · Weihnachten")

    def test_jahreswechsel(self):
        self.assertIn("2027-01-06", self.tag)
        self.assertEqual(self.plan["warnungen"], [])

    def test_keine_namen(self):
        text = json.dumps(self.plan, ensure_ascii=False)
        for name in ("Muster", "Beispiel", "Tante", "Meinung"):
            self.assertNotIn(name, text)

    def test_keine_namen_nach_rosenkranz_und_in_infos(self):
        zeilen = PLAN + ["ROSENKRANZ-Gebete in der Kirche:", "Montag 8 Uhr und Freitag 15 Uhr",
                         "FR 8.1. / Hl. Messe", "18.00 Eva Muster für †Max Muster", "Hans Beispiel für seine Tante",
                         "VERLAUTBARUNGEN", "Die Pfarrkanzlei ist geschlossen."]
        plan = s.lies([(12 if z.startswith("Montag") else 14, z) for z in zeilen] + [(30, "Wir beten für †Max Muster.")], STAND)
        text = json.dumps(plan, ensure_ascii=False)
        for name in ("Muster", "Beispiel", "Tante"):
            self.assertNotIn(name, text)
        self.assertEqual(plan["tage"][-1]["datum"], "2027-01-08")
        self.assertEqual([i["titel"] for i in plan["infos"]], ["Rosenkranz", "Pfarrkanzlei"])

    def test_andere_namen_bleiben(self):
        zeilen = [(14, z) for z in PLAN + ["VERLAUTBARUNGEN"]]
        plan = s.lies(zeilen + [(30, "Wir gratulieren Eva Muster zum 80. Geburtstag.")], STAND)
        self.assertIn("Eva Muster", json.dumps(plan["infos"], ensure_ascii=False))

    def test_layout_kaputt(self):
        with self.assertRaises(s.PlanFehler):
            s.lies([(14, "Irgendein anderer Text")], STAND)

    def test_hinweise(self):
        k = lambda *t, **x: s.kurz({"titel": "", "text": list(t), **x})
        self.assertEqual(k("ROSENKRANZ-Gebete in der Kirche: Montag 8 Uhr und Freitag 15.30 Uhr"),
                         {"titel": "Rosenkranz", "zeiten": [["Montag", "8:00 Uhr"], ["Freitag", "15:30 Uhr"]],
                          "text": ["In der Kirche"]})
        self.assertEqual(k("Unsere Krippe ist ab 24.Dezember geöffnet.", "Vielen Dank!"),
                         {"titel": "Krippe", "zeiten": [], "text": ["Ab 24. Dezember geöffnet"]})
        self.assertEqual(k("Wer hilft beim Putzen?")["text"], ["Wer hilft beim Putzen?"])
        self.assertIsNone(k("Vielen Dank für alles!"))

    def test_zu_viele_anfragen(self):
        def antwort(status, **kopf):
            return mock.Mock(status_code=status, headers=kopf)
        def lauf(*antworten):
            with mock.patch("requests.get", side_effect=antworten) as get, \
                    mock.patch.object(s.time, "sleep") as pause, mock.patch("builtins.print"):
                try:
                    return s.hole("https://example.org").status_code, get.call_count, pause.call_args_list
                except s.PlanFehler:
                    return "aufgegeben", get.call_count, pause.call_args_list
        zuviel = antwort(429, **{"Retry-After": "90"})
        self.assertEqual(lauf(zuviel, antwort(200)), (200, 2, [mock.call(90)]))
        self.assertEqual(lauf(zuviel, zuviel), ("aufgegeben", 2, [mock.call(90)]))
        self.assertEqual(lauf(antwort(429, **{"Retry-After": "86400"})), ("aufgegeben", 1, []))

    def test_link(self):
        html = """<a href="/dl/alt/Woche_KW_47_pdf">WOCHENPLAN vom 15.11. bis 5.12.26</a>
        <a href="/dl/neu/Woche_KW_50_pdf">233,86 KB</a>
        <a href="/dl/neu/Woche_KW_50_pdf">WOCHENPLAN vom 6.12. bis 31.12.26</a><a href="/dl/x/Pfarrblatt_pdf">Pfarrblatt</a>"""
        self.assertEqual(s.finde_plan(html)[0], "https://www.dioezese-linz.at/dl/neu/Woche_KW_50_pdf")


if __name__ == "__main__":
    unittest.main()
