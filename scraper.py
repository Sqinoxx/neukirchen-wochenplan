#!/usr/bin/env python3
"""Holt den aktuellen Wochenplan der Pfarre Neukirchen an der Enknach und
schreibt die Termine nach site/termine.js.

  python scraper.py             Live: Pfarrseite -> neuestes PDF -> termine.js
  python scraper.py plan.pdf    Lokales PDF auslesen (zum Testen)

Es wird nichts weggelassen. Was unter einer Uhrzeit weder Gottesdienst noch
Hinweis ist (vor allem Messintentionen), steht beim Termin in "intentionen".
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
KOPF = {"User-Agent": "Wochenplan-Uebersicht/1.0 (privat, 2x taeglich)"}
PAUSE = 30  # Sekunden zwischen zwei Abrufen, laut robots.txt (Request-rate: 1/30)
MAX_WARTEN = 900  # länger als 15 Minuten wartet der Scraper nicht auf den Server

TAGE = {"MO": 0, "DI": 1, "MI": 2, "DO": 3, "D0": 3, "FR": 4, "SA": 5, "SO": 6}
MONATE = {m: i for i, ms in enumerate(
    ["jänner januar", "februar feber", "märz", "april", "mai", "juni", "juli",
     "august", "september", "oktober", "november", "dezember"], 1) for m in ms.split()}
MON = "|".join(MONATE)
MON_KURZ = "jän|jan|feb|mär|apr|jun|jul|aug|sept|sep|okt|nov|dez"
R_MONATSNAME = re.compile(rf"\b(\d{{1,2}})\.\s*({MON}|{MON_KURZ})(?![a-zäöü])\.?", re.I)

# "DI 8.12./ ..." | "Sonntag 27.12. / ..." | "2. Sonntag im Jahreskreis 24.1. / ..." | "3. ADVENTSONNTAG (Gaudete) - 13.12. /..." |
# "Palmsonntag 21.3. / ..." | "CHRISTI HIMMELFAHRT - DO 6.5. / ..."
KUERZEL = r"(?:MO|DI|MI|D[O0]|FR|SA|SO)"
WTAG = r"(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)"
R_KOPF = re.compile(
    rf"^(?:(?P<tag>(?i:{KUERZEL}|{WTAG})\b\.?,?)"
    rf"|(?!KEIN)(?P<fest>.*?{WTAG.upper()}.*?\s*[-–]|(?:\d{{1,2}}\.\s*)?\w*(?i:{WTAG})\b[^†\d]*?"
    r"|(?:\d{1,2}\.\s+)?[A-ZÄÖÜ][A-ZÄÖÜ .,()–-]{3,}?))\s*"
    r"(?:(?i:de[nr])\s+)?(?P<t>\d{1,2})\.\s?(?P<m>\d{1,2})\.(?:\s?20\d\d(?![.:]?\d))?(?P<rest>.*)$")
R_ZEIT = re.compile(r"^(?:um\s+)?(?P<h>\d{1,2})(?:[.:](?P<m>[0-5]\d)(?![\d.])|(?=\s*!*\s*(?:Uhr|h)\b))"
                    r"(?:\s*(?:Uhr\s*)?(?:bis|[-–])\s*(?P<bh>\d{1,2})(?:[.:](?P<bm>[0-5]\d))?(?=\s*!*\s*Uhr\b))?"
                    r"\s*(?P<a>!*)\s*(?:(?:Uhr|h)\b)?\s*(?P<rest>.*)$")
# Uhrzeit schon in der Zeile mit dem Datum: "FR 8.1. 18.00 Hl. Messe" oder ".../ 18 Uhr Andacht"
R_ZEIT_IM_KOPF = re.compile(r"(?:^\s*[/,–-]?|/)\s*(?P<zeit>(?:um\s+)?\d{1,2}(?:[.:][0-5]\d(?![\d.])|\s?(?=(?:Uhr|h)\b)).*)$")
R_HINWEISE = re.compile(r"^(?:VERLAUTBARUNG|MITTEILUNG|ANKÜNDIGUNG|PFARRNACHRICHT)(?:EN)?\s*:?$", re.I)
R_BEICHTE = re.compile(r"^(Beicht\w*)\s+(ab|um)\s+(\d{1,2})(?:[.:](\d{2}))?\s*Uhr", re.I)
R_KEIN = re.compile(r"\bKEINE?\s+(?:Gottesdienst|Messe|Hl\. Messe|Wortgottes).*$", re.I)
DIENST = re.compile(r"Messe|gottesfeier|Gottesdienst|Andacht|Mette|Vesper|Rorate|Rosenkranz|"
                    r"Prozession|Taufe(?! des Herrn)|Firmung|Erstkommunion|Kreuzweg|Liturgie|Feier vom", re.I)
ERLAUBT = re.compile(DIENST.pattern + r"|Gestaltung|Frühstück|Pfarrheim|Pfarrcafe|Pfarrcafé|Agape|"
                     r"eingeladen|Einladung|Beicht|weihe|Segnung|Treffpunkt|anschl", re.I)
INTENTION = re.compile(r"†|\bMeinung\b|Zu Ehren|Zum Andenken|Opferstock|lebenden|Sterbetag|Geburtstag|^Fam\.|"
                       r"\bfür (?:verst|Vater|Mutter|Mama|Papa|Eltern|Gatt|Sohn|Tochter|Bruder|Schwester|Oma|Opa|Nachbar)")
# Veranstaltungen ohne Gottesdienst. Gelten nur ohne "für", das wäre eher eine Messintention
EREIGNIS = re.compile(r"Konzert|Flohmarkt|markt\b|Wanderung|Wallfahrt|Sitzung|Versammlung|Vortrag|Ausflug|Pfarrfest|Fest\b|"
                      r"Sternsing|Jungschar|Ministrant|Anbetung|Osterfeuer|Krankenkommunion|Probe\b|Treffen|Runde\b|"
                      r"Kinderkirche|Sammlung|Wahl\b|Kaffee|Kuchen|Bibel", re.I)
FUSS = re.compile(r"^(Seite \d+ von \d+|Wo\.? ?\d+\b.*\d{4}.*|Wochenplan)$")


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


def pruefe_zeitraum(plan, linktext, stand):
    """Vergleicht den Zeitraum im Linktext mit den ausgelesenen Tagen."""
    im_link = [datum(int(t), int(m), stand) for t, m in re.findall(r"(\d{1,2})\.\s?(\d{1,2})\.", linktext)]
    if im_link and (abs(max(im_link) - dt.date.fromisoformat(plan["bis"])).days > 3
                    or abs(min(im_link) - dt.date.fromisoformat(plan["von"])).days > 3):
        plan["warnungen"].append("Der Zeitraum im Link passt nicht zu den ausgelesenen Tagen")


def behalte_offene_tage(plan, alt, heute):
    """Erscheint ein neuer Plan früher, bleiben die noch offenen Tage des alten stehen."""
    offen = [t for t in alt.get("tage", []) if heute.isoformat() <= t["datum"] < plan["von"]]
    if offen:
        plan["tage"] = offen + plan["tage"]
        plan["von"] = offen[0]["datum"]


def lade_alt():
    try:
        text = (ZIEL / "termine.js").read_text(encoding="utf-8")
        return json.loads(text[text.index("{"):text.rindex("}") + 1])
    except (OSError, ValueError):
        return {}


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
    url, linktext = finde_plan(r.text)
    time.sleep(PAUSE)
    p = hole(url)
    if not p.content.startswith(b"%PDF"):
        raise PlanFehler(f"Kein PDF unter {url}")
    return p.content, url, linktext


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


def oeffentlich(text):
    """Titel oder Hinweis (True) oder Messintention (False)?"""
    return bool(text) and not INTENTION.search(text) and bool(
        ERLAUBT.search(text) or EREIGNIS.search(text) and " für " not in text)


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


def kopf(text):
    """Erkennt eine Zeile, die einen neuen Tag beginnt, auch mit "9. Jänner" statt "9.1."."""
    def zahl(m):
        monat = next(v for k, v in MONATE.items() if k.startswith(m[2].lower()[:3]))
        return f"{m[1]}.{monat}."
    return R_KOPF.match(R_MONATSNAME.sub(zahl, text, count=1))


def lies(zeilen, stand):
    tage, regel, infos = [], [], []
    tag = dienst = None
    teil = "tage"
    warnung = []

    for abstand, text in zeilen:
        if R_HINWEISE.match(text) or re.match(r"^VERLAUTBARUNG", text, re.I):
            teil = "infos"
            continue
        if teil == "infos":
            infos.append((abstand, text))
            continue
        if re.match(r"^(ROSENKRANZ|Am Herz-Jesu)", text, re.I):
            teil = "regel"
        elif teil == "regel" and kopf(text):            # nach dem Kasten kommen noch Messen
            teil = "tage"
        if teil == "regel":
            if regel and abstand < 20 and regel[-1].endswith(":"):
                regel[-1] += " " + text
            else:
                regel.append(text)
            continue

        k = kopf(text)
        if k and not INTENTION.search(k["fest"] or ""):
            d = datum(int(k["t"]), int(k["m"]), stand)
            fest = re.sub(r"[\s–-]+$", "", k["fest"] or "")
            hinten = re.search(rf"[\s,–-]+({KUERZEL}|{WTAG.upper()})\.?,?$", fest)     # "ALLERHEILIGEN - SO 1.11."
            if hinten:
                fest = fest[:hinten.start()]
            wochentag = k["tag"] or (hinten and hinten[1])
            if wochentag and TAGE[wochentag[:2].upper()] != d.weekday():
                warnung.append(f"Wochentag passt nicht zum Datum: {wochentag} {d:%d.%m.%Y}")
            tag = {"datum": d.isoformat(), "kopf": k["rest"], "fest": schoen(fest),
                   "kein": False, "notizen": [], "termine": []}
            tage.append(tag)
            dienst = None
            im_kopf = R_ZEIT_IM_KOPF.search(tag["kopf"])
            if not im_kopf:
                continue
            text, tag["kopf"] = im_kopf["zeit"], tag["kopf"][:im_kopf.start()]
        if tag is None:
            continue

        z = R_ZEIT.match(text)
        b = R_BEICHTE.match(text)
        if b:
            dahinter = text[b.end():].strip(" !.,;/-–")
            tag["termine"].append({"zeit": f"{int(b[3]):02d}:{b[4] or '00'}", "ab": b[2].lower() == "ab",
                                   "titel": b[1], "notizen": [dahinter] if dahinter else []})
        elif z and int(z["h"]) < 24:
            dienst = {"zeit": f"{int(z['h']):02d}:{z['m'] or '00'}",
                      "titel": schoen(z["rest"]) if oeffentlich(z["rest"]) else "", "notizen": []}
            if z["bh"]:
                dienst["bis"] = f"{int(z['bh']):02d}:{z['bm'] or '00'}"
            if z["a"]:
                dienst["achtung"] = True
            if z["rest"] and not dienst["titel"]:
                dienst["intentionen"] = [z["rest"]]
            tag["termine"].append(dienst)
        elif dienst is None and text[0].islower():      # Überschrift geht in der nächsten Zeile weiter
            tag["kopf"] += " " + text
        elif re.match(r"^KEINE?\b", text):
            tag["notizen"].append(re.sub(r"^KEIN(E?)\b", lambda m: "Kein" + m[1].lower(), text))
        elif oeffentlich(text):
            (dienst or tag)["notizen"].append(schoen(text))
        else:
            if re.match(r"^\W*(?:[A-ZÄÖÜ]\w*\.?,?\s*)?\d{1,2}\.\s?\d{1,2}\.(?!\d)", text):
                warnung.append(f"Zeile mit Datum nach dem {tag['datum']} nicht als Tag erkannt")
            if dienst and dienst.get("intentionen") and text[0].islower():     # umbrochene Zeile
                dienst["intentionen"][-1] += " " + text
            elif dienst:
                dienst.setdefault("intentionen", []).append(text)
            else:
                tag["notizen"].append(text)

    for t in tage:
        ueberschrift = t.pop("kopf")
        if R_KEIN.search(ueberschrift):
            t["kein"] = True
            ueberschrift = R_KEIN.sub("", ueberschrift)
        titel, feste, notizen = "", [t["fest"]] if t["fest"] else [], []
        for stueck in filter(None, (schoen(s) for s in ueberschrift.split("/"))):
            if "Gestaltung" in stueck or re.match(r"(?:nach|vor) (?:der|dem)\b|anschl", stueck, re.I):
                notizen.append(stueck[0].upper() + stueck[1:])
            elif DIENST.search(stueck) and not titel:
                titel = stueck
            else:
                feste.append(stueck)
        t["fest"] = " · ".join(feste)
        messen = [x for x in t["termine"] if not x["titel"].startswith("Beicht")]
        for x in messen:
            if not (x["titel"] or titel) and any(re.search(r"der (?:Hl\. )?Messe", n) for n in notizen):
                titel = "Hl. Messe"
            if not (x["titel"] or titel):
                warnung.append(f"{t['datum']} {x['zeit']}: Art des Termins nicht erkannt")
            x["titel"] = x["titel"] or titel or "Gottesdienst"
        if messen:
            messen[0]["notizen"] = notizen + messen[0]["notizen"]
        else:
            t["notizen"] = notizen + t["notizen"]
            if titel and not t["kein"]:
                warnung.append(f"{t['datum']}: „{titel}“ ohne Uhrzeit")
                t["notizen"].insert(0, f"{titel} (Uhrzeit fehlt im Plan)")

    bloecke = [{"titel": "", "text": [r]} for r in regel] + lies_infos(infos, stand, tage)
    tage.sort(key=lambda t: t["datum"])
    for t in tage:
        t["termine"].sort(key=lambda x: x["zeit"])
    if len(tage) < 2 or not any(t["termine"] for t in tage):
        raise PlanFehler("Zu wenige Termine erkannt – hat sich das Layout geändert?")
    return {"von": tage[0]["datum"], "bis": tage[-1]["datum"], "tage": tage,
            "infos": [k for b in bloecke if (k := kurz(b))], "warnungen": warnung}


R_DATUM = re.compile(rf"(?P<bis>\bbis (?:\w+,? )?(?:zum )?)?\b(?P<t>\d{{1,2}})\.\s?(?:(?P<mon>{MON})\b|(?P<m>\d{{1,2}})\.)(?:\s?\d{{4}}\b)?", re.I)
R_UHR = re.compile(r"(?P<ab>\bab )?\b(?P<h>\d{1,2})(?:[.:](?P<m>[0-5]\d))?(?: Uhr)?(?:\s*(?:bis|[-–])\s*(?P<bh>\d{1,2})(?:[.:](?P<bm>[0-5]\d))?)? Uhr\b")
R_ORT = re.compile(r" (?:in (?:der|unserer|dem|unserem)|im|beim) ([A-ZÄÖÜ]\w+)")


def ereignisse(satz, titel, stand):
    """Findet Termine in einem Satz: [(Datum, Eintrag)]. Fristen ("bis 10. Jänner") zählen nicht."""
    daten = list(R_DATUM.finditer(satz))
    gefunden = []
    for i, m in enumerate(daten):
        stueck = satz[m.end():daten[i + 1].start() if i + 1 < len(daten) else len(satz)]
        u = R_UHR.search(stueck) or (len(daten) == 1 and R_UHR.search(satz[:m.start()]))
        if m["bis"] or not u or int(u["h"]) > 23:
            continue
        d = datum(int(m["t"]), MONATE[m["mon"].lower()] if m["mon"] else int(m["m"]), stand)
        ort = R_ORT.search(stueck)
        eintrag = {"zeit": f"{int(u['h']):02d}:{u['m'] or '00'}", "titel": titel, "notizen": []}
        if u["bh"]:
            eintrag["bis"] = f"{int(u['bh']):02d}:{u['bm'] or '00'}"
        elif u["ab"]:
            eintrag["ab"] = True
        if ort:
            eintrag["ort"] = ort[1]
        if not titel:
            eintrag["titel"], sicher = ereignis_titel(satz)
            if not sicher:
                eintrag["notizen"] = [satz]
        gefunden.append((d, eintrag))
    return gefunden


def ereignis_titel(satz):
    """(Titel, sicher?) aus "findet ... der Flohmarkt statt" oder "laden wir zum Pfarrcafé ein"."""
    ohne = R_UHR.sub("", R_DATUM.sub("", satz))
    for muster in (r"\b(?:[Dd]er|[Dd]ie|[Dd]as|[Ee]ine?|[Uu]nsere?) ((?:[a-zäöü]+e[rsn]? )?[A-ZÄÖÜ][\w-]+)(?: [^.]*?)? (?:findet|beginnt)\b",
                   r"\b(?:findet|ist|beginnt)\b.*?\b(?:der|die|das|eine?|unsere?) ((?:[a-zäöü]+e[rsn]? )?[A-ZÄÖÜ][\w-]+)",
                   r"\b(?:laden|lädt|Einladung|eingeladen)\b.*?\b(?:zum|zur|zu einem|zu einer) ((?:[a-zäöü]+e[rsn]? )?[A-ZÄÖÜ][\w-]+)",
                   r"\b(?:zum|zur|Zum|Zur) ((?:[a-zäöü]+e[rsn]? )?[A-ZÄÖÜ][\w-]+)\b.*\b(?:laden|lädt|eingeladen)\b"):
        m = re.search(muster, ohne)
        if m:
            return re.sub(r"^([a-zäöü]+)e[rsn] ", lambda a: a[0].capitalize(), m[1]), True
    return "Termin der Pfarre", False


def lies_infos(zeilen, stand, tage):
    absaetze = []
    for abstand, text in zeilen:
        if abstand > 17 or not absaetze:
            absaetze.append([])
        absatz = absaetze[-1]
        offen = absatz and (not re.search(r"[.!?:]$", absatz[-1])
                            or re.search(r"\b\d{1,2}\.$", absatz[-1]) and re.match(rf"(?:{MON})\b", text, re.I))
        if offen and not (len(absatz) == 1 and re.match(r"^Am \d", text)):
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
        # Datum mit Uhrzeit in einem Satz -> eigener Termin in der Liste
        for satz in block["text"]:
            for d, eintrag in ereignisse(satz, block["titel"], stand):
                ende = max(ende or d, d)
                ziel = next((t for t in tage if t["datum"] == d.isoformat()), None)
                if not ziel:
                    ziel = {"datum": d.isoformat(), "fest": "", "kein": False, "notizen": [], "termine": []}
                    tage.append(ziel)
                if eintrag["zeit"] not in [x["zeit"] for x in ziel["termine"]]:     # steht nicht schon im Plan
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


TAG = r"(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag)"


def kurz(block):
    """Macht aus ganzen Sätzen einen Eintrag: Überschrift, Zeiten, Text.
    Was in kein Muster passt, bleibt wörtlich stehen."""
    titel, zeiten, texte = block["titel"], [], []
    for t in block["text"]:
        t = re.sub(r"(\d)\.(?=[A-ZÄÖÜ][a-zä])", r"\1. ", t)
        t = re.sub(r"\b(MO|DI|MI|DO|FR|SA|SO)\b", lambda m: m[1].capitalize(), t)
        t = re.sub(r'"([^"]+)"', r"„\1“", t)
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
            elif m := re.match(r"^Das Ergebnis der (?:heurigen |diesjährigen )?(.+?) (?:beläuft sich auf|beträgt) (.+?)\.?$", t):
                titel, t = m[1], f"Ergebnis: {m[2]}"
            elif m := re.match(r"^(?:Die|Der|Das|Unsere?) ([A-ZÄÖÜ][\w-]+) (?:ist|sind|bleibt|hat) (.+)$", t):
                titel, t = m[1], m[2]
            elif m := re.search(r"((?:„[^“]+“[ -])?[\w-]*[Ss]ammlung)\b", t):
                titel = m[1]
        t = re.sub(r"\bsind wir wieder\b", "wieder", t)
        texte.append((t[0].upper() + t[1:]).rstrip("."))
    if not (zeiten or texte):
        return None
    return {"titel": titel, "zeiten": zeiten, "text": texte, **({"bis": block["bis"]} if "bis" in block else {})}


# ---------- Schreiben ----------

def main():
    if len(sys.argv) > 1:
        daten, url, linktext = Path(sys.argv[1]).read_bytes(), sys.argv[2] if len(sys.argv) > 2 else SEITE, ""
    else:
        daten, url, linktext = hole_live()
    zeilen, stand = pdf_zeilen(daten)
    plan = lies(zeilen, stand)
    pruefe_zeitraum(plan, linktext, stand)
    if len(sys.argv) == 1:
        behalte_offene_tage(plan, lade_alt(), dt.date.today())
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
