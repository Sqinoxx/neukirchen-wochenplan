#!/usr/bin/env python3
"""Holt den aktuellen Wochenplan der Pfarre Neukirchen an der Enknach und
schreibt die Termine nach site/termine.js.

  python scraper.py             Live: Pfarrseite -> neuestes PDF -> termine.js
  python scraper.py plan.pdf    Lokales PDF auslesen (zum Testen)

Messintentionen (Namen von Spendern und Verstorbenen) werden NICHT
übernommen: Unter einer Uhrzeit landet nur, was in ERLAUBT steht.
"""
import datetime as dt
import io
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import pdfplumber

SEITE = "https://www.dioezese-linz.at/neukirchen-enknach"
ZIEL = Path(__file__).parent / "site"
KOPF = {"User-Agent": "Wochenplan-Uebersicht/1.0 (privat, 3x taeglich)"}
PAUSE = 30  # Sekunden zwischen zwei Abrufen, laut robots.txt (Request-rate: 1/30)
MAX_WARTEN = 900  # länger als 15 Minuten wartet der Scraper nicht auf den Server

TAGE = {"MO": 0, "DI": 1, "MI": 2, "DO": 3, "D0": 3, "FR": 4, "SA": 5, "SO": 6}
MONATE = {m: i for i, ms in enumerate(
    ["jänner januar", "februar feber", "märz", "april", "mai", "juni", "juli",
     "august", "september", "oktober", "november", "dezember"], 1) for m in ms.split()}
MON = "|".join(MONATE)

# "DI 8.12./ ..." | "Sonntag 27.12. / ..." | "3. ADVENTSONNTAG (Gaudete) - 13.12. /..."
R_KOPF = re.compile(
    r"^(?:(?P<tag>MO|DI|MI|D[O0]|FR|SA|SO|Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag)\b\.?,?"
    r"|(?P<fest>.*?(?:SONNTAG|MONTAG|DIENSTAG|MITTWOCH|DONNERSTAG|FREITAG|SAMSTAG).*?)\s*[-–])\s*"
    r"(?P<t>\d{1,2})\.\s?(?P<m>\d{1,2})\.(?P<rest>.*)$")
R_ZEIT = re.compile(r"^(\d{1,2})[.:](\d{2})\s*(!*)\s*(?:Uhr\b)?\s*(.*)$")
R_BEICHTE = re.compile(r"^(Beicht\w*)\s+(ab|um)\s+(\d{1,2})(?:[.:](\d{2}))?\s*Uhr", re.I)
R_KEIN = re.compile(r"\bKEINE?\s+(?:Gottesdienst|Messe|Hl\. Messe|Wortgottes).*$", re.I)
DIENST = re.compile(r"Messe|gottesfeier|Gottesdienst|Andacht|Mette|Vesper|Rorate|Rosenkranz|"
                    r"Prozession|Taufe|Firmung|Erstkommunion|Kreuzweg|Liturgie|Feier vom", re.I)
ERLAUBT = re.compile(DIENST.pattern + r"|Gestaltung|Frühstück|Pfarrheim|Pfarrcafe|Pfarrcafé|Agape|"
                     r"eingeladen|Einladung|Beicht|weihe|Segnung|Treffpunkt|anschl", re.I)
INTENTION = re.compile(r"†|\bMeinung\b|Zu Ehren|Zum Andenken|Opferstock|lebenden|Sterbetag|Geburtstag|^Fam\.|"
                       r"\bfür (?:verst|Vater|Mutter|Mama|Papa|Eltern|Gatt|Sohn|Tochter|Bruder|Schwester|Oma|Opa|Nachbar)")
FUSS = re.compile(r"^(Seite \d+ von \d+|Wo\.? ?\d+.*\d{4}|Wochenplan)$")


class PlanFehler(RuntimeError):
    pass


# ---------- Holen ----------

def finde_plan(html, basis=SEITE):
    """Liefert (PDF-URL, Linktext) des Wochenplans auf der Pfarrseite."""
    from bs4 import BeautifulSoup
    treffer = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        if "/dl/" not in a["href"]:
            continue
        text = " ".join(a.get_text(" ").split())
        punkte = 2 * bool(re.search(r"wochen\s*plan", text, re.I)) + bool(re.search(r"/Woche", a["href"], re.I))
        if punkte:
            ende = re.findall(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", text)
            stand = max(((int(j) % 100, int(m), int(t)) for t, m, j in ende), default=(0, 0, 0))
            treffer.append((stand, punkte, -len(treffer), urljoin(basis, a["href"]), text))
    if not treffer:
        raise PlanFehler("Kein Wochenplan-Link auf der Pfarrseite gefunden")
    return max(treffer)[3:]


def hole(url):
    """Ruft eine Adresse ab. Bittet der Server um langsamere Abrufe (429), wird so lange
    gewartet wie verlangt und genau einmal neu versucht. Eine Sperre wird nicht umgangen."""
    import requests
    for versuch in (1, 2):
        r = requests.get(url, headers=KOPF, timeout=60)
        if r.status_code != 429:
            break
        wunsch = r.headers.get("Retry-After", "")
        warten = max(PAUSE, int(wunsch)) if wunsch.isdigit() else 120
        print(f"429 von {url} (Versuch {versuch}, Retry-After: {wunsch or 'fehlt'}, Server: {r.headers.get('Server', '?')})", flush=True)
        if versuch == 2 or warten > MAX_WARTEN:
            raise PlanFehler("Der Server der Diözese lehnt den Abruf ab (429, zu viele Anfragen)")
        time.sleep(warten)
    r.raise_for_status()
    return r


def hole_live():
    r = hole(SEITE)
    url, _ = finde_plan(r.text)
    time.sleep(PAUSE)
    p = hole(url)
    if not p.content.startswith(b"%PDF"):
        raise PlanFehler(f"Kein PDF unter {url}")
    return p.content, url


# ---------- Auslesen ----------

def pdf_zeilen(daten):
    """[(abstand_zur_zeile_davor, text)], dazu das Erstelldatum des PDFs."""
    zeilen = []
    with pdfplumber.open(io.BytesIO(daten)) as pdf:
        roh = str(pdf.metadata.get("CreationDate", ""))
        for seite in pdf.pages:
            vorher = None
            for z in seite.extract_text_lines(return_chars=False):
                text = " ".join(z["text"].split())
                if not text or FUSS.match(text):
                    continue
                zeilen.append((99 if vorher is None else z["top"] - vorher, text))
                vorher = z["top"]
    m = re.search(r"(\d{4})(\d{2})(\d{2})", roh)
    stand = dt.date(*map(int, m.groups())) if m else dt.date.today()
    if not zeilen:
        raise PlanFehler("PDF enthält keinen Text (vermutlich ein Scan)")
    return zeilen, stand


def datum(tag, monat, stand):
    """Der Plan nennt kein Jahr: das Jahr, das dem Erstelldatum am nächsten liegt."""
    moeglich = []
    for jahr in (stand.year - 1, stand.year, stand.year + 1):
        try:
            moeglich.append(dt.date(jahr, monat, tag))
        except ValueError:
            pass
    if not moeglich:
        raise PlanFehler(f"Ungültiges Datum {tag}.{monat}.")
    return min(moeglich, key=lambda d: abs(d - stand))


def schoen(text):
    """HOCHFEST DER GEBURT -> Hochfest der Geburt, W E I H N ... -> Weihnachten."""
    text = re.sub(r"\b(?:[A-ZÄÖÜ] ){3,}[A-ZÄÖÜ]\b", lambda m: m[0].replace(" ", ""), text)
    klein = {"DER", "DIE", "DAS", "DES", "DEM", "DEN", "UND", "VON", "VOM", "IM", "IN", "AM", "ZUR", "ZUM"}

    def wort(m):
        w = m[0]
        return w.lower() if w in klein and m.start() else w[0] + w[1:].lower()
    text = re.sub(r"\b[A-ZÄÖÜ]{2,}\b", wort, text)
    text = re.sub(r"musikal\.\s*", "Musikalische ", text, flags=re.I)
    text = text.replace("anlässl.", "anlässlich").replace("mit anschl.", "mit anschließendem")
    return re.sub(r"\s*!!+", "", text).strip(" /-–")


def lies(zeilen, stand):
    tage, regel, infos = [], [], []
    tag = dienst = None
    teil = "tage"
    warnung = []

    for abstand, text in zeilen:
        if re.match(r"^VERLAUTBARUNG", text, re.I):
            teil = "infos"
            continue
        if teil == "infos":
            infos.append((abstand, text))
            continue
        if re.match(r"^(ROSENKRANZ|Am Herz-Jesu)", text, re.I):
            teil = "regel"
        elif teil == "regel" and R_KOPF.match(text):    # nach dem Kasten kommen noch Messen
            teil = "tage"
        if teil == "regel":
            if regel and abstand < 14 and regel[-1].endswith(":"):
                regel[-1] += " " + text
            else:
                regel.append(text)
            continue

        k = R_KOPF.match(text)
        if k:
            d = datum(int(k["t"]), int(k["m"]), stand)
            if k["tag"] and TAGE[k["tag"][:2].upper()] != d.weekday():
                warnung.append(f"Wochentag passt nicht zum Datum: {k['tag']} {d:%d.%m.%Y}")
            tag = {"datum": d.isoformat(), "kopf": k["rest"], "fest": schoen(k["fest"] or ""),
                   "kein": False, "notizen": [], "termine": []}
            tage.append(tag)
            dienst = None
            continue
        if tag is None:
            continue

        z = R_ZEIT.match(text)
        b = R_BEICHTE.match(text)
        if b:
            tag["termine"].append({"zeit": f"{int(b[3]):02d}:{b[4] or '00'}", "ab": b[2].lower() == "ab",
                                   "titel": b[1], "notizen": []})
        elif z and int(z[1]) < 24:
            rest = z[4]
            oeffentlich = rest and ERLAUBT.search(rest) and not INTENTION.search(rest)
            dienst = {"zeit": f"{int(z[1]):02d}:{z[2]}", "titel": schoen(rest) if oeffentlich else "", "notizen": []}
            if z[3]:
                dienst["achtung"] = True
            tag["termine"].append(dienst)
        elif dienst is None and text[0].islower():      # Überschrift geht in der nächsten Zeile weiter
            tag["kopf"] += " " + text
        elif re.match(r"^KEINE?\b", text):
            tag["notizen"].append(re.sub(r"^KEIN(E?)\b", lambda m: "Kein" + m[1].lower(), text))
        elif ERLAUBT.search(text) and not INTENTION.search(text):
            (dienst or tag)["notizen"].append(schoen(text))
        # alles andere ist eine Messintention und wird weggelassen

    for t in tage:
        kopf = t.pop("kopf")
        if R_KEIN.search(kopf):
            t["kein"] = True
            kopf = R_KEIN.sub("", kopf)
        titel, feste, notizen = "", [t["fest"]] if t["fest"] else [], []
        for stueck in filter(None, (schoen(s) for s in kopf.split("/"))):
            if "Gestaltung" in stueck:
                notizen.append(stueck)
            elif DIENST.search(stueck) and not titel:
                titel = stueck
            else:
                feste.append(stueck)
        t["fest"] = " · ".join(feste)
        messen = [x for x in t["termine"] if not x["titel"].startswith("Beicht")]
        for x in messen:
            x["titel"] = x["titel"] or titel or "Gottesdienst"
        if messen:
            messen[0]["notizen"] = notizen + messen[0]["notizen"]
        else:
            t["notizen"] = notizen + t["notizen"]
            if titel and not t["kein"]:
                warnung.append(f"{t['datum']}: „{titel}“ ohne Uhrzeit")
                t["notizen"].insert(0, f"{titel} (Uhrzeit fehlt im Plan)")

    # Sicherheitsnetz: Hinweise mit Verstorbenen (†) nie veröffentlichen, andere Namen dürfen bleiben
    bloecke = [{"titel": "", "text": [r]} for r in regel] + lies_infos(infos, stand, tage)
    sauber = [b for b in bloecke if not any(re.search(r"†|\bfür verst", z) for z in [b["titel"], *b["text"]])]
    if len(sauber) < len(bloecke):
        warnung.append(f"{len(bloecke) - len(sauber)} Hinweis(e) weggelassen, weil Verstorbene darin genannt sind")
    tage.sort(key=lambda t: t["datum"])
    for t in tage:
        t["termine"].sort(key=lambda x: x["zeit"])
    if len(tage) < 2 or not any(t["termine"] for t in tage):
        raise PlanFehler("Zu wenige Termine erkannt – hat sich das Layout geändert?")
    return {"von": tage[0]["datum"], "bis": tage[-1]["datum"], "tage": tage,
            "infos": [k for b in sauber if (k := kurz(b))], "warnungen": warnung}


def lies_infos(zeilen, stand, tage):
    absaetze = []
    for abstand, text in zeilen:
        if abstand > 17 or not absaetze:
            absaetze.append([])
        absatz = absaetze[-1]
        if absatz and not re.search(r"[.!?:]$", absatz[-1]) and not (len(absatz) == 1 and re.match(r"^Am \d", text)):
            absatz[-1] += " " + text
        else:
            absatz.append(text)

    bloecke = []
    for a in absaetze:
        block = {"titel": "", "text": a}
        if len(a) > 1 and not re.search(r"[.!?:]$", a[0]):
            block = {"titel": a[0], "text": a[1:]}
        ganz = " ".join(block["text"])
        ende = None
        # "Am 23. Dezember ... von 16 bis 18 Uhr in der Musikschule" -> eigener Termin
        if block["titel"]:
            for m in re.finditer(rf"(\d{{1,2}})\.\s*({MON})\b[^.]*?\bvon (\d{{1,2}})(?:[.:](\d\d))? bis (\d{{1,2}})(?:[.:](\d\d))? Uhr"
                                 r"(?: in (?:der|unserer|dem|unserem) ([A-ZÄÖÜ]\w+)| im ([A-ZÄÖÜ]\w+))?", ganz, re.I):
                d = datum(int(m[1]), MONATE[m[2].lower()], stand)
                ende = max(ende or d, d)
                eintrag = {"zeit": f"{int(m[3]):02d}:{m[4] or '00'}", "bis": f"{int(m[5]):02d}:{m[6] or '00'}",
                           "titel": block["titel"], "ort": m[7] or m[8] or "", "notizen": []}
                ziel = next((t for t in tage if t["datum"] == d.isoformat()), None)
                if not ziel:
                    ziel = {"datum": d.isoformat(), "fest": "", "kein": False, "notizen": [], "termine": []}
                    tage.append(ziel)
                ziel["termine"].append(eintrag)
        m = re.match(r"^Am (?:\w+,?\s*)?(\d{1,2})\.\s?(\d{1,2})\.", ganz)
        if m:
            ende = datum(int(m[1]), int(m[2]), stand)
        # Folgeabsatz zum selben Thema gehört noch zum Block davor
        vor = bloecke[-1] if bloecke else None
        if vor and vor["titel"] and not block["titel"] and any(
                w[:14] in ganz for w in re.findall(r"\w{8,}", vor["titel"])):
            vor["text"] += block["text"]
            continue
        if ende:
            block["bis"] = ende.isoformat()   # danach blendet die Seite den Hinweis aus
        bloecke.append(block)
    return bloecke


# Höflichkeitssätze ohne Datum oder Uhrzeit fallen weg, der volle Text steht im PDF
FLOSKEL = re.compile(r"^(?:(?:Vielen|Herzlichen) Dank|Wir (?:freuen|bedanken) uns|Alle weiteren Informationen)[^\d]*$")
TAG = r"(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag)"


def kurz(block):
    """Macht aus ganzen Sätzen einen Eintrag: Überschrift, Zeiten, knapper Text.
    Was in kein Muster passt, bleibt wörtlich stehen."""
    titel, zeiten, texte = block["titel"], [], []
    for t in block["text"]:
        t = re.sub(r"(\d)\.(?=[A-ZÄÖÜ][a-zä])", r"\1. ", t)
        t = re.sub(r"\b(MO|DI|MI|DO|FR|SA|SO)\b", lambda m: m[1].capitalize(), t)
        t = re.sub(r'"([^"]+)"', r"„\1“", t)
        if FLOSKEL.match(t) or re.search(r"\bvon \d.* bis \d.* Uhr\b.*\bstatt\.$", t) and block.get("bis"):
            continue                                    # Termin steht schon in der Liste
        # "ROSENKRANZ-Gebete in der Kirche: Montag 8 Uhr und Freitag 15 Uhr"
        paare = re.findall(rf"({TAG})s? (?:um )?(\d{{1,2}})(?:[.:](\d\d))? Uhr", t)
        m = re.match(r"^([\w-]+?)(?:-Gebete?)?\b([^:]*):", t)
        if paare and m:
            titel = titel or m[1].capitalize()
            zeiten += [[tag, f"{h}:{mi or '00'} Uhr"] for tag, h, mi in paare]
            if m[2].strip():
                ort = m[2].strip()
                texte.append(ort[0].upper() + ort[1:])
            continue
        if not titel:
            if m := re.match(r"^Am ([A-ZÄÖÜ][\w-]*-\w+) ist (?:jeweils )?(.+)$", t):
                titel, t = m[1], m[2]
            elif m := re.match(r"^Das Ergebnis der (?:heurigen |diesjährigen )?(.+?) beläuft sich auf (.+?)\.?$", t):
                titel, t = m[1], f"Ergebnis: {m[2]}"
            elif m := re.match(r"^(?:Die|Der|Das|Unsere?) ([A-ZÄÖÜ][\w-]+) (?:ist|sind|bleibt|hat) (.+)$", t):
                titel, t = m[1], m[2]
            elif m := re.search(r"((?:„[^“]+“ )?[\w-]*[Ss]ammlung)\b", t):
                titel = m[1]
        t = re.sub(r"\bsind wir wieder\b", "wieder", t)
        texte.append((t[0].upper() + t[1:]).rstrip("."))
    if not (zeiten or texte):
        return None
    return {"titel": titel, "zeiten": zeiten, "text": texte, **({"bis": block["bis"]} if "bis" in block else {})}


# ---------- Schreiben ----------

def main():
    if len(sys.argv) > 1:
        daten, url = Path(sys.argv[1]).read_bytes(), sys.argv[2] if len(sys.argv) > 2 else SEITE
    else:
        daten, url = hole_live()
    plan = lies(*pdf_zeilen(daten))
    plan = {"quelle": SEITE, "pdf": url, **plan}
    ZIEL.mkdir(exist_ok=True)
    # Als Skript statt JSON: lädt auch per Doppelklick (file://) und in eingebetteten Rahmen
    (ZIEL / "termine.js").write_text(f"window.PLAN = {json.dumps(plan, ensure_ascii=False, indent=1)};\n", encoding="utf-8")
    jetzt = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    (ZIEL / "status.js").write_text(f"window.STATUS = {json.dumps({'geprueft': jetzt})};\n", encoding="utf-8")
    print(f"{plan['von']} bis {plan['bis']}: {sum(len(t['termine']) for t in plan['tage'])} Termine aus {url}")
    for w in plan["warnungen"]:
        print("::warning::" + w)


if __name__ == "__main__":
    try:
        main()
    except PlanFehler as e:
        sys.exit(f"::error::{e}")
