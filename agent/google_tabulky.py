"""Zápis Google tabulek na Disk přes Google Apps Script (měsíční vyhodnocení, vykon.py; DECISIONS D13).

Na serveru nejsou žádné přihlašovací údaje Googlu: v Google účtu hostitele běží malý skript
(server/google-apps-script.gs, nasazený jako webová aplikace „Spustit jako: Já“), kterému agent pošle obsah tabulky
a tajný klíč (GOOGLE_SKRIPT_URL, GOOGLE_SKRIPT_KLIC v .env). Skript založí složku a tabulku (stejný název = přepíše
obsah) a vrátí odkaz. Formát: listy = [{nazev, hodnoty: [[...]], formaty: [{radky: [od, do], sloupce: [od, do],
format}], tucne_radky: [...], zmrazit_radky, zmrazit_sloupce}], indexy od 0.
"""
import re

import requests

from . import config


class GoogleChyba(Exception):
    pass


def zapnuto():
    return bool(config.GOOGLE_SKRIPT_URL and config.GOOGLE_SKRIPT_KLIC)


def slozka_id():
    """ID složky z GOOGLE_SLOZKA – stačí zkopírovaný odkaz (…/folders/<ID>?usp=…) nebo samotné ID; jinak None."""
    hodnota = config.GOOGLE_SLOZKA
    nalezeno = re.search(r"folders/([\w-]+)", hodnota) or re.fullmatch(r"([\w-]{5,})", hodnota)
    return nalezeno.group(1) if nalezeno else None


def _posli(data, timeout=180):
    if not zapnuto():
        raise GoogleChyba("chybí GOOGLE_SKRIPT_URL nebo GOOGLE_SKRIPT_KLIC v .env")
    data = dict(data, klic=config.GOOGLE_SKRIPT_KLIC)
    if slozka_id():
        data["slozka_id"] = slozka_id()
    try:
        odpoved = requests.post(config.GOOGLE_SKRIPT_URL, json=data, timeout=timeout)
    except requests.RequestException as e:
        raise GoogleChyba(f"Google skript nedostupný ({type(e).__name__})") from None
    try:
        vysledek = odpoved.json()
    except ValueError:
        raise GoogleChyba(f"Google skript vrátil nečekanou odpověď (HTTP {odpoved.status_code}) – je nasazený "
                          "jako webová aplikace s přístupem „Kdokoli“?") from None
    if not vysledek.get("ok"):
        raise GoogleChyba(f"Google skript: {vysledek.get('chyba') or 'neznámá chyba'}")
    return vysledek


def zapis_tabulku(slozka, nazev, listy):
    """Založí nebo přepíše tabulku `nazev` ve složce GOOGLE_SLOZKA (bez ní ve složce `slozka`); vrací odkaz."""
    return _posli({"slozka": slozka, "tabulka": nazev, "listy": listy})["url"]


def over():
    """Pro `kontrola`: odpovídá skript a sedí klíč? (ok, text)"""
    if config.GOOGLE_SLOZKA and not slozka_id():
        return False, "GOOGLE_SLOZKA: nečitelný odkaz na složku v Google Disku"
    try:
        vysledek = _posli({"akce": "test"}, timeout=60)
    except GoogleChyba as e:
        return False, str(e)
    slozka = f", složka „{vysledek['slozka']}“" if vysledek.get("slozka") else ""
    return True, f"Google skript (měsíční vyhodnocení): OK{slozka}"
