"""Kurzy ČNB pro přepočet cen rezervací na Kč (měsíční vyhodnocení, vykon.py).

Denní kurzy devizového trhu ČNB (textový soubor pro zadané datum; o víkendu a svátku ČNB vrátí poslední platný
kurz). Stažené kurzy si agent pamatuje v databázi (nastavení cnb_kurzy_<datum>), aby je nestahoval znovu.
"""
import json
import logging

import requests

log = logging.getLogger("agent")
URL = ("https://www.cnb.cz/cs/financni-trhy/devizovy-trh/kurzy-devizoveho-trhu/kurzy-devizoveho-trhu/"
       "denni_kurz.txt")


class KurzChyba(Exception):
    pass


def _stahni(den):
    """{kód měny: Kč za 1 jednotku} pro daný den."""
    try:
        odpoved = requests.get(URL, params={"date": den.strftime("%d.%m.%Y")}, timeout=20)
        odpoved.raise_for_status()
    except requests.RequestException as e:
        raise KurzChyba(f"kurzy ČNB nejdou stáhnout ({type(e).__name__})") from None
    kurzy = {}
    for radek in odpoved.text.splitlines()[2:]:
        casti = radek.split("|")
        if len(casti) == 5:
            try:
                kurzy[casti[3]] = float(casti[4].replace(",", ".")) / float(casti[2])
            except ValueError:
                continue
    if not kurzy:
        raise KurzChyba("kurzy ČNB: nečekaný formát souboru")
    return kurzy


def kurz(mena, den, db=None):
    """Kolik Kč stojí 1 jednotka měny `mena` podle ČNB k danému dni."""
    mena = (mena or "CZK").upper()
    if mena == "CZK":
        return 1.0
    klic = f"cnb_kurzy_{den.isoformat()}"
    kurzy = json.loads(db.nastaveni(klic) or "{}") if db else {}
    if not kurzy:
        kurzy = _stahni(den)
        if db:
            db.uloz_nastaveni(klic, json.dumps(kurzy))
    if mena not in kurzy:
        raise KurzChyba(f"ČNB nemá kurz měny {mena}")
    return kurzy[mena]
