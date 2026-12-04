"""Měsíční vyhodnocení bytů (přepínač MESICNI_VYKON, D13): obsazenost, průměrná cena za noc, tržba hrubá i čistá
v Kč, každý měsíc jedna Google tabulka (Souhrn + list pro každý byt) přes Google Apps Script.
Síť se nevolá – Smoobu, kurzy ČNB i Google jsou náhražky. Data jsou smyšlená."""
import json
from datetime import date, datetime
from types import SimpleNamespace as NS

import pytest
import requests

from agent import config, google_tabulky, hodiny, kurzy, telegram_ovladani, vykon

URL = "https://script.google.test/exec"
TABULKA = "https://docs.google.test/spreadsheets/d/abc/edit"


_json = json   # parametr requests.post se jmenuje json


class FakeGoogle:
    """Apps Script webová aplikace: zaznamená poslané tabulky a vrátí odkaz."""

    def __init__(self, monkeypatch):
        self.poslane, self.odpovedi = [], []
        monkeypatch.setattr(requests, "post", self.post)

    def post(self, url, json=None, timeout=None):
        self.poslane.append({"url": url, "json": _json.loads(_json.dumps(json))})   # jako po síti: jen JSON
        o = self.odpovedi.pop(0) if self.odpovedi else {"ok": True, "url": TABULKA}
        if isinstance(o, Exception):
            raise o
        return NS(status_code=200, json=lambda: o, text="")


@pytest.fixture
def mesic(svet, monkeypatch):
    monkeypatch.setattr(config, "MESICNI_VYKON", True)
    monkeypatch.setattr(config, "GOOGLE_SKRIPT_URL", URL)
    monkeypatch.setattr(config, "GOOGLE_SKRIPT_KLIC", "test-klic")
    monkeypatch.setattr(kurzy, "kurz", lambda mena, den, db=None: {"CZK": 1.0, "EUR": 25.0}[mena])
    svet.google = FakeGoogle(monkeypatch)
    s = svet.smoobu
    # listopad 2026 (30 nocí), Testbyt
    r = s.pridej_rezervaci("R1", date(2026, 11, 3), date(2026, 11, 7), kanal="Airbnb")       # 4 noci v listopadu
    r.update(price=10000, **{"commission-included": 1875.0, "price-details": "Payout - CZK 8125"})
    r = s.pridej_rezervaci("R2", date(2026, 10, 30), date(2026, 11, 3), kanal="Booking.com")  # 2 noci v říjnu, 2 v listopadu
    r.update(price=400, **{"commission-included": None, "price-details": ""})                 # EUR, provize neznámá
    r = s.pridej_rezervaci("R3", date(2026, 11, 10), date(2026, 11, 15), kanal="Airbnb")     # storno – nepočítá se
    r.update(price=9000, type="cancellation")
    r = s.pridej_rezervaci("R4", date(2026, 11, 20), date(2026, 11, 22), kanal="Blocked channel")
    r.update(price=0, **{"is-blocked-booking": True})                                       # 2 blokované noci
    r = s.pridej_rezervaci("R5", date(2026, 10, 28), date(2026, 11, 1), kanal="Airbnb")      # odjezd 1. 11. – v listopadu 0 nocí
    r.update(price=8000, **{"commission-included": 1500.0})
    return svet


def _byt(vysledek):
    [b] = vysledek["byty"]
    return b


# ---------------------------------------------------------------- výpočty

def test_vypocet_mesice(mesic):
    b = _byt(vykon.spocitej(mesic.smoobu, 2026, 11))
    assert b["byt"] == "Testbyt" and b["noci_mesice"] == 30 and b["prodane_noci"] == 6
    assert b["obsazenost"] == pytest.approx(6 / 30)                  # blokace se počítají jako neobsazené
    assert b["blokovane_noci"] == 2
    assert b["hruba"] == pytest.approx(10000 + 400 * 25 / 2)         # Booking EUR → Kč, polovina nocí v listopadu
    assert b["adr"] == pytest.approx(15000 / 6)
    assert b["provize"] == pytest.approx(1875) and b["cista"] == pytest.approx(15000 - 1875)
    assert b["bez_provize"] == 1                                       # R2 – čistá tržba neúplná
    assert b["rezervaci"] == 2 and b["prumerna_delka"] == pytest.approx(4)
    assert b["kanaly"] == {"Airbnb": 4, "Booking.com": 2}
    assert [r["id"] for r in b["rezervace"]] == ["R2", "R1"]


def test_rijen_dostane_druhou_polovinu_a_odjezd_1_11(mesic):
    b = _byt(vykon.spocitej(mesic.smoobu, 2026, 10))
    assert b["prodane_noci"] == 2 + 4 and b["noci_mesice"] == 31      # R2: 30. a 31. 10., R5: 28.–31. 10. (4 noci)
    assert b["hruba"] == pytest.approx(5000 + 8000)


def test_mena_z_detailu_ceny_ma_prednost(mesic):
    mesic.smoobu.rezervace["R2"]["price-details"] = "Total - CZK 4000"
    assert _byt(vykon.spocitej(mesic.smoobu, 2026, 11))["hruba"] == pytest.approx(10000 + 400 * 2 / 4)  # 400 Kč, ne €


def test_kurz_ke_dni_prijezdu(mesic, monkeypatch):
    dny = []
    monkeypatch.setattr(kurzy, "kurz", lambda mena, den, db=None: dny.append((mena, den)) or (25.0 if mena == "EUR" else 1.0))
    vykon.spocitej(mesic.smoobu, 2026, 11)
    assert ("EUR", date(2026, 10, 30)) in dny and ("EUR", date(2026, 11, 3)) not in dny


@pytest.mark.parametrize("n, cekany", [(1, "1 noc"), (2, "2 noci"), (4, "4 noci"), (5, "5 nocí"), (0, "0 nocí")])
def test_cesky_tvar(n, cekany):
    assert f"{n} {vykon._tvar(n, 'noc', 'noci', 'nocí')}" == cekany


def test_prazdny_mesic(mesic):
    b = _byt(vykon.spocitej(mesic.smoobu, 2026, 6))
    assert b["prodane_noci"] == 0 and b["obsazenost"] == 0 and b["adr"] is None and b["hruba"] == 0


# ---------------------------------------------------------------- tabulka

def test_tabulka_souhrn_a_list_bytu(mesic):
    url = vykon.vytvor(mesic.smoobu, mesic.db, 2026, 11)
    assert url == TABULKA
    [p] = mesic.google.poslane
    data = p["json"]
    assert p["url"] == URL and data["klic"] == "test-klic" and data["slozka"] == "Conrad – výkon bytů"
    assert data["tabulka"] == "Výkon bytů 2026-11 (listopad)"
    assert [l["nazev"] for l in data["listy"]] == ["Souhrn", "Testbyt"]
    souhrn, byt = data["listy"]
    text = json.dumps(data, ensure_ascii=False)
    assert "Test Host" not in text and "Test" + " Host" not in text      # bez jmen hostů
    radek = next(r for r in souhrn["hodnoty"] if r and r[0] == "Testbyt")
    assert radek[1] == pytest.approx(0.2) and radek[4] == pytest.approx(2500) and radek[5] == pytest.approx(15000)
    assert any(r and r[0] == "Celkem" for r in souhrn["hodnoty"])
    assert any("0.0%" in f["format"] for f in souhrn["formaty"]) and souhrn["zmrazit_radky"] >= 1
    plocha = " ".join(str(x) for r in byt["hodnoty"] for x in r)
    assert "Blokované noci: 2" in plocha and "provizi" in plocha and "kurzem ČNB" in plocha
    zahlavi = next(r for r in byt["hodnoty"] if r and r[0] == "Příjezd")
    assert "Kanál" in zahlavi and "Tržba v měsíci (Kč)" in zahlavi
    obsazenost = next(r for r in byt["hodnoty"] if r and r[0] == "Obsazenost")
    assert obsazenost[1] == pytest.approx(0.2) and obsazenost[2] == pytest.approx(6 / 31)   # srovnání s říjnem


def test_google_chyba(mesic):
    mesic.google.odpovedi.append({"ok": False, "chyba": "neplatný klíč"})
    with pytest.raises(google_tabulky.GoogleChyba, match="neplatný klíč"):
        vykon.vytvor(mesic.smoobu, mesic.db, 2026, 11)


@pytest.mark.parametrize("zadano", [
    "https://drive.google.com/drive/folders/1AbC-d_E2?usp=sharing", "https://drive.google.com/drive/u/0/folders/1AbC-d_E2",
    "1AbC-d_E2"])
def test_vlastni_slozka(mesic, monkeypatch, zadano):
    monkeypatch.setattr(config, "GOOGLE_SLOZKA", zadano)
    vykon.vytvor(mesic.smoobu, mesic.db, 2026, 11)
    assert mesic.google.poslane[-1]["json"]["slozka_id"] == "1AbC-d_E2"
    mesic.google.odpovedi.append({"ok": True, "slozka": "Výkonnost bytů"})
    ok, text = google_tabulky.over()
    assert ok and "Výkonnost bytů" in text and mesic.google.poslane[-1]["json"]["slozka_id"] == "1AbC-d_E2"


def test_bez_vlastni_slozky_se_id_neposila(mesic):
    vykon.vytvor(mesic.smoobu, mesic.db, 2026, 11)
    assert "slozka_id" not in mesic.google.poslane[-1]["json"]


def test_google_over(mesic):
    assert google_tabulky.over()[0] is True
    assert mesic.google.poslane[-1]["json"] == {"klic": "test-klic", "akce": "test"}
    mesic.google.odpovedi.append(requests.ConnectionError("nejde"))
    assert google_tabulky.over()[0] is False


# ---------------------------------------------------------------- kdy se dělá

def _zkus(svet, *kdy):
    for k in kdy:
        hodiny.zmraz(k)
        vykon.zkontroluj(svet.smoobu, svet.db)


def _tabulky(svet):
    return [p["json"]["tabulka"] for p in svet.google.poslane]


def _odkazy(svet):
    return [z["text"] for z in svet.telegram.zpravy if "📊" in z["text"]]


def _varovani(svet):
    return [z["text"] for z in svet.telegram.zpravy if "⚠️" in z["text"] and "Výkon bytů" in z["text"]]


def test_kazdy_den_ve_23_bez_zpravy(mesic):
    _zkus(mesic, datetime(2026, 11, 20, 22, 50))
    assert mesic.google.poslane == []
    _zkus(mesic, datetime(2026, 11, 20, 23, 5), datetime(2026, 11, 20, 23, 40), datetime(2026, 11, 21, 9, 0))
    assert _tabulky(mesic) == ["Výkon bytů 2026-11 (listopad)"]          # jednou za den
    _zkus(mesic, datetime(2026, 11, 21, 23, 0))
    assert _tabulky(mesic) == ["Výkon bytů 2026-11 (listopad)"] * 2
    assert _odkazy(mesic) == [] and _varovani(mesic) == []                 # průběžně do skupiny nic
    souhrn = mesic.google.poslane[-1]["json"]["listy"][0]["hodnoty"][1][0]
    assert souhrn.startswith("Aktualizováno 21. 11. 2026 23:00") and "průběžný stav" in souhrn


def test_posledni_den_jen_odkaz(mesic):
    _zkus(mesic, datetime(2026, 11, 30, 23, 0))
    assert _odkazy(mesic) == [f"📊 Výkon bytů – listopad 2026\n{TABULKA}"]   # jen tabulka, žádný komentář
    assert "průběžný" not in mesic.google.poslane[-1]["json"]["listy"][0]["hodnoty"][1][0]
    _zkus(mesic, datetime(2026, 12, 1, 0, 10), datetime(2026, 12, 1, 9, 5), datetime(2026, 12, 1, 23, 0))
    assert _tabulky(mesic) == ["Výkon bytů 2026-11 (listopad)", "Výkon bytů 2026-12 (prosinec)"]
    assert len(_odkazy(mesic)) == 1


def test_posledni_den_nevyjde_dokonci_po_pulnoci(mesic):
    _zkus(mesic, datetime(2026, 11, 29, 23, 0))
    mesic.google.odpovedi.extend([requests.ConnectionError("nejde")] * 3)
    _zkus(mesic, datetime(2026, 11, 30, 23, 0), datetime(2026, 11, 30, 23, 10), datetime(2026, 11, 30, 23, 20),
          datetime(2026, 11, 30, 23, 40))
    assert len(mesic.google.poslane) == 4 and _odkazy(mesic) == []         # 23:10 se nezkouší (po 20 min)
    assert len(_varovani(mesic)) == 1                                       # konec měsíce – hned, ale jednou
    _zkus(mesic, datetime(2026, 12, 1, 0, 0), datetime(2026, 12, 1, 0, 30))
    assert _tabulky(mesic)[-1] == "Výkon bytů 2026-11 (listopad)" and len(mesic.google.poslane) == 5
    assert _odkazy(mesic) == [f"📊 Výkon bytů – listopad 2026\n{TABULKA}"]


def test_dokonceni_tesne_pred_23_nezdrzi_denni_aktualizaci(mesic):
    _zkus(mesic, datetime(2026, 11, 29, 23, 0))
    mesic.google.odpovedi.extend([requests.ConnectionError("nejde")] * 4)
    _zkus(mesic, datetime(2026, 11, 30, 23, 0), datetime(2026, 11, 30, 23, 20), datetime(2026, 11, 30, 23, 40),
          datetime(2026, 12, 1, 0, 0))                                      # Google nejde ani po půlnoci
    _zkus(mesic, datetime(2026, 12, 1, 22, 50), datetime(2026, 12, 1, 23, 0))
    assert _tabulky(mesic)[-2:] == ["Výkon bytů 2026-11 (listopad)", "Výkon bytů 2026-12 (prosinec)"]
    assert len(_odkazy(mesic)) == 1


def test_denni_chyba_hlasi_az_druhy_den(mesic):
    _zkus(mesic, datetime(2026, 11, 20, 23, 0))
    mesic.google.odpovedi.extend([requests.ConnectionError("nejde")] * 4)
    _zkus(mesic, datetime(2026, 11, 21, 23, 0), datetime(2026, 11, 21, 23, 20), datetime(2026, 11, 21, 23, 40))
    assert _varovani(mesic) == []                                           # jeden den výpadku nevadí
    _zkus(mesic, datetime(2026, 11, 22, 23, 0))                              # druhý den chyby → upozornění
    assert len(_varovani(mesic)) == 1
    _zkus(mesic, datetime(2026, 11, 22, 23, 20), datetime(2026, 11, 22, 23, 40))   # 23:20 už projde
    assert len(_varovani(mesic)) == 1 and len(mesic.google.poslane) == 6


def test_zapnuti_uprostred_mesice_neposila_minuly(mesic):
    _zkus(mesic, datetime(2026, 12, 4, 16, 0))
    assert mesic.google.poslane == []
    _zkus(mesic, datetime(2026, 12, 4, 23, 5))
    assert _tabulky(mesic) == ["Výkon bytů 2026-12 (prosinec)"] and _odkazy(mesic) == []


def test_vypnuto(mesic, monkeypatch):
    monkeypatch.setattr(config, "MESICNI_VYKON", False)
    hodiny.zmraz(datetime(2026, 11, 30, 23, 5))
    mesic.cyklus()
    assert mesic.google.poslane == []


def test_hlavni_smycka(mesic):
    hodiny.zmraz(datetime(2026, 11, 30, 23, 5))
    mesic.cyklus()
    assert _tabulky(mesic) == ["Výkon bytů 2026-11 (listopad)"] and len(_odkazy(mesic)) == 1


# ---------------------------------------------------------------- /tabulka v Telegramu

@pytest.mark.parametrize("text, cekany", [
    ("", (2026, 12)), ("listopad", (2026, 11)), ("Listopadu 2026", (2026, 11)), ("2026-10", (2026, 10)),
    ("10/2026", (2026, 10)), ("10.2026", (2026, 10)), ("září", (2026, 9)), ("prosinec", (2026, 12)),
    ("leden", (2026, 1)), ("červenec", (2026, 7)), ("června", (2026, 6)), ("cokoli", None), ("2026-13", None),
])
def test_mesic_z_textu(text, cekany):
    assert vykon.mesic_z_textu(text, date(2026, 12, 4)) == cekany


def test_prikaz_tabulka_bez_mesice_je_aktualni(mesic):
    hodiny.zmraz(datetime(2026, 12, 4, 16, 0))
    mesic.telegram.napis(mesic.smoobu, mesic.db, "/tabulka")
    assert _tabulky(mesic) == ["Výkon bytů 2026-12 (prosinec)"]
    assert f"📊 Výkon bytů – prosinec 2026 (průběžně)\n{TABULKA}" in [z["text"] for z in mesic.telegram.zpravy]


def test_prikaz_vykon_zustava_jako_alias(mesic):
    hodiny.zmraz(datetime(2026, 12, 4, 16, 0))
    mesic.telegram.napis(mesic.smoobu, mesic.db, "/vykon listopad")
    assert _tabulky(mesic) == ["Výkon bytů 2026-11 (listopad)"]


def test_prikaz_tabulka(mesic):
    hodiny.zmraz(datetime(2026, 12, 4, 16, 0))
    mesic.telegram.napis(mesic.smoobu, mesic.db, "/tabulka@Conrad_bot říjen")
    assert mesic.google.poslane[-1]["json"]["tabulka"] == "Výkon bytů 2026-10 (říjen)"
    assert f"📊 Výkon bytů – říjen 2026\n{TABULKA}" in [z["text"] for z in mesic.telegram.zpravy]   # jen odkaz


@pytest.mark.parametrize("text, cast", [("/tabulka 2027-03", "budoucí"), ("/tabulka blabla", "Napiš měsíc")])
def test_prikaz_vykon_spatny_mesic(mesic, text, cast):
    hodiny.zmraz(datetime(2026, 12, 4, 16, 0))
    mesic.telegram.napis(mesic.smoobu, mesic.db, text)
    assert mesic.google.poslane == [] and any(cast in z["text"] for z in mesic.telegram.zpravy)


def test_prikaz_vykon_vypnuty(svet):
    svet.telegram.napis(svet.smoobu, svet.db, "/tabulka")
    assert any("vypnut" in z["text"] for z in svet.telegram.zpravy)


def test_prubezny_mesic_na_vyzadani_neblokuje_automatiku(mesic):
    hodiny.zmraz(datetime(2026, 11, 20, 12, 0))
    mesic.telegram.napis(mesic.smoobu, mesic.db, "/tabulka")
    assert f"📊 Výkon bytů – listopad 2026 (průběžně)\n{TABULKA}" in [z["text"] for z in mesic.telegram.zpravy]
    _zkus(mesic, datetime(2026, 11, 20, 23, 5), datetime(2026, 11, 30, 23, 5))
    assert _tabulky(mesic) == ["Výkon bytů 2026-11 (listopad)"] * 3
    assert _odkazy(mesic)[-1] == f"📊 Výkon bytů – listopad 2026\n{TABULKA}"


def test_prikaz_v_nabidce():
    prikazy = [p for p, _ in telegram_ovladani.PRIKAZY]
    assert "tabulka" in prikazy and "vykon" not in prikazy


def test_odkazy_do_skupiny_jednou_zpravou(mesic):
    """Jednorázově (python -m agent vykon 2026-11 2026-12 --do-skupiny): obě tabulky přepočítá, jedna zpráva."""
    hodiny.zmraz(datetime(2026, 12, 5, 9, 0))
    vykon.posli_odkazy(mesic.smoobu, mesic.db, [(2026, 11), (2026, 12)])
    assert _tabulky(mesic) == ["Výkon bytů 2026-11 (listopad)", "Výkon bytů 2026-12 (prosinec)"]
    assert _odkazy(mesic) == [f"📊 Výkon bytů – listopad 2026\n{TABULKA}\n\n"
                              f"📊 Výkon bytů – prosinec 2026 (průběžně)\n{TABULKA}"]


def test_odkazy_do_skupiny_chyba_jedne_tabulky(mesic):
    hodiny.zmraz(datetime(2026, 12, 5, 9, 0))
    mesic.google.odpovedi.append(requests.ConnectionError("nejde"))
    vykon.posli_odkazy(mesic.smoobu, mesic.db, [(2026, 11), (2026, 12)])
    [text] = _odkazy(mesic)
    assert text.startswith("⚠️ Výkon bytů za listopad 2026 se nepodařilo") and text.endswith(TABULKA)


# ---------------------------------------------------------------- kurzy ČNB

CNB = """03.11.2026 #213
země|měna|množství|kód|kurz
EMU|euro|1|EUR|24,350
Japonsko|jen|100|JPY|15,800
"""


def test_kurz_cnb_a_pamet(svet, monkeypatch):
    stazeno = []

    def get(url, params=None, timeout=None, headers=None):
        stazeno.append(params)
        return NS(status_code=200, text=CNB, raise_for_status=lambda: None)
    monkeypatch.setattr(requests, "get", get)
    assert kurzy.kurz("EUR", date(2026, 11, 3), svet.db) == pytest.approx(24.35)
    assert kurzy.kurz("JPY", date(2026, 11, 3), svet.db) == pytest.approx(0.158)
    assert kurzy.kurz("CZK", date(2026, 11, 3), svet.db) == 1.0
    assert stazeno == [{"date": "03.11.2026"}]                        # podruhé z paměti
    with pytest.raises(kurzy.KurzChyba):
        kurzy.kurz("XYZ", date(2026, 11, 3), svet.db)
