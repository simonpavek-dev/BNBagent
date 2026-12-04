"""Čas odjezdu hostů do aplikace úklidů (přepínač CAS_ODJEZDU, DECISIONS D12) – aby uklízečky věděly, kdy je byt volný.

Zpráva před odjezdem (odjezdy.py, den před odjezdem v 15:00) se hosta zeptá, v kolik zhruba odjede. Čas, který host
napíše, vrátí model v poli cas_odjezdu (mozek.schema_zpravy) a agent ho zapíše přes API aplikace úklidů
(PATCH /api/agent/stays, klíč UKLIDY_API_KLIC v .env) k pobytu podle názvu bytu (uklidy_nazev) a dat pobytu.
Zapisuje se PŘESNĚ čas, který host napsal („letíme v 8“ → 08:00): pojistka je_ve_zprave pustí jen čas, který ve
zprávě hosta opravdu stojí (číslem nebo slovem) – dopočítaný nebo odhadnutý čas se nezapíše a platí standardní
check-out. Čas pozdější než check-out se taky nezapíše (pozdní check-out schvalují hostitelé). Zápisy jdou přes frontu v databázi:
když aplikace nejde, zkusí to agent v dalších cyklech (nejdéle VZDAT_PO_HODINACH) a výsledek vždy ohlásí ve skupině.
Volá `prace` (zápis po rozhodnutí o zprávě), hlavní smyčka (fronta) a `kontrola` (over).
"""
import json
import logging
import re
import unicodedata
from datetime import datetime, timedelta

import requests

from . import config, hodiny, kontext, oznameni, znalosti

log = logging.getLogger("agent")
API = "/api/agent/stays"
VZDAT_PO_HODINACH = 12
CAS = re.compile(r"^([01]?\d|2[0-3])[:.]([0-5]\d)$")

# hodiny napsané slovem (bez diakritiky, malými písmeny): angličtina, čeština, němčina
SLOVA = {slovo: hodina for hodina, slova in {
    0: "midnight pulnoc pulnoci mitternacht",
    1: "one jedna jedne jednu eins", 2: "two dve dvou druhe zwei", 3: "three tri treti drei", 4: "four ctyri ctyr vier",
    5: "five pet pate peti funf fuenf", 6: "six sest seste sesti sechs", 7: "seven sedm sedme sedmi sieben",
    8: "eight osm osme osmi acht", 9: "nine devet devate deviti neun", 10: "ten deset desate deseti zehn",
    11: "eleven jedenact jedenacte jedenacti elf",
    12: "twelve noon midday dvanact dvanacte dvanacti poledne zwolf zwoelf mittag",
}.items() for slovo in slova.split()}
CISLO = re.compile(r"(?<!\d)(\d{1,2})(?:\s*[:.h]\s*([0-5]\d))?(?!\d)")
PUL_CTVRT = re.compile(r"half|pul|halb|media|demi|mezza|quarter|ctvrt|viertel|cuarto|quart")


def zapnuto():
    return bool(config.CAS_ODJEZDU and config.UKLIDY_URL and config.UKLIDY_API_KLIC)


def normalizuj(cas):
    """„8:30“ → „08:30“; cokoli, co není čas, → None."""
    m = CAS.match(str(cas or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _bez_diakritiky(text):
    return unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()


def casy_ve_zprave(text):
    """Všechny časy, které host ve zprávě napsal (HH:MM) – číslem i slovem, ráno i odpoledne („8“ → 08:00 i 20:00),
    „půl 9“ / „halb 9“ / „quarter to 9“ / „half past 8“ (slovo půl / čtvrt těsně před číslem nebo za ním)."""
    t = _bez_diakritiky(text)
    hodiny_ve_zprave = [(int(m.group(1)), m.group(2), m.start(), m.end()) for m in CISLO.finditer(t)]
    hodiny_ve_zprave += [(SLOVA[m.group()], None, m.start(), m.end()) for m in re.finditer(r"[a-z]+", t)
                         if m.group() in SLOVA]
    casy = set()
    for h, minuty, od, do in hodiny_ve_zprave:
        if h > 24:
            continue
        moznosti = [(h, int(minuty or 0))]
        if minuty is None and PUL_CTVRT.search(t[max(0, od - 14):od]):   # „půl 9“, „quarter to 9“, „half past 8“
            moznosti += [(x, m) for x in (h - 1, h) for m in (15, 30, 45)]
        if minuty is None and PUL_CTVRT.search(t[do:do + 12]):           # „8 y media“, „huit heures et demie“
            moznosti += [(h, m) for m in (15, 30, 45)]
        casy |= {f"{(x + pul_dne) % 24:02d}:{m:02d}" for x, m in moznosti for pul_dne in (0, 12)}
    return casy


def je_ve_zprave(cas, text):
    """Pojistka: čas od modelu se zapíše, jen když ho host ve zprávě opravdu napsal (nic dopočítaného ani odhadnutého)."""
    cas = normalizuj(cas)
    return bool(cas) and cas in casy_ve_zprave(text)


def _autorizace():
    return {"Authorization": f"Bearer {config.UKLIDY_API_KLIC}"}


def zapis(db, r, cas, hlavicka, text_hosta):
    """Čas odjezdu, který host oznámil (pole cas_odjezdu z rozhodnutí modelu) → fronta zápisů, hned zkusit odeslat."""
    cas = normalizuj(cas)
    if not config.CAS_ODJEZDU or not cas or db.nastaveni(f"cas_odjezdu_{r['id']}") == cas:
        return  # žádný čas, nebo stejný čas už v aplikaci je
    if not je_ve_zprave(cas, text_hosta):
        log.warning("Čas odjezdu %s od modelu ve zprávě hosta není – nezapisuji (rezervace %s)", cas, r.get("id"))
        return
    apartman = znalosti.apartman_podle_smoobu_id((r.get("apartment") or {}).get("id"))[0] or {}
    nazev = str(apartman.get("uklidy_nazev") or "").strip()
    prijezd, odjezd = kontext._datum(r.get("arrival")), kontext._datum(r.get("departure"))
    if not odjezd or odjezd < hodiny.dnes():
        return
    if not zapnuto() or not nazev or not prijezd:
        duvod = "chybí klíč UKLIDY_API_KLIC v .env" if not zapnuto() else "byt nemá uklidy_nazev ve znalostní bázi"
        oznameni.posli(f"⚠️ Host oznámil čas odjezdu {cas}, ale do aplikace úklidů ho zapsat nejde ({duvod}) – "
                       f"zapište ho prosím ručně.\n{hlavicka}")
        return
    check_out = normalizuj((apartman.get("odjezd") or {}).get("check_out_do"))
    if check_out and cas > check_out:  # pozdní let / žádost o pozdní check-out → platí standardní check-out
        log.info("Čas odjezdu %s je po check-outu (%s) – nezapisuji (rezervace %s)", cas, check_out, r.get("id"))
        return
    fronta = [z for z in json.loads(db.nastaveni("cas_odjezdu_fronta") or "[]") if z["rezervace"] != str(r["id"])]
    fronta.append({"rezervace": str(r["id"]), "apartment": nazev, "checkIn": prijezd.isoformat(),
                   "checkOut": odjezd.isoformat(), "time": cas, "hlavicka": hlavicka,
                   "od": hodiny.ted().isoformat(timespec="seconds")})
    db.uloz_nastaveni("cas_odjezdu_fronta", json.dumps(fronta, ensure_ascii=False))
    zpracuj_frontu(db)


def _odesli(z):
    """PATCH jednoho času; vrací počet zapsaných pobytů. Síť / chyba serveru → requests.RequestException."""
    odpoved = requests.patch(config.UKLIDY_URL.rstrip("/") + API, headers=_autorizace(), timeout=20, json={
        "departures": [{k: z[k] for k in ("apartment", "checkIn", "checkOut", "time")}]})
    if odpoved.status_code >= 500:
        raise requests.HTTPError(f"HTTP {odpoved.status_code}")
    if odpoved.status_code >= 400:
        raise ValueError(f"aplikace odmítla zápis (HTTP {odpoved.status_code}"
                         + (" – neplatný klíč UKLIDY_API_KLIC" if odpoved.status_code in (401, 403) else "") + ")")
    try:
        return int((odpoved.json() or {}).get("updated") or 0)
    except (ValueError, TypeError, AttributeError):
        raise ValueError("aplikace vrátila nečekanou odpověď") from None


def zpracuj_frontu(db):
    """Každý cyklus: zapíše čekající časy odjezdu. Výsledek (zapsáno / nejde) ohlásí ve skupině."""
    fronta = json.loads(db.nastaveni("cas_odjezdu_fronta") or "[]")
    if not fronta:
        return
    zbyva = []
    for z in fronta:
        den = datetime.fromisoformat(z["checkOut"])
        popis = f"{z['apartment']} – odjezd {den.day}. {den.month}. v {z['time']}"
        try:
            zapsano = _odesli(z)
        except requests.RequestException as e:
            if hodiny.ted() - datetime.fromisoformat(z["od"]) < timedelta(hours=VZDAT_PO_HODINACH):
                log.warning("Čas odjezdu do aplikace úklidů zatím nejde (%s), zkusím znovu: %s", type(e).__name__, popis)
                zbyva.append(z)
                continue
            zapsano, chyba = None, f"aplikace úklidů nejde ani po {VZDAT_PO_HODINACH} h"
        except ValueError as e:
            zapsano, chyba = None, str(e)
        else:
            chyba = f"pobyt {z['checkIn']} – {z['checkOut']} v aplikaci úklidů není (jiná data?)"
        if zapsano:
            db.uloz_nastaveni(f"cas_odjezdu_{z['rezervace']}", z["time"])
            oznameni.posli(f"🧹 Čas odjezdu zapsán do aplikace úklidů: {popis}\n{z['hlavicka']}")
        else:
            oznameni.posli(f"⚠️ Čas odjezdu se do aplikace úklidů nezapsal – {chyba}. Zapište ho prosím ručně: "
                           f"{popis}\n{z['hlavicka']}")
    db.uloz_nastaveni("cas_odjezdu_fronta", json.dumps(zbyva, ensure_ascii=False))


def over():
    """Pro `kontrola`: funguje klíč k API aplikace úklidů? (ok, text)"""
    if not zapnuto():
        return False, "CAS_ODJEZDU: chybí UKLIDY_URL nebo UKLIDY_API_KLIC"
    dnes = hodiny.dnes().isoformat()
    try:
        odpoved = requests.get(config.UKLIDY_URL.rstrip("/") + API, params={"from": dnes, "to": dnes},
                               headers=_autorizace(), timeout=20)
    except requests.RequestException as e:
        return False, f"API aplikace úklidů nedostupné ({type(e).__name__})"
    if odpoved.status_code != 200:
        return False, f"API aplikace úklidů: HTTP {odpoved.status_code}"
    return True, "API aplikace úklidů (čas odjezdu): OK"
