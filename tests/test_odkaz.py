"""Příkaz /odkaz <byt> (PRIKAZ_ODKAZ): odkaz na inzerát bytu na Airbnb a Bookingu, zpráva se po 10 minutách smaže.
Odkazy jsou ve znalostní bázi (odkazy.airbnb / odkazy.booking) a model je nevidí. Data jsou smyšlená."""
import pytest

from agent import config, hodiny, znalosti

AIRBNB = "https://www.airbnb.com/rooms/111"
BOOKING = "https://www.booking.com/hotel/cz/testbyt.html"


@pytest.fixture
def odkaz(svet, monkeypatch):
    monkeypatch.setattr(config, "PRIKAZ_ODKAZ", True)
    svet.byt_soubor.write_text(svet.byt_soubor.read_text() + f'odkazy:\n  airbnb: "{AIRBNB}"\n  booking: "{BOOKING}"\n')
    (svet.byt_soubor.parent / "testbyt-dva.yaml").write_text(
        'smoobu_id: "200"\nnazev: "Testbyt Dvě 2+1"\nodkazy:\n  airbnb: "https://www.airbnb.com/rooms/222"\n  booking: ""\n')
    return svet


def _odkaz(svet, text):
    pred = len(svet.telegram.zpravy)
    prikaz = svet.telegram.napis(svet.smoobu, svet.db, text)
    [z] = svet.telegram.zpravy[pred:]
    return prikaz, z


def test_odkaz_na_oba_inzeraty_a_smazani_po_10_minutach(odkaz):
    svet = odkaz
    prikaz, z = _odkaz(svet, "/odkaz testbyt")
    assert "Testbyt" in z["text"] and AIRBNB in z["text"] and BOOKING in z["text"] and "222" not in z["text"]
    hodiny.posun(minutes=9)
    svet.cyklus()
    assert svet.telegram.smazane == []
    hodiny.posun(minutes=1)
    svet.cyklus()
    assert sorted(svet.telegram.smazane) == sorted([prikaz, z["id"]])


@pytest.mark.parametrize("text, cekane", [("/odkaz@Vasilbnb_bot TESTBYT", AIRBNB), ("/odkaz testbyt dve", "/rooms/222"),
                                          ("/odkaz 2+1", "/rooms/222"), ("/odkaz Dvě", "/rooms/222")])
def test_nazev_bez_diakritiky_a_casti(odkaz, text, cekane):
    _, z = _odkaz(odkaz, text)
    assert cekane in z["text"]


def test_nejednoznacny_nazev_nabidne_vyber(odkaz):
    _, z = _odkaz(odkaz, "/odkaz test")
    assert "Testbyt" in z["text"] and "Testbyt Dvě 2+1" in z["text"] and "airbnb.com" not in z["text"]


@pytest.mark.parametrize("text", ["/odkaz", "/odkaz neexistuje"])
def test_bez_nazvu_nebo_neznamy_byt_ukaze_seznam(odkaz, text):
    _, z = _odkaz(odkaz, text)
    assert "Testbyt" in z["text"] and "Testbyt Dvě 2+1" in z["text"] and "/odkaz" in z["text"]


def test_chybejici_odkaz(odkaz):
    _, z = _odkaz(odkaz, "/odkaz dve")
    assert "Booking: není uložený" in z["text"]


def test_vypnuto(svet):
    _, z = _odkaz(svet, "/odkaz testbyt")
    assert "vypnut" in z["text"]


def test_model_odkazy_nevidi(odkaz):
    _, text = znalosti.apartman_podle_smoobu_id("100")
    assert "airbnb.com" not in text and "booking.com" not in text and "odkazy" not in text
    assert "wifi" in text  # zbytek znalostní báze zůstal


def test_platforma_kde_byt_neni_se_nezobrazi(odkaz):
    svet = odkaz
    dva = svet.byt_soubor.parent / "testbyt-dva.yaml"
    dva.write_text(dva.read_text().replace('airbnb: "https://www.airbnb.com/rooms/222"', 'airbnb: "není"')
                   .replace('booking: ""', f'booking: "{BOOKING}"'))
    _, z = _odkaz(svet, "/odkaz dve")
    assert "Airbnb" not in z["text"] and f"Booking: {BOOKING}" in z["text"]
