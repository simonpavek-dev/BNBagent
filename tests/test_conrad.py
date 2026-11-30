"""Agent se od 30. 11. 2026 jmenuje Conrad (dřív Vasil): ve skupině ho oslovují „Conrade, …“ (i „Conrad“, „Konrade“),
staré oslovení „Vasile“ už neplatí. Hostům se nic nemění – jméno agenta v jejich zprávách není."""
import pytest

from agent import config, mozek, spravce, telegram_ovladani

SKUPINA = {"chat": {"id": -1, "type": "group"}, "from": {"id": 1, "first_name": "Tester"}, "message_id": 5}


@pytest.mark.parametrize("text, pokyn", [("Conrade, jaké máš kódy?", "jaké máš kódy?"),
                                         ("conrade jaké máš kódy?", "jaké máš kódy?"),
                                         ("Conrad: kdo přijíždí?", "kdo přijíždí?"),
                                         ("Konrade, kdo přijíždí?", "kdo přijíždí?"),
                                         ("CONRADE!", "Ahoj"),
                                         ("@Vasilbnb_bot kdo přijíždí?", "kdo přijíždí?")])
def test_osloveni_conrada(text, pokyn):
    assert telegram_ovladani._pokyn_pro_agenta(dict(SKUPINA, text=text), text) == pokyn


@pytest.mark.parametrize("text", ["Vasile, jaké máš kódy?", "Conradova zpráva je fajn", "Michale, napiš mu", "Ahoj"])
def test_jine_zpravy_ve_skupine_ignoruje(text):
    assert telegram_ovladani._pokyn_pro_agenta(dict(SKUPINA, text=text), text) is None


def test_chat_vi_jak_se_jmenuje():
    assert "Conrad" in spravce.INSTRUKCE and "Conrade" in spravce.INSTRUKCE


def test_v_kodu_uz_neni_vasil():
    import pathlib
    for soubor in sorted(pathlib.Path("agent").glob("*.py")):
        assert "vasil" not in soubor.read_text().lower(), soubor


def test_prehled_radi_vetu_pro_conrada():
    assert "Conrade, do <byt> doplň" in mozek.INSTRUKCE_PREHLED


def test_hlaseni_odpovedi_jmenem_conrad(svet, monkeypatch):
    from datetime import timedelta

    from agent import hodiny
    monkeypatch.setattr(config, "HLASIT_AUTOMATICKE_ODPOVEDI", True)
    monkeypatch.setattr(config, "REZIM", "ostre")
    dnes = hodiny.dnes()
    svet.smoobu.pridej_rezervaci("R1", dnes + timedelta(days=2), dnes + timedelta(days=4))
    svet.smoobu.napis_host("R1", "Where can we park?")
    svet.model.odpovez(text="Parking is on the street.")
    svet.cyklus()
    assert any(z["text"].startswith("✅ Conrad odpověděl hostovi sám") for z in svet.telegram.zpravy)
