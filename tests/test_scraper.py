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

    def test_keine_zeile_faellt_weg(self):
        zeiten = lambda d: {x["zeit"]: x.get("intentionen") for x in self.tag[d]["termine"]}
        self.assertEqual(zeiten("2026-12-08"),
                         {"08:30": ["Eva Muster für †Max Muster", "Fam. Beispiel für Vater zur Messe"]})
        self.assertEqual(zeiten("2026-12-11"), {"17:00": None, "18:00": ["Hans Muster für seine Tante"]})
        self.assertEqual(zeiten("2026-12-17"), {"07:00": ["Eva Muster für †Nachbarn"]})
        self.assertEqual(zeiten("2027-01-06"), {"08:30": ["Auf besondere Meinung aus Spenden vom Opferstock Messen"]})

    def test_namen_nach_rosenkranz_und_in_infos(self):
        zeilen = PLAN + ["ROSENKRANZ-Gebete in der Kirche:", "Montag 8 Uhr und Freitag 15 Uhr",
                         "FR 8.1. / Hl. Messe", "18.00 Eva Muster für †Max Muster", "Hans Beispiel für seine Tante",
                         "VERLAUTBARUNGEN", "Die Pfarrkanzlei ist geschlossen."]
        plan = s.lies([(12 if z.startswith("Montag") else 14, z) for z in zeilen] + [(30, "Wir beten für †Max Muster.")], STAND)
        self.assertEqual(plan["tage"][-1]["termine"][0]["intentionen"],
                         ["Eva Muster für †Max Muster", "Hans Beispiel für seine Tante"])
        self.assertEqual([i["titel"] for i in plan["infos"]], ["Rosenkranz", "Pfarrkanzlei", ""])
        self.assertIn("†Max Muster", plan["infos"][-1]["text"][0])
        self.assertEqual(plan["warnungen"], [])

    def test_text_hinter_der_beichtzeit(self):
        x = self.lies("FR 8.1. / Hl. Messe", "Beichtgelegenheit ab 17 Uhr im Beichtzimmer", "18.00")[0]["2027-01-08"]
        self.assertEqual(x["termine"][0]["notizen"], ["im Beichtzimmer"])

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
                         {"titel": "Krippe", "zeiten": [], "text": ["Ab 24. Dezember geöffnet", "Vielen Dank!"]})
        self.assertEqual(k("Wer hilft beim Putzen?")["text"], ["Wer hilft beim Putzen?"])
        self.assertEqual(k("Vielen Dank für alles!")["text"], ["Vielen Dank für alles!"])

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

    def lies(self, *zeilen, infos=()):
        """Rahmen aus zwei normalen Tagen, damit der Plan gültig ist."""
        rand = ["FR 1.1. / Hl. Messe", "8.30", "SO 3.1. / Hl. Messe", "8.30"]
        alle = [(14, z) for z in [*rand, *zeilen]] + [(30, "VERLAUTBARUNGEN")] * bool(infos) + [(30, z) for z in infos]
        plan = s.lies(alle, dt.date(2026, 12, 29))
        return {t["datum"]: t for t in plan["tage"]}, plan

    def test_schreibweisen_der_tage(self):
        for zeile, datum, fest in [
                ("Mi 6.1. / Hl. Messe / HL. DREI KÖNIGE", "2027-01-06", "Hl. Drei Könige"),
                ("Mi., 6.1. / Hl. Messe", "2027-01-06", ""),
                ("Mittwoch, 6. 1. / Hl. Messe", "2027-01-06", ""),
                ("HL. DREI KÖNIGE - MI 6.1. / Hl. Messe", "2027-01-06", "Hl. Drei Könige"),
                ("ASCHERMITTWOCH 10.2. / Hl. Messe", "2027-02-10", "Aschermittwoch"),
                ("Palmsonntag 21.3. / Hl. Messe", "2027-03-21", "Palmsonntag"),
                ("1. FASTENSONNTAG - 14.2. / Hl. Messe", "2027-02-14", "1. Fastensonntag"),
                ("CHRISTI HIMMELFAHRT - DO 6.5. / Hl. Messe", "2027-05-06", "Christi Himmelfahrt")]:
            with self.subTest(zeile):
                tage, plan = self.lies(zeile, "18.00 Eva Muster für †Max Muster")
                self.assertEqual(tage[datum]["fest"], fest)
                self.assertEqual([(x["zeit"], x["titel"]) for x in tage[datum]["termine"]], [("18:00", "Hl. Messe")])
                self.assertEqual(plan["warnungen"], [])

    def test_sonntag_mit_nummer(self):
        tage, plan = self.lies("SA 23.1. KEIN Gottesdienst in Neukirchen!",
                               "2. Sonntag im Jahreskreis 24.1. / Gottesdienst für die Pfarrgemeinde", "10.00 Eva Muster für †Max",
                               "2. Sonntag nach Weihnachten 31.1. KEIN Gottesdienst in Neukirchen!")
        self.assertEqual((tage["2027-01-23"]["kein"], tage["2027-01-23"]["termine"]), (True, []))
        self.assertEqual(tage["2027-01-24"]["fest"], "2. Sonntag im Jahreskreis")
        self.assertEqual(tage["2027-01-24"]["termine"][0]["titel"], "Gottesdienst für die Pfarrgemeinde")
        self.assertTrue(tage["2027-01-31"]["kein"])
        self.assertEqual(plan["warnungen"], [])

    def test_taufe_des_herrn_ist_ein_fest(self):
        x = self.lies("SO 10.1. TAUFE DES HERRN / Wortgottesfeier", "10.00")[0]["2027-01-10"]
        self.assertEqual((x["fest"], x["termine"][0]["titel"]), ("Taufe des Herrn", "Wortgottesfeier"))

    def test_sammlung_mit_bindestrich(self):
        k = s.kurz({"titel": "", "text": ['Das Ergebnis der diesjährigen "Sei so frei"-Sammlung beträgt € 100,--.']})
        self.assertEqual((k["titel"], k["text"]), ("„Sei so frei“-Sammlung", ["Ergebnis: € 100,--"]))

    def test_datum_ausgeschrieben_oder_mit_jahr(self):
        for zeile in ["SA 9. Jänner / Hl. Messe", "Samstag, 9. Jan. / Hl. Messe", "SA 9.1.2027 / Hl. Messe",
                      "SA, den 9.1. / Hl. Messe", "SA 09.01. / Hl. Messe"]:
            with self.subTest(zeile):
                tage, plan = self.lies(zeile, "18.00 Eva Muster für †Max")
                self.assertEqual(tage["2027-01-09"]["fest"], "")
                self.assertEqual(tage["2027-01-09"]["termine"][0]["titel"], "Hl. Messe")
                self.assertEqual(plan["warnungen"], [])

    def test_uhrzeit_in_der_datumszeile_und_mit_h(self):
        for zeilen, titel in [(["SA 9.1. 18.00 Hl. Messe"], "Hl. Messe"), (["SA 9.1. / 18 Uhr Maiandacht"], "Maiandacht"),
                              (["SA 9.1.", "18h Maiandacht"], "Maiandacht"), (["SA 9.1.", "18:00h Maiandacht"], "Maiandacht"),
                              (["SA 9.1.", "um 18.00 Uhr Maiandacht"], "Maiandacht")]:
            with self.subTest(zeilen):
                tage, plan = self.lies(*zeilen)
                self.assertEqual([(x["zeit"], x["titel"]) for x in tage["2027-01-09"]["termine"]], [("18:00", titel)])
                self.assertEqual(plan["warnungen"], [])

    def test_uhrzeit_im_text_der_datumszeile_bleibt_text(self):
        x = self.lies("FR 8.1. / Hl. Messe / Anbetung bis 20.00 Uhr", "18.00")[0]["2027-01-08"]
        self.assertEqual([t["zeit"] for t in x["termine"]], ["18:00"])

    def test_umbrochene_intention(self):
        x = self.lies("SA 9.1. / Hl. Messe", "18.00 Fam. Muster für Mama", "und Onkel zum Sterbetag")[0]["2027-01-09"]
        self.assertEqual(x["termine"][0]["intentionen"], ["Fam. Muster für Mama und Onkel zum Sterbetag"])

    def test_andere_ueberschrift_fuer_hinweise(self):
        for ueberschrift in ["MITTEILUNGEN", "Ankündigungen:", "PFARRNACHRICHTEN"]:
            with self.subTest(ueberschrift):
                _, plan = self.lies(infos=[ueberschrift, "Die Pfarrkanzlei ist geschlossen."])
                self.assertEqual([i["titel"] for i in plan["infos"]], ["Pfarrkanzlei"])

    def test_schreibweisen_der_zeit(self):
        for zeile, zeit, bis, titel in [
                ("19:00 Uhr Maiandacht", "19:00", None, "Maiandacht"),
                ("19 Uhr Kreuzweg", "19:00", None, "Kreuzweg"),
                ("14.00 - 17.00 Uhr Flohmarkt", "14:00", "17:00", "Flohmarkt"),
                ("9.00!! Sternsingeraktion", "09:00", None, "Sternsingeraktion")]:
            with self.subTest(zeile):
                x = self.lies("SA 9.1.", zeile)[0]["2027-01-09"]["termine"][0]
                self.assertEqual((x["zeit"], x.get("bis"), x["titel"]), (zeit, bis, titel))

    def test_nach_der_messe_ist_kein_titel(self):
        x = self.lies("FR 8.1. / Herz-Jesu-Freitag /nach der Messe Anbetung", "18.00 Eva Muster für †Max")[0]["2027-01-08"]
        self.assertEqual((x["termine"][0]["titel"], x["termine"][0]["notizen"]), ("Hl. Messe", ["Nach der Messe Anbetung"]))

    def test_unbekannte_zeile_mit_datum_warnt_ohne_inhalt(self):
        tage, plan = self.lies("Muster 9.1. irgendwas")
        self.assertEqual(len(plan["warnungen"]), 1)
        self.assertNotIn("Muster", plan["warnungen"][0])      # Warnungen landen im Protokoll, ohne Namen
        self.assertIn("Muster 9.1. irgendwas", json.dumps(plan["tage"], ensure_ascii=False))

    def test_veranstaltungen_in_verlautbarungen(self):
        for satz, datum, zeit, titel, ort in [
                ("Am Freitag, 15. Jänner findet um 19 Uhr im Pfarrheim der Bibelabend statt.", "2027-01-15", "19:00", "Bibelabend", "Pfarrheim"),
                ("Am SO, 17.1. laden wir ab 9.30 Uhr herzlich zum Pfarrcafé ein.", "2027-01-17", "09:30", "Pfarrcafé", None),
                ("Der Flohmarkt der Pfarre findet am 23.1.2027 von 8 bis 12 Uhr im Pfarrheim statt.", "2027-01-23", "08:00", "Flohmarkt", "Pfarrheim"),
                ("Um 14 Uhr treffen sich alle am 20. Jänner bei der Kirche.", "2027-01-20", "14:00", "Termin der Pfarre", None)]:
            with self.subTest(satz):
                tage, _ = self.lies(infos=[satz])
                x = tage[datum]["termine"][0]
                self.assertEqual((x["zeit"], x["titel"], x.get("ort")), (zeit, titel, ort))

    def test_fristen_sind_keine_termine(self):
        tage, _ = self.lies(infos=["Anmeldung bis 15. Jänner 12 Uhr in der Pfarrkanzlei."])
        self.assertEqual(sorted(tage), ["2027-01-01", "2027-01-03"])

    def test_begraebnis_wird_termin(self):
        satz = "Begräbnis von †Max Muster am 16. Jänner um 14 Uhr."
        x = self.lies(infos=[satz])[0]["2027-01-16"]["termine"][0]
        self.assertEqual((x["zeit"], x["notizen"]), ("14:00", [satz]))

    def test_neuer_plan_erscheint_frueher(self):
        plan = {"von": "2027-01-01", "tage": [{"datum": "2027-01-01"}]}
        alt = {"tage": [{"datum": d} for d in ("2026-12-27", "2026-12-31", "2027-01-01")]}
        s.behalte_offene_tage(plan, alt, dt.date(2026, 12, 29))
        self.assertEqual([t["datum"] for t in plan["tage"]], ["2026-12-31", "2027-01-01"])
        self.assertEqual(plan["von"], "2026-12-31")

    def test_zeitraum_im_link(self):
        for text, warnungen in [("WOCHENPLAN vom 1.1. bis 17.1.27", 0), ("WOCHENPLAN vom 1.2. bis 28.2.27", 1), ("aktueller Wochenplan", 0)]:
            plan = {"von": "2027-01-01", "bis": "2027-01-16", "warnungen": []}
            s.pruefe_zeitraum(plan, text, dt.date(2026, 12, 29))
            self.assertEqual(len(plan["warnungen"]), warnungen, text)

    def test_link(self):
        html = """<a href="/dl/alt/Woche_KW_47_pdf">WOCHENPLAN vom 15.11. bis 5.12.26</a>
        <a href="/dl/neu/Woche_KW_50_pdf">233,86 KB</a>
        <a href="/dl/neu/Woche_KW_50_pdf">WOCHENPLAN vom 6.12. bis 31.12.26</a><a href="/dl/x/Pfarrblatt_pdf">Pfarrblatt</a>"""
        self.assertEqual(s.finde_plan(html)[0], "https://www.dioezese-linz.at/dl/neu/Woche_KW_50_pdf")


if __name__ == "__main__":
    unittest.main()
