"""Nastavení agenta – čte se ze souboru .env v kořeni projektu."""
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

ZNALOSTI_DIR = ROOT / "znalostni-baze"
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "agent.db"
LOG_PATH = DATA_DIR / "agent.log"

SMOOBU_API_KEY = os.getenv("SMOOBU_API_KEY", "").strip()
SMOOBU_API_SECRET = os.getenv("SMOOBU_API_SECRET", "").strip()

# Claude Opus 5.5 – odpovědi hostům, překlady, chat, přehledy (od 30. 11. 2026; dřív claude-opus-5)
MODEL = os.getenv("MODEL", "claude-opus-5-5").strip()
# hloubka uvažování modelu: low / medium / high (Opus 5.5 má výchozí medium, nastavuje se výslovně)
EFFORT = os.getenv("EFFORT", "medium").strip()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# "navrh" = agent hostům nic neposílá, jen ti posílá návrhy odpovědí
# "ostre" = agent odpovídá hostům sám
REZIM = os.getenv("REZIM", "navrh").strip().lower()
INTERVAL_MINUT = int(os.getenv("INTERVAL_MINUT", "3"))
HODNOCENI_HOSTU = os.getenv("HODNOCENI_HOSTU", "ne").strip().lower() == "ano"
HODNOCENI_HODINA = int(os.getenv("HODNOCENI_HODINA", "11"))  # kdy denně připravit návrhy hodnocení
# Instrukce k příjezdu: večer (PRIJEZD_HODINA) se připraví na zítřek ke schválení,
# schválené se odešlou v den příjezdu v PRIJEZD_ODESLAT_HODINA
PRIJEZD_HODINA = int(os.getenv("PRIJEZD_HODINA", "18"))
PRIJEZD_ODESLAT_HODINA = int(os.getenv("PRIJEZD_ODESLAT_HODINA", "10"))
# ano = instrukce k příjezdu se v PRIJEZD_ODESLAT_HODINA odešlou samy (bez schválení, jde je jen zrušit);
# odpovědi na zprávy hostů se dál řídí REZIM
KONTROLA_KALENDARE_HODIN = float(os.getenv("KONTROLA_KALENDARE_HODIN", "1"))  # jak často hlídat dvojí rezervace
# ano = jednoduché zprávy hostů (díky, ok, čas příjezdu – trideni.je_jednoducha) vyřizuje levnější MODEL_JEDNODUCHE
# ano = čisté zdvořilosti hostů (díky, 👍, ok) vyřídí pravidlo bez modelu (trideni.odpoved_na_zdvorilost)
# ---- přepínače funkcí (výchozí vypnuto; na serveru zapnuté v .env)
KONTROLA_KALENDARE = os.getenv("KONTROLA_KALENDARE", "ne").strip().lower() == "ano"        # hodinová kontrola overbookingu
NABIDKA_DRIVEJSIHO_CHECKINU = os.getenv("NABIDKA_DRIVEJSIHO_CHECKINU", "ne").strip().lower() == "ano"
HLIDANI_UKLIDU_K_PRIJEZDU = os.getenv("HLIDANI_UKLIDU_K_PRIJEZDU", "ne").strip().lower() == "ano"  # ve 14:00 neuklizeno
OPRAVA_KODU_PO_UKLIDU = os.getenv("OPRAVA_KODU_PO_UKLIDU", "ne").strip().lower() == "ano"  # D3 varianta B
CHAT_PRES_TELEGRAM = os.getenv("CHAT_PRES_TELEGRAM", "ne").strip().lower() == "ano"        # „Conrade, …“ ve skupině
ZDVORILOSTI_BEZ_MODELU = os.getenv("ZDVORILOSTI_BEZ_MODELU", "ne").strip().lower() == "ano"
LEVNEJSI_MODEL_PRO_JEDNODUCHE = os.getenv("LEVNEJSI_MODEL_PRO_JEDNODUCHE", "ne").strip().lower() == "ano"
MODEL_JEDNODUCHE = os.getenv("MODEL_JEDNODUCHE", "claude-sonnet-5-5").strip()
PRIJEZDY_AUTOMATICKY = os.getenv("PRIJEZDY_AUTOMATICKY", "ne").strip().lower() == "ano"
# ano = po zprávě hosta počkat POCKAT_NA_DALSI_ZPRAVY_MINUT, jestli nenapíše další, a odpovědět na všechny najednou
POCKAT_NA_DALSI_ZPRAVY = os.getenv("POCKAT_NA_DALSI_ZPRAVY", "ne").strip().lower() == "ano"
POCKAT_NA_DALSI_ZPRAVY_MINUT = float(os.getenv("POCKAT_NA_DALSI_ZPRAVY_MINUT", "5"))
# ano = po každé odpovědi, kterou agent v ostrém režimu poslal sám, přijde do skupiny oznámení s textem
HLASIT_AUTOMATICKE_ODPOVEDI = os.getenv("HLASIT_AUTOMATICKE_ODPOVEDI", "ne").strip().lower() == "ano"
# ano = podpis nepíše model; kód ho doplní jen do první naší zprávy v konverzaci a do zpráv po skončení pobytu
# (instrukce k příjezdu ho mají vždy) – podpis.py
PODPIS_JEN_ZACATEK_A_KONEC = os.getenv("PODPIS_JEN_ZACATEK_A_KONEC", "ne").strip().lower() == "ano"
# Zprávy k odjezdu (odjezdy.py, DECISIONS D6, D12): den před odjezdem (15:00) check-out + poděkování + sleva pro vracející se
# hosty z Airbnb (0 = bez slevy); v den odjezdu zvlášť prosba o hodnocení. Odejdou samy, hostitelé je mohou zrušit.
ZPRAVA_PRED_ODJEZDEM = os.getenv("ZPRAVA_PRED_ODJEZDEM", "ne").strip().lower() == "ano"
ZPRAVA_PRED_ODJEZDEM_HODINA = int(os.getenv("ZPRAVA_PRED_ODJEZDEM_HODINA", "15"))  # do 2. 12. 2026 18:00
SLEVA_NA_DALSI_POBYT_PROCENT = int(os.getenv("SLEVA_NA_DALSI_POBYT_PROCENT", "0"))
PROSBA_O_HODNOCENI = os.getenv("PROSBA_O_HODNOCENI", "ne").strip().lower() == "ano"
PROSBA_O_HODNOCENI_HODINA = int(os.getenv("PROSBA_O_HODNOCENI_HODINA", "12"))
# ano = příkaz /status v Telegramu: stav bytů a kódy ke dveřím domu a bytu (zpráva se po 15 min smaže)
PRIKAZ_STATUS = os.getenv("PRIKAZ_STATUS", "ne").strip().lower() == "ano"
# ano = příkaz /odkaz <byt> v Telegramu: odkaz na inzerát bytu na Airbnb a Bookingu (zpráva se po 10 min smaže)
PRIKAZ_ODKAZ = os.getenv("PRIKAZ_ODKAZ", "ne").strip().lower() == "ano"
# ano = v neděli v TYDENNI_PREHLED_HODINA přehled týdne: kde Conrad potřeboval hostitele a co doplnit (i /prehled)
TYDENNI_PREHLED = os.getenv("TYDENNI_PREHLED", "ne").strip().lower() == "ano"
TYDENNI_PREHLED_HODINA = int(os.getenv("TYDENNI_PREHLED_HODINA", "19"))
# ano = hlídání Poslanecké sněmovny (legislativa.py): návrhy zákonů a jednání ke krátkodobému ubytování do skupiny
HLIDANI_LEGISLATIVY = os.getenv("HLIDANI_LEGISLATIVY", "ne").strip().lower() == "ano"
LEGISLATIVA_HODINY = [int(h) for h in os.getenv("LEGISLATIVA_HODINY", "7,19").split(",") if h.strip()]  # stažení dat
LEGISLATIVA_SOUHRN_HODINA = int(os.getenv("LEGISLATIVA_SOUHRN_HODINA", "8"))  # pondělní souhrn
# Doporučení podniků z Google Maps (podniky.py): nástroj pro model jen se zapnutým přepínačem a vyplněným klíčem
DOPORUCENI_PODNIKU = os.getenv("DOPORUCENI_PODNIKU", "ne").strip().lower() == "ano"
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
DOPORUCENI_MIN_HODNOCENI = float(os.getenv("DOPORUCENI_MIN_HODNOCENI", "4.0"))
DOPORUCENI_MIN_RECENZI = int(os.getenv("DOPORUCENI_MIN_RECENZI", "100"))
DOPORUCENI_MAX_PESKY_MIN = int(os.getenv("DOPORUCENI_MAX_PESKY_MIN", "15"))

# Aplikace úklidů (uklid.kolbl-apartments.cz) – účet agenta; prázdné = napojení vypnuté
UKLIDY_URL = os.getenv("UKLIDY_URL", "").strip()
UKLIDY_LOGIN = os.getenv("UKLIDY_LOGIN", "").strip()
UKLIDY_HESLO = os.getenv("UKLIDY_HESLO", "").strip()
UKLIDY_INTERVAL_MINUT = int(os.getenv("UKLIDY_INTERVAL_MINUT", "10"))  # jak často číst aplikaci úklidů
# ano = zpráva před odjezdem se zeptá, v kolik host odjede, a čas, který host napíše, agent zapíše do aplikace úklidů
# (cas_odjezdu.py, D12) přes její API s klíčem UKLIDY_API_KLIC
CAS_ODJEZDU = os.getenv("CAS_ODJEZDU", "ne").strip().lower() == "ano"
UKLIDY_API_KLIC = os.getenv("UKLIDY_API_KLIC", "").strip()
# Dřívější check-in: když je úklid v den příjezdu hotový mezi DRIVEJSI_CHECKIN_OD a půl hodinou před check-inem,
# agent hostovi nabídne, že může přijít dřív (v režimu návrhů jen ke schválení)
DRIVEJSI_CHECKIN_OD = os.getenv("DRIVEJSI_CHECKIN_OD", "10:00").strip()
UKLID_KONTROLA_HODINA = int(os.getenv("UKLID_KONTROLA_HODINA", "14"))  # v den příjezdu: je už uklizeno?

TIMEZONE = "Europe/Prague"

# Měsíční vyhodnocení bytů (vykon.py, D13, D14): ano = Google tabulka aktuálního měsíce (obsazenost, průměrná cena za
# noc, tržba) se přepíše každý den v MESICNI_VYKON_CAS, poslední den v měsíci jde do skupiny odkaz; příkaz /tabulka. Zápis na Google Disk přes Google Apps Script
# (server/google-apps-script.gs): URL nasazené webové aplikace a tajný klíč, který je i ve skriptu.
MESICNI_VYKON = os.getenv("MESICNI_VYKON", "ne").strip().lower() == "ano"
MESICNI_VYKON_CAS = os.getenv("MESICNI_VYKON_CAS", "23:00").strip()
GOOGLE_SKRIPT_URL = os.getenv("GOOGLE_SKRIPT_URL", "").strip()
GOOGLE_SKRIPT_KLIC = os.getenv("GOOGLE_SKRIPT_KLIC", "").strip()
GOOGLE_SLOZKA = os.getenv("GOOGLE_SLOZKA", "").strip()   # odkaz na složku v Google Disku (nebo její ID)
# měna ceny podle kanálu, když ji Smoobu neuvede v detailu ceny (Booking.com u nás účtuje v EUR)
MENA_KANALU = dict(x.split(":", 1) for x in os.getenv("MENA_KANALU", "Booking.com:EUR,Airbnb:CZK").replace(" ", "").split(",")
                   if ":" in x)
# od kdy má Smoobu úplná data (připojení kanálů) – u dřívějších měsíců tabulka upozorní, že pobyty mohou chybět
_vykon_od = os.getenv("VYKON_DATA_OD", "").strip()
VYKON_DATA_OD = date.fromisoformat(_vykon_od) if _vykon_od else None
