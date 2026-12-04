"""Čas odjezdu do aplikace úklidů (přepínač CAS_ODJEZDU, D12): den před odjezdem v 15:00 se zpráva před odjezdem
zeptá, v kolik host odjede; čas, který host napíše, agent zapíše přes API aplikace úklidů (PATCH /api/agent/stays).
Síť se nevolá – API aplikace je náhražka. Data jsou smyšlená."""
from datetime import date, datetime
from types import SimpleNamespace as NS

import pytest
import requests

from agent import cas_odjezdu, config, hodiny, mozek

URL = "https://uklidy.test"
PRIJEZD, ODJEZD = date(2026, 11, 2), date(2026, 11, 5)   # Po–Čt, 3 noci; Testbyt má check-out do 10:00
OTAZKA = "what time are you planning to leave the apartment"


class FakeApi:
    """API aplikace úklidů: zaznamená zápisy, odpovídá připravenými odpověďmi (výchozí {"updated": 1})."""

    def __init__(self, monkeypatch):
        self.zapisy, self.odpovedi = [], []
        monkeypatch.setattr(requests, "patch", self.patch)
        monkeypatch.setattr(requests, "get", self.get)

    def _odpoved(self):
        o = self.odpovedi.pop(0) if self.odpovedi else (200, {"updated": 1})
        if isinstance(o, Exception):
            raise o
        return NS(status_code=o[0], json=lambda: o[1])

    def patch(self, url, json=None, headers=None, timeout=None):
        self.zapisy.append({"url": url, "json": json, "auth": (headers or {}).get("Authorization")})
        return self._odpoved()

    def get(self, url, params=None, headers=None, timeout=None):
        return self._odpoved()


@pytest.fixture
def odjezd(svet, monkeypatch):
    monkeypatch.setattr(config, "CAS_ODJEZDU", True)
    monkeypatch.setattr(config, "ZPRAVA_PRED_ODJEZDEM", True)
    monkeypatch.setattr(config, "UKLIDY_URL", URL)
    monkeypatch.setattr(config, "UKLIDY_API_KLIC", "test-klic")
    svet.api = FakeApi(monkeypatch)
    svet.smoobu.pridej_rezervaci("R1", PRIJEZD, ODJEZD)
    return svet


def _v(svet, den, hodina, minuta=0):
    hodiny.zmraz(datetime(2026, 11, den, hodina, minuta))
    svet.cyklus()


def _zpravy_pred_odjezdem(svet):
    return [t for rid, t in svet.smoobu.odeslane if "tomorrow is your departure day" in t]


def _host_napise(svet, text, cas_odjezdu, den=4, hodina=16):
    svet.smoobu.napis_host("R1", text)
    svet.model.odpovez(text="Thank you, noted!", cas_odjezdu=cas_odjezdu)
    _v(svet, den, hodina)


# ---------------------------------------------------------------- zpráva den před odjezdem v 15:00

@pytest.mark.parametrize("zapnuto", [True, False])
def test_den_pred_odjezdem_v_15_zprava_s_otazkou_na_cas(odjezd, monkeypatch, zapnuto):
    monkeypatch.setattr(config, "CAS_ODJEZDU", zapnuto)
    _v(odjezd, 4, 13)
    _v(odjezd, 4, 14, 50)
    assert _zpravy_pred_odjezdem(odjezd) == []
    _v(odjezd, 4, 15, 5)
    [zprava] = _zpravy_pred_odjezdem(odjezd)
    assert "check-out is by 10:00" in zprava and (OTAZKA in zprava) is zapnuto
    assert zprava.index("check-out is by 10:00") < zprava.index("Thank you so much") if zapnuto else True


def test_otazka_i_ve_vlastni_sablone_bez_znacky(odjezd):
    obecne = odjezd.byt_soubor.parent.parent / "obecne.yaml"
    obecne.write_text(obecne.read_text() + "sablona_zpravy_pred_odjezdem: |\n  Hi {jmeno}, tomorrow is your departure day, check-out is by {check_out}.\n\n  {podpis}\n")
    _v(odjezd, 4, 13)
    _v(odjezd, 4, 15, 5)
    [zprava] = _zpravy_pred_odjezdem(odjezd)
    assert OTAZKA in zprava and zprava.index(OTAZKA) < zprava.index("Test team")


@pytest.mark.parametrize("host, posle", [("Test Host", False), ("TEST  host", False), ("Jiný Host", True)])
def test_stejny_host_pokracuje_dalsi_rezervaci(odjezd, host, posle):
    odjezd.smoobu.pridej_rezervaci("R2", ODJEZD, date(2026, 11, 8), host=host)
    _v(odjezd, 4, 13)
    _v(odjezd, 4, 15, 5)
    assert bool(_zpravy_pred_odjezdem(odjezd)) is posle


# ---------------------------------------------------------------- host napíše čas → aplikace úklidů

def test_cas_od_hosta_se_zapise_do_aplikace(odjezd):
    _host_napise(odjezd, "We will leave around half past eight.", "8:30")
    assert odjezd.api.zapisy == [{"url": URL + "/api/agent/stays", "auth": "Bearer test-klic", "json": {
        "departures": [{"apartment": "Testbyt 1", "checkIn": "2026-11-02", "checkOut": "2026-11-05", "time": "08:30"}]}}]
    [z] = [z for z in odjezd.telegram.zpravy if "🧹" in z["text"]]
    assert "08:30" in z["text"] and "5. 11." in z["text"] and "Testbyt 1" in z["text"]


def test_stejny_cas_podruhe_nezapisuje_novy_ano(odjezd):
    _host_napise(odjezd, "We leave at 8:30.", "08:30")
    _host_napise(odjezd, "Yes, 8:30 as I said.", "08:30", hodina=17)
    assert len(odjezd.api.zapisy) == 1
    _host_napise(odjezd, "Sorry, change of plans – 7:00.", "07:00", hodina=18)
    assert [z["json"]["departures"][0]["time"] for z in odjezd.api.zapisy] == ["08:30", "07:00"]


def test_pobyt_v_aplikaci_neni(odjezd):
    odjezd.api.odpovedi.append((200, {"updated": 0}))
    _host_napise(odjezd, "We leave at 8:30.", "08:30")
    assert any("⚠️" in z["text"] and "08:30" in z["text"] and "ručně" in z["text"] for z in odjezd.telegram.zpravy)


def test_spatny_klic(odjezd):
    odjezd.api.odpovedi.append((401, {"error": "unauthorized"}))
    _host_napise(odjezd, "We leave at 8:30.", "08:30")
    assert any("⚠️" in z["text"] and "401" in z["text"] for z in odjezd.telegram.zpravy)


def test_aplikace_nejde_zkusi_znovu(odjezd):
    odjezd.api.odpovedi.extend([requests.ConnectionError("nejde")] * 2)  # po zprávě hosta i v kroku fronty
    _host_napise(odjezd, "We leave at 8:30.", "08:30")
    assert not any("Čas odjezdu" in z["text"] for z in odjezd.telegram.zpravy)
    _v(odjezd, 4, 16, 10)
    assert len(odjezd.api.zapisy) == 3 and any("🧹" in z["text"] for z in odjezd.telegram.zpravy)


def test_aplikace_nejde_dlouho_nahlasi(odjezd):
    odjezd.api.odpovedi.extend([requests.ConnectionError("nejde")] * 10)
    _host_napise(odjezd, "We leave at 8:30.", "08:30", hodina=8)
    _v(odjezd, 4, 21)
    assert any("⚠️" in z["text"] and "ručně" in z["text"] for z in odjezd.telegram.zpravy)
    pocet = len(odjezd.api.zapisy)
    _v(odjezd, 4, 22)
    assert len(odjezd.api.zapisy) == pocet  # vzdal to, už nezkouší


@pytest.mark.parametrize("text, cas", [("Can we leave at 12?", "12:00"), ("Our flight is at 8 pm.", "20:00")])
def test_cas_po_check_outu_nezapise(odjezd, text, cas):
    """Čas po check-outu (pozdní let, žádost o pozdní check-out) se nezapíše – platí standardní check-out."""
    _host_napise(odjezd, text, cas)
    assert odjezd.api.zapisy == []
    assert not any("Čas odjezdu" in z["text"] for z in odjezd.telegram.zpravy)


@pytest.mark.parametrize("cas", ["", "brzy ráno", "25:00", "07:00"])  # 07:00 = model si čas domyslel
def test_bez_casu_ve_zprave_nic(odjezd, cas):
    _host_napise(odjezd, "We leave early in the morning.", cas)
    assert odjezd.api.zapisy == []
    assert not any("Čas odjezdu" in z["text"] for z in odjezd.telegram.zpravy)


def test_dopocitany_cas_se_nezapise(odjezd):
    """Host napsal, kdy letí; model by odečetl cestu na letiště → nezapíše se nic (uklízečka by mohla přijít dřív)."""
    _host_napise(odjezd, "Our flight is at 8, we need to leave 2 hours before.", "06:00")
    assert odjezd.api.zapisy == []
    _host_napise(odjezd, "Our flight is at 8, we need to leave 2 hours before.", "08:00", hodina=17)
    assert [z["json"]["departures"][0]["time"] for z in odjezd.api.zapisy] == ["08:00"]


@pytest.mark.parametrize("text, cas, zapise", [
    ("letíme v 8", "08:00", True),
    ("letíme v 8", "06:00", False),
    ("letíme v 8", "07:30", False),
    ("We fly at 8 am", "08:00", True),
    ("We will leave at 7.45", "07:45", True),
    ("We will leave at 7.45", "07:00", False),
    ("leaving 8h30", "08:30", True),
    ("odjedeme kolem půl deváté", "08:30", True),
    ("odjedeme kolem osmé", "08:00", True),
    ("Wir fahren um halb 9", "08:30", True),
    ("um acht Uhr", "08:00", True),
    ("tři čtvrtě na 9", "08:45", True),
    ("quarter to nine", "08:45", True),
    ("half past eight", "08:30", True),
    ("odjedeme mezi 8 a 9", "09:00", True),
    ("flight at 8 pm", "20:00", True),
    ("brzy ráno", "07:00", False),
    ("we are leaving in an hour", "15:00", False),
    ("Our flight is at 8, the taxi takes half an hour", "07:30", False),
])
def test_cas_musi_byt_ve_zprave_hosta(text, cas, zapise):
    assert cas_odjezdu.je_ve_zprave(cas, text) is zapise


def test_vypnuto_nezapisuje(odjezd, monkeypatch):
    monkeypatch.setattr(config, "CAS_ODJEZDU", False)
    _host_napise(odjezd, "We leave at 8:30.", "08:30")
    assert odjezd.api.zapisy == []
    assert "cas_odjezdu" not in mozek.schema_zpravy()["properties"]
    assert "cas_odjezdu" not in mozek.instrukce_zpravy()


def test_chybi_klic_upozorni(odjezd, monkeypatch):
    monkeypatch.setattr(config, "UKLIDY_API_KLIC", "")
    _host_napise(odjezd, "We leave at 8:30.", "08:30")
    assert odjezd.api.zapisy == []
    assert any("⚠️" in z["text"] and "08:30" in z["text"] and "ručně" in z["text"] for z in odjezd.telegram.zpravy)


def test_model_dostane_pole_a_pokyn(monkeypatch):
    monkeypatch.setattr(config, "CAS_ODJEZDU", True)
    schema = mozek.schema_zpravy()
    assert schema["properties"]["cas_odjezdu"] == {"type": "string"} and "cas_odjezdu" in schema["required"]
    assert "cas_odjezdu" not in mozek.SCHEMA_ZPRAVY["properties"]  # výchozí schéma zůstalo
    pokyn = mozek.instrukce_zpravy()
    assert '"cas_odjezdu"' in pokyn and "HH:MM" in pokyn and "poděkuj" in pokyn and "pozdní check-out" in pokyn
    assert "PŘESNĚ" in pokyn and "nic neodečítej" in pokyn and "„letíme v 8“ → 08:00" in pokyn
    assert "„brzy ráno“" in pokyn and "pozdější čas" in pokyn and "přepočítej" not in pokyn


@pytest.mark.parametrize("odpoved, ok", [((200, {"stays": []}), True), ((401, {}), False)])
def test_kontrola_api(odjezd, odpoved, ok):
    odjezd.api.odpovedi.append(odpoved)
    assert cas_odjezdu.over()[0] is ok
