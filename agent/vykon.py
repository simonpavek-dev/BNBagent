"""Měsíční vyhodnocení bytů (přepínač MESICNI_VYKON, DECISIONS D13): obsazenost, průměrná cena za noc a tržba
za měsíc a byt. Každý měsíc jedna Google tabulka ve složce na Disku (google_tabulky.py): list Souhrn (všechny byty
pod sebou) a list pro každý byt (ukazatele, srovnání s minulým měsícem, poznámky, rezervace bez jmen hostů).

Data jsou ze Smoobu (rezervace, které do měsíce zasahují). Výpočet:
- noci pobytu se rozdělí do měsíců (pobyt 30. 10.–3. 11. = 2 noci v říjnu, 2 v listopadu), tržba a provize podle
  počtu nocí; storna se nepočítají, blokace se jen uvedou v poznámce,
- obsazenost = prodané noci / všechny noci měsíce (blokované noci se počítají jako neobsazené),
- průměrná cena za noc = hrubá tržba / prodané noci,
- hrubá tržba = cena rezervace ve Smoobu, čistá = hrubá − provize platformy (commission-included); kde Smoobu
  provizi nezná, čistá tržba je bez ní a list to uvede,
- měna: z detailu ceny (price-details), jinak podle kanálu (MENA_KANALU); přepočet na Kč kurzem ČNB ke dni příjezdu.

Tabulka aktuálního měsíce se přepisuje každý den v MESICNI_VYKON_CAS (23:00) – je k dispozici už během měsíce;
poslední den v měsíci jde do skupiny jen odkaz (hlavní smyčka, zkontroluj). Na vyžádání /tabulka <měsíc> (odpovez)
či `python -m agent vykon <měsíc…> [--do-skupiny]`.
"""
import calendar
import logging
import re
import unicodedata
from datetime import date, datetime, timedelta

from . import config, google_tabulky, hodiny, kontext, kurzy, oznameni, znalosti

log = logging.getLogger("agent")
SLOZKA = "Conrad – výkon bytů"
ZKUSIT_ZNOVU_PO_MINUTACH = 20
MESICE = ("leden", "únor", "březen", "duben", "květen", "červen", "červenec", "srpen", "září", "říjen", "listopad",
          "prosinec")
MESICE_2P = ("ledna", "února", "března", "dubna", "května", "června", "července", "srpna", "září", "října",
             "listopadu", "prosince")
KC = '#,##0 "Kč"'
PROCENTA = "0.0%"
ZMENA_PROCENT = "+0.0%;-0.0%;0.0%"
ZMENA_PB = '+0.0" p.b.";-0.0" p.b.";0.0" p.b."'
NOCI = "0.0"


# ---------------------------------------------------------------- měsíc

def _bez_diakritiky(text):
    return unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()


def _predchozi(rok, mesic):
    return (rok - 1, 12) if mesic == 1 else (rok, mesic - 1)


def nazev_mesice(rok, mesic):
    return f"{MESICE[mesic - 1]} {rok}"


def mesic_z_textu(text, dnes):
    """„listopad“, „listopadu 2026“, „2026-11“, „11/2026“, „11.2026“, prázdné = aktuální měsíc → (rok, měsíc), jinak None.
    Měsíc bez roku = poslední takový měsíc, který už začal."""
    t = _bez_diakritiky(text).strip()
    if not t:
        return dnes.year, dnes.month
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", t) or re.fullmatch(r"(\d{1,2})\s*[/.]\s*(\d{4})", t)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        rok, mesic = (a, b) if a > 12 else (b, a)
        return (rok, mesic) if 1 <= mesic <= 12 else None
    m = re.fullmatch(r"([a-z]+)(?:\s+(\d{4}))?", t)
    if not m:
        return None
    jmena = {_bez_diakritiky(j): i + 1 for i, j in enumerate(MESICE)}
    jmena.update({_bez_diakritiky(j): i + 1 for i, j in enumerate(MESICE_2P)})
    mesic = jmena.get(m.group(1))
    if not mesic:
        return None
    if m.group(2):
        return int(m.group(2)), mesic
    return (dnes.year, mesic) if mesic <= dnes.month else (dnes.year - 1, mesic)


# ---------------------------------------------------------------- výpočet

def _mena(r):
    nalezena = re.search(r"\b(CZK|EUR|USD|GBP|PLN|CHF)\b", str(r.get("price-details") or ""))
    if nalezena:
        return nalezena.group(1)
    kanal = ((r.get("channel") or {}).get("name") or "").strip()
    return config.MENA_KANALU.get(kanal, "CZK")


def _kanal(r):
    nazev = ((r.get("channel") or {}).get("name") or "").strip()
    return "Airbnb" if "airbnb" in nazev.lower() else "Booking.com" if "booking" in nazev.lower() else (nazev or "Jiný")


def spocitej(smoobu, rok, mesic, db=None):
    """Ukazatele za měsíc pro každý byt ze znalostní báze: {"rok", "mesic", "byty": [...]}."""
    zacatek = date(rok, mesic, 1)
    konec = date(rok, mesic, calendar.monthrange(rok, mesic)[1]) + timedelta(days=1)  # první den dalšího měsíce
    vsechny = smoobu.rezervace_v_obdobi(zacatek, konec - timedelta(days=1))
    byty = []
    for _, byt in znalosti.vsechny_apartmany():
        smoobu_id = str(byt.get("smoobu_id") or "").strip()
        b = {"byt": byt.get("nazev") or smoobu_id, "smoobu_id": smoobu_id, "noci_mesice": (konec - zacatek).days,
             "prodane_noci": 0, "blokovane_noci": 0, "blokace": [], "hruba": 0.0, "provize": 0.0, "bez_provize": 0,
             "bez_ceny": 0, "kanaly": {}, "rezervace": [], "meny": set()}
        for r in vsechny:
            if str((r.get("apartment") or {}).get("id")) != smoobu_id or r.get("type") == "cancellation":
                continue
            prijezd, odjezd = kontext._datum(r.get("arrival")), kontext._datum(r.get("departure"))
            if not prijezd or not odjezd or odjezd <= prijezd:
                continue
            noci_celkem = (odjezd - prijezd).days
            noci = (min(odjezd, konec) - max(prijezd, zacatek)).days
            if noci <= 0:
                continue
            if r.get("is-blocked-booking"):
                b["blokovane_noci"] += noci
                b["blokace"].append((max(prijezd, zacatek), min(odjezd, konec)))
                continue
            podil = noci / noci_celkem
            mena = _mena(r)
            kurz = kurzy.kurz(mena, prijezd, db)
            cena = float(r.get("price") or 0)
            provize = r.get("commission-included")
            hruba = cena * kurz * podil
            provize_kc = float(provize) * kurz * podil if provize is not None else None
            b["prodane_noci"] += noci
            b["hruba"] += hruba
            b["provize"] += provize_kc or 0.0
            b["bez_provize"] += provize is None and cena > 0
            b["bez_ceny"] += cena <= 0
            b["kanaly"][_kanal(r)] = b["kanaly"].get(_kanal(r), 0) + noci
            if mena != "CZK":
                b["meny"].add(mena)
            b["rezervace"].append({
                "id": str(r.get("id")), "prijezd": prijezd, "odjezd": odjezd, "noci_celkem": noci_celkem,
                "noci": noci, "kanal": _kanal(r), "cena": cena, "mena": mena, "kurz": kurz, "hruba": hruba,
                "provize": provize_kc, "hoste": (r.get("adults") or 0) + (r.get("children") or 0)})
        b["rezervace"].sort(key=lambda x: (x["prijezd"], x["id"]))
        b["obsazenost"] = b["prodane_noci"] / b["noci_mesice"]
        b["adr"] = b["hruba"] / b["prodane_noci"] if b["prodane_noci"] else None
        b["cista"] = b["hruba"] - b["provize"]
        b["rezervaci"] = len(b["rezervace"])
        b["prumerna_delka"] = (sum(x["noci_celkem"] for x in b["rezervace"]) / b["rezervaci"]) if b["rezervaci"] else None
        byty.append(b)
    return {"rok": rok, "mesic": mesic, "byty": byty}


def _celkem(vysledek):
    byty = vysledek["byty"]
    prodane, noci = sum(b["prodane_noci"] for b in byty), sum(b["noci_mesice"] for b in byty)
    hruba, provize = sum(b["hruba"] for b in byty), sum(b["provize"] for b in byty)
    rezervaci = sum(b["rezervaci"] for b in byty)
    kanaly = {}
    for b in byty:
        for k, n in b["kanaly"].items():
            kanaly[k] = kanaly.get(k, 0) + n
    return {"byt": "Celkem", "prodane_noci": prodane, "noci_mesice": noci, "obsazenost": prodane / noci if noci else 0,
            "hruba": hruba, "provize": provize, "cista": hruba - provize, "adr": hruba / prodane if prodane else None,
            "rezervaci": rezervaci, "kanaly": kanaly, "blokovane_noci": sum(b["blokovane_noci"] for b in byty),
            "bez_provize": sum(b["bez_provize"] for b in byty),
            "prumerna_delka": (sum(x["noci_celkem"] for b in byty for x in b["rezervace"]) / rezervaci) if rezervaci else None}


# ---------------------------------------------------------------- listy tabulky

def _podil(b, kanal):
    """Podíl prodaných nocí z kanálu; bez dat (žádný minulý měsíc) None."""
    return b["kanaly"].get(kanal, 0) / b["prodane_noci"] if b and b.get("prodane_noci") else None


def _zmena(ted, pred):
    return None if ted is None or not pred else ted / pred - 1


def _zmena_pb(ted, pred):
    return None if ted is None or pred is None else (ted - pred) * 100


def _tvar(n, jeden, dva_az_ctyri, pet):
    """Český tvar podle počtu: 1 noc, 2 noci, 5 nocí."""
    return jeden if n == 1 else dva_az_ctyri if 2 <= n <= 4 else pet


def _den(d):
    return f"{d.day}. {d.month}."


def _poznamky(b, rok, mesic):
    out = []
    if b["blokovane_noci"]:
        obdobi = ", ".join(f"{_den(od)}–{_den(do)}" for od, do in b["blokace"])
        out.append(f"Blokované noci: {b['blokovane_noci']} ({obdobi}) – v obsazenosti se počítají jako neobsazené.")
    if b["bez_provize"]:
        n = b["bez_provize"]
        out.append(f"U {n} {_tvar(n, 'rezervace', 'rezervací', 'rezervací')} Smoobu nezná provizi platformy – čistá "
                   "tržba je bez ní, tedy "
                   "ve skutečnosti nižší.")
    if b.get("bez_ceny"):
        n = b["bez_ceny"]
        out.append(f"{n} {_tvar(n, 'rezervace nemá', 'rezervace nemají', 'rezervací nemá')} ve Smoobu cenu – "
                   "v tržbě chybí.")
    if b.get("meny"):
        out.append(f"Ceny v {', '.join(sorted(b['meny']))} přepočteny kurzem ČNB ke dni příjezdu.")
    if config.VYKON_DATA_OD and date(rok, mesic, 1) < config.VYKON_DATA_OD:
        out.append(f"Smoobu má úplná data až od {_den(config.VYKON_DATA_OD)}{config.VYKON_DATA_OD.year} – "
                   "dřívější pobyty mohou chybět.")
    return out


def _list_souhrn(ted, pred, vytvoreno):
    rok, mesic = ted["rok"], ted["mesic"]
    hlavicka = ["Byt", "Obsazenost", "Prodané noci", "Noci v měsíci", "Průměrná cena za noc (Kč)", "Tržba hrubá (Kč)",
                "Provize platforem (Kč)", "Tržba čistá (Kč)", "Rezervací", "Průměrná délka pobytu (noci)",
                "Podíl Airbnb", "Podíl Booking.com", "Obsazenost – změna", "Tržba – změna", "Poznámka"]
    hodnoty = [[f"Výkon bytů – {nazev_mesice(rok, mesic)}"],
               [f"Aktualizováno {vytvoreno:%-d. %-m. %Y %H:%M} · data ze Smoobu · srovnání s měsícem "
                f"{nazev_mesice(*_predchozi(rok, mesic))}"
                + (" · průběžný stav: měsíc ještě neskončil, rezervované noci do konce měsíce se už počítají"
                   if vytvoreno.date() < date(rok, mesic, calendar.monthrange(rok, mesic)[1]) else "")],
               [], hlavicka]
    predchozi = {b["smoobu_id"]: b for b in pred["byty"]}
    radky = [(b, predchozi.get(b["smoobu_id"])) for b in ted["byty"]] + [(_celkem(ted), _celkem(pred))]
    for b, p in radky:
        poznamka = []
        if b["blokovane_noci"]:
            n = b["blokovane_noci"]
            poznamka.append(f"blokováno {n} {_tvar(n, 'noc', 'noci', 'nocí')}")
        if b["bez_provize"]:
            poznamka.append(f"{b['bez_provize']}× bez provize")
        hodnoty.append([b["byt"], b["obsazenost"], b["prodane_noci"], b["noci_mesice"], b["adr"], b["hruba"],
                        b["provize"], b["cista"], b["rezervaci"], b["prumerna_delka"], _podil(b, "Airbnb"),
                        _podil(b, "Booking.com"), _zmena_pb(b["obsazenost"], (p or {}).get("obsazenost")),
                        _zmena(b["hruba"], (p or {}).get("hruba")), ", ".join(poznamka)])
    prvni, posledni = 4, len(hodnoty) - 1
    poznamky = _poznamky({"blokovane_noci": 0, "bez_provize": 0, "meny": set().union(*(b["meny"] for b in ted["byty"]))},
                         rok, mesic)
    if poznamky:
        hodnoty += [[], ["Poznámky"]] + [[p] for p in poznamky]
    return {"nazev": "Souhrn", "hodnoty": hodnoty,
            "tucne_radky": [0, 3, posledni] + ([posledni + 2] if poznamky else []),
            "zmrazit_radky": 4, "zmrazit_sloupce": 1,
            "formaty": [{"radky": [prvni, posledni], "sloupce": [1, 1], "format": PROCENTA},
                        {"radky": [prvni, posledni], "sloupce": [4, 7], "format": KC},
                        {"radky": [prvni, posledni], "sloupce": [9, 9], "format": NOCI},
                        {"radky": [prvni, posledni], "sloupce": [10, 11], "format": PROCENTA},
                        {"radky": [prvni, posledni], "sloupce": [12, 12], "format": ZMENA_PB},
                        {"radky": [prvni, posledni], "sloupce": [13, 13], "format": ZMENA_PROCENT}]}


def _list_bytu(b, p, rok, mesic):
    p = p or {}
    nazev, nazev_pred = nazev_mesice(rok, mesic), nazev_mesice(*_predchozi(rok, mesic))
    ukazatele = [  # (název, hodnota teď, minule, změna, formát hodnoty, formát změny)
        ("Obsazenost", b["obsazenost"], p.get("obsazenost"), _zmena_pb(b["obsazenost"], p.get("obsazenost")),
         PROCENTA, ZMENA_PB),
        ("Průměrná cena za noc (Kč)", b["adr"], p.get("adr"), _zmena(b["adr"], p.get("adr")), KC, ZMENA_PROCENT),
        ("Tržba hrubá (Kč)", b["hruba"], p.get("hruba"), _zmena(b["hruba"], p.get("hruba")), KC, ZMENA_PROCENT),
        ("Provize platforem (Kč)", b["provize"], p.get("provize"), _zmena(b["provize"], p.get("provize")), KC,
         ZMENA_PROCENT),
        ("Tržba čistá (Kč)", b["cista"], p.get("cista"), _zmena(b["cista"], p.get("cista")), KC, ZMENA_PROCENT),
        ("Prodané noci", b["prodane_noci"], p.get("prodane_noci"), _zmena(b["prodane_noci"], p.get("prodane_noci")),
         "0", ZMENA_PROCENT),
        ("Noci v měsíci", b["noci_mesice"], p.get("noci_mesice"), None, "0", ZMENA_PROCENT),
        ("Počet rezervací", b["rezervaci"], p.get("rezervaci"), _zmena(b["rezervaci"], p.get("rezervaci")), "0",
         ZMENA_PROCENT),
        ("Průměrná délka pobytu (noci)", b["prumerna_delka"], p.get("prumerna_delka"),
         _zmena(b["prumerna_delka"], p.get("prumerna_delka")), NOCI, ZMENA_PROCENT),
        ("Podíl Airbnb (noci)", _podil(b, "Airbnb"), _podil(p, "Airbnb"),
         _zmena_pb(_podil(b, "Airbnb"), _podil(p, "Airbnb")), PROCENTA, ZMENA_PB),
        ("Podíl Booking.com (noci)", _podil(b, "Booking.com"), _podil(p, "Booking.com"),
         _zmena_pb(_podil(b, "Booking.com"), _podil(p, "Booking.com")), PROCENTA, ZMENA_PB),
    ]
    hodnoty = [[f"{b['byt']} – {nazev}"], [], ["Ukazatel", nazev, nazev_pred, "Změna"]]
    formaty = []
    for i, (popis, ted, minule, zmena, fmt, fmt_zmeny) in enumerate(ukazatele, start=len(hodnoty)):
        hodnoty.append([popis, ted, minule, zmena])
        formaty += [{"radky": [i, i], "sloupce": [1, 2], "format": fmt},
                    {"radky": [i, i], "sloupce": [3, 3], "format": fmt_zmeny}]
    tucne = [0, 2]
    poznamky = _poznamky(b, rok, mesic)
    if poznamky:
        hodnoty += [[], ["Poznámky"]] + [[x] for x in poznamky]
        tucne.append(len(hodnoty) - len(poznamky) - 1)
    hodnoty += [[], ["Rezervace v měsíci (bez jmen hostů)"]]
    tucne.append(len(hodnoty) - 1)
    hodnoty.append(["Příjezd", "Odjezd", "Nocí celkem", "Nocí v měsíci", "Kanál", "Cena rezervace", "Měna", "Kurz ČNB",
                    "Tržba v měsíci (Kč)", "Provize v měsíci (Kč)", "Čistá v měsíci (Kč)", "Hosté", "ID ve Smoobu"])
    tucne.append(len(hodnoty) - 1)
    prvni = len(hodnoty)
    for x in b["rezervace"]:
        hodnoty.append([x["prijezd"].isoformat(), x["odjezd"].isoformat(), x["noci_celkem"], x["noci"], x["kanal"],
                        x["cena"], x["mena"], x["kurz"], x["hruba"], x["provize"],
                        None if x["provize"] is None else x["hruba"] - x["provize"], x["hoste"], x["id"]])
    if b["rezervace"]:
        posledni = len(hodnoty) - 1
        formaty += [{"radky": [prvni, posledni], "sloupce": [5, 5], "format": "#,##0.00"},
                    {"radky": [prvni, posledni], "sloupce": [7, 7], "format": "0.000"},
                    {"radky": [prvni, posledni], "sloupce": [8, 10], "format": KC}]
    return {"nazev": b["byt"], "hodnoty": hodnoty, "formaty": formaty,
            "tucne_radky": tucne, "zmrazit_radky": 0, "zmrazit_sloupce": 1}


def nazev_tabulky(rok, mesic):
    return f"Výkon bytů {rok}-{mesic:02d} ({MESICE[mesic - 1]})"


def vytvor(smoobu, db, rok, mesic):
    """Spočítá měsíc (a minulý pro srovnání), zapíše Google tabulku a vrátí odkaz na ni."""
    ted = spocitej(smoobu, rok, mesic, db)
    pred = spocitej(smoobu, *_predchozi(rok, mesic), db)
    predchozi = {b["smoobu_id"]: b for b in pred["byty"]}
    listy = [_list_souhrn(ted, pred, hodiny.ted())] + [_list_bytu(b, predchozi.get(b["smoobu_id"]), rok, mesic)
                                                       for b in ted["byty"]]
    url = google_tabulky.zapis_tabulku(SLOZKA, nazev_tabulky(rok, mesic), listy)
    db.uloz_nastaveni(f"vykon_url_{rok}-{mesic:02d}", url)
    return url


def _odkaz(rok, mesic, url, prubezne=False):
    """Zpráva do skupiny – jen odkaz na tabulku, bez komentáře (hostitelé, 4. 12.)."""
    return f"📊 Výkon bytů – {nazev_mesice(rok, mesic)}{' (průběžně)' if prubezne else ''}\n{url}"


# ---------------------------------------------------------------- kdy

def _posledni_den(d):
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _cas_aktualizace():
    try:
        return datetime.strptime(config.MESICNI_VYKON_CAS, "%H:%M").time()
    except ValueError:
        return datetime.strptime("23:00", "%H:%M").time()


def _klic(co, rok, mesic):
    return f"vykon_{co}_{rok}-{mesic:02d}"


def zkontroluj(smoobu, db):
    """Hlavní smyčka. Každý den od MESICNI_VYKON_CAS (23:00) jednou přepíše tabulku aktuálního měsíce – do skupiny
    nic. Poslední den v měsíci pak pošle do skupiny odkaz. Nepovede-li se to do půlnoci, dokončí to další den
    (měsíc, který se denně aktualizoval a odkaz za něj ještě nešel). Opakuje se po ZKUSIT_ZNOVU_PO_MINUTACH."""
    if not config.MESICNI_VYKON:
        return
    ted = hodiny.ted()
    pokus = db.nastaveni("vykon_pokus")
    if pokus and ted - datetime.fromisoformat(pokus) < timedelta(minutes=ZKUSIT_ZNOVU_PO_MINUTACH):
        return
    pred = _predchozi(ted.year, ted.month)
    if db.nastaveni(_klic("denne", *pred)) and not db.nastaveni(_klic("odeslano", *pred)):
        _aktualizuj(smoobu, db, ted, *pred, denni=False, posli_odkaz=True)
    elif ted.time() >= _cas_aktualizace() and db.nastaveni("vykon_den") != ted.date().isoformat():
        _aktualizuj(smoobu, db, ted, ted.year, ted.month, denni=True, posli_odkaz=_posledni_den(ted.date()))


def _aktualizuj(smoobu, db, ted, rok, mesic, denni, posli_odkaz):
    db.uloz_nastaveni("vykon_pokus", ted.isoformat(timespec="seconds"))
    try:
        url = vytvor(smoobu, db, rok, mesic)
    except Exception as e:
        log.exception("Výkon bytů %s-%02d", rok, mesic)
        vcera = (ted.date() - timedelta(days=1)).isoformat()
        hlasit = posli_odkaz or (db.nastaveni("vykon_den") or "") < vcera   # průběžně až druhý den chyb
        if hlasit and db.nastaveni("vykon_chyba_den") != ted.date().isoformat():
            db.uloz_nastaveni("vykon_chyba_den", ted.date().isoformat())
            oznameni.posli(f"⚠️ Výkon bytů za {nazev_mesice(rok, mesic)} se nepodařilo uložit do Google tabulky: "
                           f"{str(e)[:200]}. Zkouším to znovu.")
        return
    db.uloz_nastaveni("vykon_pokus", "")
    db.uloz_nastaveni(_klic("denne", rok, mesic), ted.isoformat(timespec="seconds"))
    if denni:
        db.uloz_nastaveni("vykon_den", ted.date().isoformat())
    log.info("Výkon bytů %s-%02d aktualizován: %s", rok, mesic, url)
    if posli_odkaz:
        oznameni.posli(_odkaz(rok, mesic, url))
        db.uloz_nastaveni(_klic("odeslano", rok, mesic), ted.isoformat(timespec="seconds"))


def posli_odkazy(smoobu, db, mesice):
    """Jednorázově do skupiny (CLI `vykon … --do-skupiny`): tabulky zadaných měsíců přepočítá a pošle jednu zprávu
    s odkazy. Měsíc, který se nepovede, je ve zprávě jako ⚠️."""
    dnes = hodiny.ted().date()
    casti = []
    for rok, mesic in mesice:
        try:
            casti.append(_odkaz(rok, mesic, vytvor(smoobu, db, rok, mesic), prubezne=(rok, mesic) == (dnes.year, dnes.month)))
        except Exception as e:
            log.exception("Výkon bytů %s-%02d", rok, mesic)
            casti.append(f"⚠️ Výkon bytů za {nazev_mesice(rok, mesic)} se nepodařilo uložit do Google tabulky: "
                         f"{str(e)[:200]}")
    text = "\n\n".join(casti)
    oznameni.posli(text)
    return text


def odpovez(smoobu, db, prikaz_id, text):
    """/tabulka <měsíc> ve skupině hostitelů (bez měsíce = aktuální) – přepočítá tabulku a odpoví odkazem."""
    if not config.MESICNI_VYKON:
        oznameni.posli_hned("Měsíční vyhodnocení je vypnuté (MESICNI_VYKON v .env).", odpoved_na=prikaz_id)
        return
    dnes = hodiny.ted().date()
    mesic = mesic_z_textu(text, dnes)
    if not mesic:
        oznameni.posli_hned("Napiš měsíc, např. /tabulka listopad, /tabulka 2026-11 (bez měsíce = aktuální měsíc).",
                            odpoved_na=prikaz_id)
        return
    if mesic > (dnes.year, dnes.month):
        oznameni.posli_hned(f"{nazev_mesice(*mesic).capitalize()} je budoucí měsíc – vyhodnotit jde jen měsíc, "
                            "který už začal.", odpoved_na=prikaz_id)
        return
    oznameni.akce_psani()
    try:
        url = vytvor(smoobu, db, *mesic)
    except Exception as e:
        log.exception("Měsíční vyhodnocení na vyžádání")
        oznameni.posli_hned(f"⚠️ Výkon bytů za {nazev_mesice(*mesic)} se nepodařilo vytvořit: {str(e)[:200]}",
                            odpoved_na=prikaz_id)
        return
    oznameni.posli_hned(_odkaz(*mesic, url, prubezne=mesic == (dnes.year, dnes.month)), odpoved_na=prikaz_id)
