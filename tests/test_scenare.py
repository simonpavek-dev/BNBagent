"""A2 Simulátor scénářů: celé dny hosta přes jeden_cyklus nad náhražkami (Smoobu, Telegram, model, aplikace úklidů).

Každý scénář běží dvakrát: v režimu návrhů (hostitelé každý návrh hned schválí ✅) a v ostrém režimu, s přepínači
jako na serveru. Agent běží každých 10 minut simulovaného času. Po každém scénáři se kontrolují společné zásady:
žádná zpráva hostovi neodešla dvakrát, žádná neobsahuje značku ([KÓD BYTU]…) ani „<“, podpis je ve zprávě nejvýš
jednou, každá zpráva hosta skončila v jednom stavu a (pokud scénář nesimuluje výpadek) žádný krok cyklu neskončil chybou.
Všechna data jsou smyšlená."""
from datetime import datetime, timedelta

import pytest

from nahrazky import FakePsp

from agent import config, hodiny, legislativa, uklidy, znacky

PONDELI = datetime(2026, 11, 2, 9, 0)  # = začátek simulace (conftest.ZACATEK)
NA_SERVERU = ("PRIJEZDY_AUTOMATICKY", "ZDVORILOSTI_BEZ_MODELU", "OPRAVA_KODU_PO_UKLIDU", "HLASIT_AUTOMATICKE_ODPOVEDI",
              "KONTROLA_KALENDARE", "POCKAT_NA_DALSI_ZPRAVY", "PODPIS_JEN_ZACATEK_A_KONEC", "ZPRAVA_PRED_ODJEZDEM",
              "PROSBA_O_HODNOCENI", "DOPORUCENI_PODNIKU", "PRIKAZ_STATUS", "TYDENNI_PREHLED",
              "HLIDANI_LEGISLATIVY", "PRIKAZ_ODKAZ")
PODPIS = "Test team\nWhatsApp: +000 000 000 000"  # = hostitel.podpis v conftest.OBECNE


@pytest.fixture(params=["navrh", "ostre"])
def scenar(svet, monkeypatch, request):
    for prepinac in NA_SERVERU:
        monkeypatch.setattr(config, prepinac, True)
    monkeypatch.setattr(config, "REZIM", request.param)
    monkeypatch.setattr(config, "SLEVA_NA_DALSI_POBYT_PROCENT", 5)
    monkeypatch.setattr(config, "GOOGLE_MAPS_API_KEY", "test")   # Google se nevolá – model je náhražka
    monkeypatch.setattr(config, "UKLIDY_URL", "https://uklidy.test")
    monkeypatch.setattr(config, "UKLIDY_LOGIN", "test")
    monkeypatch.setattr(config, "UKLIDY_HESLO", "test")
    svet.uklidy_data = []
    monkeypatch.setattr(uklidy, "_stahni", lambda: list(svet.uklidy_data))
    svet.psp = FakePsp()  # Sněmovna: jeden návrh zákona o krátkodobém ubytování
    svet.psp.tisk("5001", "106", "Novela z. o cestovním ruchu", "Obce budou moci omezit krátkodobé ubytování.")
    monkeypatch.setattr(legislativa, "_stahni", svet.psp.stahni)
    monkeypatch.setattr(legislativa, "_text_pdf", lambda obsah: svet.psp.texty[obsah.decode()])
    svet.model.odpovedi["legislativa – tisk"] = {"relevantni": True, "temata": ["omezení počtu nocí a regulace obcemi"],
                                                "shrnuti": "Obce by mohly omezit krátkodobé ubytování.", "dopad": "Limit nocí."}
    svet.rezim = request.param
    return svet


# ---------------------------------------------------------------- pomocníci

def uklid(svet, den, kod):
    """Uklízečky zapíšou do aplikace úklid bytu a kód keyboxu, který po úklidu nastavily."""
    svet.uklidy_data.append({"stay": {"id": f"u{den}", "checkOut": str(den), "cleaningDate": str(den), "codes": kod,
                                      "uklidStatus": "uklizeno"}, "apartment": {"name": "Testbyt 1"}})
    uklidy._cache.update(cas=0.0, pobyty=None)


def schval_navrhy(svet):
    """Režim návrhů: hostitelé hned schválí každý čekající návrh (✅)."""
    for z in svet.telegram.s_tlacitky():
        for _, data in z["tlacitka"]:
            if data.startswith("odeslat:") and svet.db.navrh(int(data.split(":")[1]))["stav"] == "ceka":
                svet.telegram.klikni(svet.smoobu, svet.db, "odeslat", int(data.split(":")[1]))


def do_casu(svet, kdy, krok=600):
    """Agent běží každých `krok` sekund (výchozí 10 min) až do času kdy (včetně); v režimu návrhů hostitelé návrhy
    hned schvalují.
    Chybu cyklu zachytí a zapíše jako hlavní smyčka (__main__.spustit) – další cyklus běží dál."""
    while True:
        try:
            svet.cyklus()
        except Exception as e:
            svet.db.zapis("", "chyba", f"Chyba při kontrole zpráv: {e}")
        if svet.rezim == "navrh":
            schval_navrhy(svet)
        if hodiny.ted() >= kdy:
            return
        hodiny.posun(seconds=min(krok, (kdy - hodiny.ted()).total_seconds()))


def odeslane(svet, obsahuje=""):
    return [text for _, text in svet.smoobu.odeslane if obsahuje in text]


def s_podpisem(text):
    """První naše zpráva v konverzaci – podpis doplní agent (PODPIS_JEN_ZACATEK_A_KONEC)."""
    return f"{text}\n\n{PODPIS}"


def zasady(svet, vypadek=False):
    assert len(set(svet.smoobu.odeslane)) == len(svet.smoobu.odeslane), "zpráva hostovi odešla dvakrát"
    for _, text in svet.smoobu.odeslane:
        assert not znacky.zbyle_znacky(text) and "<" not in text, text
        assert text.count("Test team") <= 1, f"podpis ve zprávě víckrát: {text}"
    for zpravy in svet.smoobu.konverzace.values():
        for m in zpravy:
            if m["type"] == 1:
                assert svet.db.zprava_vyrizena(m["id"]), f"zpráva hosta se ztratila: {m['message']}"
    if not vypadek:
        assert svet.db.conn.execute("SELECT detail FROM udalosti WHERE akce = 'chyba'").fetchall() == []


# ---------------------------------------------------------------- scénáře

def test_cesta_hosta_od_dotazu_po_odjezd(scenar):
    svet = scenar
    ut, st = PONDELI + timedelta(days=1), PONDELI + timedelta(days=2)
    uklid(svet, PONDELI.date(), "3333")  # po odjezdu předchozího hosta
    svet.smoobu.pridej_rezervaci("R1", ut.date(), (ut + timedelta(days=2)).date(), host="Anna Test")

    # Po 9:00 – dotaz před příjezdem
    svet.smoobu.napis_host("R1", "Hi, where can we park?")
    svet.model.odpovez(text="Hi Anna, you can park on the street right in front of the house.")
    do_casu(svet, PONDELI.replace(minute=30))
    assert odeslane(svet, "park on the street") == [s_podpisem("Hi Anna, you can park on the street right in front of "
                                                               "the house.")]  # první naše zpráva = s podpisem

    # Po 18:00 – instrukce na zítřek se připraví a naplánují na 10:00, zatím nic neodejde
    do_casu(svet, PONDELI.replace(hour=18, minute=30))
    assert any("odešlu je hostovi sám" in z["text"] for z in svet.telegram.zpravy)
    assert not odeslane(svet, "Keybox code")

    # Út 10:00 – instrukce odejdou se správným kódem a Wi-Fi
    do_casu(svet, ut.replace(hour=10, minute=30))
    [instrukce] = odeslane(svet, "Keybox code")
    assert "Keybox code: 3333" in instrukce and "network TestNet / password test-heslo" in instrukce
    assert instrukce.endswith(PODPIS)  # instrukce k příjezdu mají podpis vždy

    # Út 11:00 – uklízečky po úklidu nastaví nový kód → host dostane opravu
    uklid(svet, ut.date(), "4444")
    do_casu(svet, ut.replace(hour=11, minute=30))
    assert odeslane(svet, "new keybox code is 4444")

    # Út 12:00 – poděkování vyřídí pravidlo bez modelu; na další díky po našem rozloučení už se neodpovídá
    volani, pocet = len(svet.model.volani), len(svet.smoobu.odeslane)
    svet.smoobu.napis_host("R1", "Thank you!")
    do_casu(svet, ut.replace(hour=12, minute=20))
    assert len(svet.smoobu.odeslane) == pocet + 1
    svet.smoobu.napis_host("R1", "Thanks 👍")
    do_casu(svet, ut.replace(hour=12, minute=50))
    assert len(svet.smoobu.odeslane) == pocet + 1 and len(svet.model.volani) == volani

    # Út 16:00 – po příjezdu Wi-Fi: model napíše značku, host dostane skutečné heslo
    do_casu(svet, ut.replace(hour=16))
    svet.smoobu.napis_host("R1", "What is the wifi password please?")
    svet.model.odpovez(text="The Wi-Fi password is [WIFI HESLO]. Enjoy your stay!\n\nBest regards,\nRentys team")
    do_casu(svet, ut.replace(hour=16, minute=30))
    assert odeslane(svet, "The Wi-Fi password is test-heslo.") == ["The Wi-Fi password is test-heslo. Enjoy your stay!"]

    # St 10:00 – sleva: hostitelé dostanou eskalaci, host krátkou průběžnou odpověď
    do_casu(svet, st.replace(hour=10))
    svet.smoobu.napis_host("R1", "Could we get a discount if we come back next year?")
    svet.model.odpovez(rozhodnuti="eskalovat", text="Thank you for asking, we will check and get back to you soon.",
                       navrh="Sleva – rozhodni.")
    do_casu(svet, st.replace(hour=10, minute=30))
    assert any("POTŘEBUJU TĚ" in z["text"] for z in svet.telegram.zpravy)
    assert odeslane(svet, "we will check and get back to you")

    # St 18:00 – zpráva před odjezdem: check-out, poděkování a sleva pro vracející se (bez zmínky o hodnocení)
    do_casu(svet, st.replace(hour=18, minute=10))
    [rozlouceni] = odeslane(svet, "tomorrow is your departure day")
    assert "check-out is by 10:00" in rozlouceni and "5 % off" in rozlouceni and "review" not in rozlouceni
    assert rozlouceni.endswith(PODPIS)

    # Čt 12:00 – prosba o hodnocení: host během pobytu eskaloval (sleva) → sama neodejde, jen ke schválení
    do_casu(svet, (st + timedelta(days=1)).replace(hour=14))
    assert len(odeslane(svet, "grateful for a review")) == (1 if svet.rezim == "navrh" else 0)  # návrhy hned ✅
    assert len(svet.smoobu.odeslane) == (8 if svet.rezim == "navrh" else 7)
    hlaseni = [z for z in svet.telegram.zpravy if "odpověděl hostovi sám" in z["text"]]
    assert len(hlaseni) == (3 if svet.rezim == "ostre" else 0)  # parkování, díky, Wi-Fi
    zasady(svet)


def test_vic_zprav_za_sebou_jedna_odpoved(scenar):
    svet = scenar
    svet.smoobu.pridej_rezervaci("R1", (PONDELI + timedelta(days=2)).date(), (PONDELI + timedelta(days=4)).date())
    svet.model.odpovez(text="Hi! Late arrival is no problem and you can park on the street.")
    for minuta, text in ((0, "Hi!"), (2, "We will arrive late, around 23:00."), (4, "And where can we park?")):
        do_casu(svet, PONDELI + timedelta(minutes=minuta), krok=180)   # agent jako na serveru po 3 minutách
        svet.smoobu.napis_host("R1", text)
    do_casu(svet, PONDELI.replace(minute=30), krok=180)
    assert odeslane(svet) == [s_podpisem("Hi! Late arrival is no problem and you can park on the street.")]
    [volani] = [v for v in svet.model.volani if v["ucel"] == "zpráva hosta"]
    assert all(t in volani["kontext"] for t in ("Hi!", "around 23:00", "where can we park"))
    zasady(svet)


def test_vypadek_smoobu_a_telegramu(scenar):
    svet = scenar
    svet.smoobu.pridej_rezervaci("R1", (PONDELI + timedelta(days=5)).date(), (PONDELI + timedelta(days=7)).date())
    svet.smoobu.napis_host("R1", "Can we bring a small dog?")
    svet.model.odpovez(rozhodnuti="eskalovat", text="Thank you, we will check and get back to you.", navrh="Pes.")

    # Smoobu vrací 503 a Telegram nejde – cyklus nespadne, nic se neodešle ani neztratí
    svet.smoobu.porucha_cteni = "503"
    svet.telegram.vypadek = True
    do_casu(svet, PONDELI.replace(minute=30))
    assert svet.smoobu.odeslane == [] and svet.model.volani == []

    # Smoobu zase jde, Telegram pořád ne – eskalace čeká ve frontě upozornění
    svet.smoobu.porucha_cteni = None
    do_casu(svet, PONDELI.replace(hour=10))
    assert not any("POTŘEBUJU TĚ" in z["text"] for z in svet.telegram.zpravy)

    # Telegram jde – eskalace dorazí (zpožděně) a tlačítka fungují
    svet.telegram.vypadek = False
    do_casu(svet, PONDELI.replace(hour=10, minute=30))
    [eskalace] = [z for z in svet.telegram.zpravy if "POTŘEBUJU TĚ" in z["text"]]
    assert "Zpožděné upozornění" in eskalace["text"]
    assert [v["ucel"] for v in svet.model.volani if v["ucel"] == "zpráva hosta"] == ["zpráva hosta"]  # jednou
    assert odeslane(svet) == [s_podpisem("Thank you, we will check and get back to you.")]
    zasady(svet, vypadek=True)


def test_timeout_pri_odeslani_bez_dvoji_zpravy(scenar):
    svet = scenar
    svet.smoobu.pridej_rezervaci("R1", (PONDELI + timedelta(days=2)).date(), (PONDELI + timedelta(days=4)).date())
    svet.smoobu.napis_host("R1", "Is there a hairdryer?")
    svet.model.odpovez(text="Yes, there is a hairdryer in the bathroom.")
    svet.smoobu.porucha = "timeout_po_odeslani"  # zpráva odejde, ale Smoobu neodpoví
    do_casu(svet, PONDELI.replace(minute=10))
    svet.smoobu.porucha = None
    do_casu(svet, PONDELI.replace(hour=11))
    assert odeslane(svet) == [s_podpisem("Yes, there is a hairdryer in the bathroom.")]
    zasady(svet)


def test_smoobu_zkrati_zpravu_hostitele_hned_vi(scenar):
    svet = scenar
    svet.smoobu.pridej_rezervaci("R1", (PONDELI + timedelta(days=2)).date(), (PONDELI + timedelta(days=4)).date())
    svet.smoobu.napis_host("R1", "How do we get from the airport?")
    svet.model.odpovez(text="Take bus 119 <---- to the metro, then line A to the centre. See you soon!")
    svet.smoobu.orez_ulozenych = 25  # Smoobu uloží jen začátek zprávy
    do_casu(svet, PONDELI.replace(minute=30))
    [text] = odeslane(svet)
    assert "‹----" in text  # „<“ brána nahradila, jinak by Smoobu zbytek zahodilo
    [upozorneni] = [z for z in svet.telegram.zpravy if "ZKRÁTILO" in z["text"]]
    assert text in upozorneni["text"]  # celé znění k ručnímu odeslání
    zasady(svet)


def test_doporuceni_podniku_z_google_maps(scenar):
    """Host se ptá na restauraci: seznam z Google Maps vloží kód místo značky. Značka bez nástroje hostovi neodejde."""
    svet = scenar
    svet.smoobu.pridej_rezervaci("R1", (PONDELI - timedelta(days=1)).date(), (PONDELI + timedelta(days=2)).date())
    svet.smoobu.napis_my("R1", "Welcome to Prague!")
    seznam = ("📍 Google Maps\n1. Pizza Test – ⭐ 4.8 (2 000) · 🚶 4 min · 🕒 11:00–23:00\n"
              "https://maps.google.com/?cid=1")

    def odpoved(text, doplnky):
        svet.model.odpovedi["zpráva hosta"] = {"rozhodnuti": "odpovedet", "odpoved_hostovi": text,
                                               "navrh_pro_hostitele": "", "duvod": "tipy", "jazyk_hosta": "en",
                                               "_doplnky": doplnky}

    # Po 9:00 – doporučení na večer: host dostane úvod a seznam (hodnocení, čas pěšky, otevřeno, odkaz) od kódu
    svet.smoobu.napis_host("R1", "Could you recommend a restaurant for tonight?")
    odpoved("Sure! Our top picks open tonight:\n\n[TIPY Z MAP 1]", {"[TIPY Z MAP 1]": seznam})
    do_casu(svet, PONDELI.replace(minute=30))
    assert odeslane(svet) == [f"Sure! Our top picks open tonight:\n\n{seznam}"]

    # Po 10:00 – model napíše značku, aniž by zavolal nástroj: hostovi neodejde, hostitelé ji dostanou ke kontrole
    do_casu(svet, PONDELI.replace(hour=10))
    svet.smoobu.napis_host("R1", "And a good cafe for tomorrow morning?")
    odpoved("Here you go:\n\n[TIPY Z MAP 1]", {})
    do_casu(svet, PONDELI.replace(hour=10, minute=30))
    assert len(svet.smoobu.odeslane) == 1
    assert any("ZKONTROLUJ" in z["text"] and "[TIPY Z MAP 1]" in z["text"] for z in svet.telegram.zpravy)
    zasady(svet)


def test_tyden_hostitelu_status_a_nedelni_prehled(scenar):
    svet = scenar
    st, ne = PONDELI + timedelta(days=2), PONDELI + timedelta(days=6)
    uklid(svet, PONDELI.date(), "3333")
    svet.smoobu.pridej_rezervaci("R1", (PONDELI + timedelta(days=10)).date(), (PONDELI + timedelta(days=12)).date())
    svet.model.odpovedi["týdenní přehled"] = {
        "doporuceni": [{"byt": "Testbyt", "co_doplnit": "Dětská postýlka.", "proc": "ptal se host",
                        "veta_pro_vasila": "Vasile, do Testbytu doplň: postýlka [ano/ne, kde]."}],
        "nechat_na_hostitelich": [], "shrnuti": "Klidný týden."}

    # Po – host se ptá na něco, co ve znalostní bázi není → Vasil se doptá
    svet.smoobu.napis_host("R1", "Do you have a baby crib?")
    svet.model.odpovez(rozhodnuti="eskalovat", text="We will check and get back to you.", navrh="Postýlka – nevím.")
    do_casu(svet, PONDELI.replace(minute=30))
    assert any("POTŘEBUJU TĚ" in z["text"] for z in svet.telegram.zpravy)

    # St 14:00 – hostitelé jdou do bytu: /status ukáže stav a kódy, po 15 minutách zmizí
    do_casu(svet, st.replace(hour=14), krok=3600)
    pred = len(svet.telegram.zpravy)
    prikaz = svet.telegram.napis(svet.smoobu, svet.db, "/status")
    [status] = svet.telegram.zpravy[pred:]
    assert "Testbyt – 🟢 volno do 12. 11." in status["text"] and "🔑 byt 3333" in status["text"]
    do_casu(svet, st.replace(hour=14, minute=20))
    assert sorted(svet.telegram.smazane) == sorted([prikaz, status["id"]])

    # St 15:00 – odkaz na inzerát pro hosta / kolegu, po 10 minutách zmizí
    do_casu(svet, st.replace(hour=15))
    pred = len(svet.telegram.zpravy)
    prikaz = svet.telegram.napis(svet.smoobu, svet.db, "/odkaz testbyt")
    [odkaz] = svet.telegram.zpravy[pred:]
    assert "🔗 Testbyt" in odkaz["text"] and "Airbnb:" in odkaz["text"] and "Booking:" in odkaz["text"]
    do_casu(svet, st.replace(hour=15, minute=20))
    assert {prikaz, odkaz["id"]} <= set(svet.telegram.smazane)

    # Ne 19:00 – přehled týdne s dotazem na postýlku a doporučením, jen jednou
    do_casu(svet, ne.replace(hour=18), krok=3600)
    do_casu(svet, ne.replace(hour=19, minute=30))
    [prehled] = [z for z in svet.telegram.zpravy if "TÝDENNÍ PŘEHLED" in z["text"]]
    assert "Do you have a baby crib?" in prehled["text"] and "Vasile, do Testbytu doplň" in prehled["text"]
    # Sněmovna: úvodní přehled hned v pondělí, v pondělí příští týden souhrn (tady už neběží)
    [snemovna] = [z for z in svet.telegram.zpravy if "HLÍDÁNÍ SNĚMOVNY" in z["text"]]
    assert "Tisk 106" in snemovna["text"]
    zasady(svet)
