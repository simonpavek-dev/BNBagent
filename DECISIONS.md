# DECISIONS

Rozhodnutí, která může udělat jen hostitel. Každé s možnostmi; po rozhodnutí doplnit výsledek a datum.

## D1 – Citlivá data ve veřejném repozitáři (rozhodnuto 12. 10. 2026)
Repo `simonpavek-dev/BNBagent` je veřejné (při založení bylo soukromé). V repu je:
- v současném `znalostni-baze/obecne.yaml`: WhatsApp čísla Simona a Michaela (v podpisu a v `nouzove_kontakty`),
- v historii commitů (`65c9a7a` → smazáno v `6feb0d3`): jméno skutečné hostky v příkladu ve staré specifikaci API.
- e-mail a jméno autora ve všech commitech, interní ID bytů ve Smoobu a 2 ID rezervací (v historii).
Kódy, adresy, hesla ani klíče v historii nejsou (prověřeno grepem celé historie).

Možnosti:
- **A) Repo vrátit na soukromé** (GitHub → Settings → Danger zone → Change visibility). Nejrychlejší, nic se nemaže.
- **B) Nechat veřejné a vyčistit:** čísla přesunout z `obecne.yaml` mimo git (např. `.env` / soubor ignorovaný gitem),
  historii přepsat (`git filter-repo`) a force-push. Pozor: přepsání historie je nevratné a kopie (forky, cache)
  už mohou existovat – čísla by se tím z internetu jistě nesmazala.
- **C) Nechat veřejné, jen přesunout čísla mimo git** pro budoucnost; historii nechat.

Výsledek: **nechat všechno, jak je** – repo zůstává veřejné, historie se nepřepisuje, čísla zůstávají
v `obecne.yaml`. Nová data hostů do repa dál nesmí (pravidlo v CLAUDE.md).

## D2 – Výchozí stav existujících funkcí vs. pravidlo „nová funkce = přepínač, výchozí vypnuto“ (rozhodnuto 12. 10. 2026)
Napojení na aplikaci úklidů, nabídka dřívějšího check-inu a hodinová kontrola kalendáře běží bez vlastního přepínače.
Možnosti: A) doplnit přepínače, výchozí vypnuto, a na serveru je zapnout v `.env` (chování se nezmění);
B) nechat jak je a pravidlo platí jen pro nové funkce.

Výsledek: **A** – přepínače KONTROLA_KALENDARE, NABIDKA_DRIVEJSIHO_CHECKINU, HLIDANI_UKLIDU_K_PRIJEZDU,
OPRAVA_KODU_PO_UKLIDU, CHAT_PRES_TELEGRAM; HODNOCENI_HOSTU výchozí ne. Na serveru všechny zapnuté (chování beze změny).
Bez přepínače zůstávají bezpečnostní základy: fronta upozornění, brána, převzetí kódu z aplikace úklidů, vyřizování zpráv.

## D3 – Kód keyboxu pro hosta, před jehož příjezdem ještě neproběhl úklid (rozhodnuto 12. 10. 2026)
Instrukce se připravují večer předem / odcházejí v 10:00, úklid (a případná změna kódu) bývá až kolem poledne.
Možnosti: A) poslat instrukce až po odkliknutí úklidu (kód vždy správný, ale později);
B) poslat v 10:00 s aktuálním kódem a když se po úklidu kód změní, poslat hostovi opravu.

Výsledek: **B** – instrukce v 10:00 jako dosud; po změně kódu v aplikaci úklidů agent pošle hostům, kteří instrukce se
starým kódem už dostali, opravu s novým kódem (stejnou cestou jako instrukce – automaticky / ke schválení).

## D4 – Co dostane host, když se agent v ostrém režimu doptává hostitelů (21. 10. 2026)
Možnosti: A) hned krátkou průběžnou odpověď („podíváme se na to a brzy se ozveme“), hostitelé dostanou eskalaci
s návrhem; B) hostovi nic, dokud neodpoví hostitelé.

Výsledek: **A** (doporučení, hostitel schválil plán bez výhrady) – chování jako dosud. Změna = jen úprava v
`prace._vyrid_jednu` (ostrý režim posílá i `eskalovat`), kdykoli na pokyn hostitele.

## D5 – Podpis ve zprávách hostům (rozhodnuto 24. 11. 2026)
Dosud byl „Rentys team“ + WhatsApp Simon a Michael pod každou zprávou. Hostitel chce podpis jen při zahájení
a ukončení konverzace, ve tvaru „Rentys – …“.
Možnosti textu: A) „Rentys team“, B) „Rentys Prague“, C) „Rentys – Simon & Michael“ a pod tím WhatsApp čísla.
Instrukce k příjezdu (uprostřed konverzace): A) dál s plným podpisem, B) bez podpisu.

Výsledek: text **C**, instrukce **A** (s WhatsApp čísly). Podpis doplňuje kód (`podpis.py`, přepínač
`PODPIS_JEN_ZACATEK_A_KONEC`): první naše zpráva v konverzaci, zprávy po skončení pobytu, instrukce k příjezdu
a rozlučkové zprávy (P3.2). Text podpisu se mění v `obecne.yaml` na serveru (přes „Vasile, …“), ne v gitu.

## D6 – Zpráva před odjezdem, prosba o hodnocení a sleva na další pobyt (rozhodnuto 24. 11. 2026)
Hostitel navrhl 5% slevu na další pobyt výměnou za hodnocení. Pravidla recenzí Airbnb zakazují dávat cokoli
hodnotného (slevu, refundaci) výměnou za recenzi – hrozí smazání recenzí a omezení účtu; Booking má podobné pravidlo.
Možnosti: A) jen prosba o hodnocení, B) sleva pro všechny vracející se hosty nezávisle na recenzi, C) sleva za hodnocení.

Výsledek: zprávy rozdělit – **večer před odjezdem v 18:00** informace k check-outu, poděkování a nabídka slevy na
další pobyt; **v den odjezdu** zvlášť prosba o hodnocení. Podmínka, aby to bylo v pořádku: sleva nesmí záviset na
hodnocení – dostane ji každý vracející se host, texty na sebe neodkazují (zpráva o slevě nezmiňuje recenzi a naopak).
Uplatnění jen přes platformu (platba mimo Airbnb/Booking je v `nikdy`): host napíše před další rezervací a hostitelé
mu pošlou speciální nabídku na Airbnb. Slevu zmiňovat jen hostům z Airbnb (Booking individuální slevu jednoduše
neumí), prosba o hodnocení ve 12:00 v den odjezdu (po check-outu), pobyt na 1 noc bez večerní zprávy, prosba
o hodnocení po eskalaci během pobytu jen ke schválení – hostitel potvrdil 24. 11. („pokračuj“ po plánu P3.2).

## D7 – Doporučení podniků z Google Maps (rozhodnuto 24. 11. 2026)
Hostitel chce, aby agent na dotaz hosta sám prošel Google Maps v okolí bytu a doporučil top 3 podniky: hodnocení
aspoň 4 hvězdičky z rozumného počtu recenzí a otevírací doba, která sedí na den a čas, na který se host ptá.
Možnosti zdroje: A) Google Places API (New) – placené (35 $ / 1 000 dotazů, 1 000 měsíčně zdarma), spolehlivá data
o hodnocení a otevírací době; B) hledání na webu – zdarma, ale hodnocení a otevírací doby nespolehlivé; C) stahování
stránek Google Maps – porušuje podmínky Googlu.

Výsledek: **A** (plán schválen 24. 11.). Výchozí meze: hodnocení ≥ 4,0, ≥ 100 recenzí, ≤ 15 min pěšky (vše v `.env`).
Seznam vkládá kód (značka [TIPY Z MAP n]), model hodnocení ani otevírací doby nepíše. Klíč Google zakládá hostitel.

## D8 – Jak se prokáže vracející se host kvůli slevě (rozhodnuto 27. 11. 2026)
Možnosti: 1) host napíše do konverzace minulého pobytu (stejný účet = ověřeno), záložně číslo rezervace (Smoobu ho má
u všech rezervací od 27. 8. 2026 jako `reference-id`); 2) osobní kód RENTYS-XXXX, který Vasil vydá a eviduje (tabulka);
3) screenshot ubytování (nedoporučeno – nejde ověřit, dá se upravit).
Ověřeno 27. 11.: Airbnb dovolí hostovi psát hostiteli i po skončení pobytu (nápověda Airbnb „Contacting hosts“);
Booking jen 66 dní po odjezdu (hostitel odpoví do 14 dní), zprávy čitelné 1 rok (developers.booking.com, messaging).
Ve Smoobu: po odjezdu napsali 3 z 31 hostů z Airbnb (nejpozději za 7 dní), z Bookingu nikdo (0 z 84).

Výsledek: **1** – host napíše na Airbnb (do staré konverzace nebo nové zprávy) a odkáže se na číslo rezervace, které si
má podle zprávy uložit; hostitelé ověří ve Smoobu a pošlou speciální nabídku. Text odstavce je v `obecne.yaml` na
serveru (`sablona_slevy_na_dalsi_pobyt`). Sleva dál jen hostům z Airbnb (D6). Varianta 2 (kódy + tabulka) zrušena.

## D9 – Odpovědi z reportu „kde vás Vasil potřeboval“ (rozhodnuto 29. 11. 2026)
- **Dřívější check-in** (i automatická žádost Bookingu „I'd like to request check-in at …“): Vasil odpoví sám –
  od 15:00, když bude byt v den příjezdu připravený dřív, dáme vědět a je to zdarma; potvrzují jen hostitelé (nabídka
  ke schválení po úklidu, `uklidy._nabidni_drivejsi_checkin`). Úschovnu zmíní jen na dotaz na kufry.
- **Peníze:** platba jen přes platformu, na místě se nic nevybírá (ani kauce) – Vasil odpoví sám; refundace a změny
  rezervace dál vždy hostitelé.
- **Pozdní check-out a poruchy:** vždy hostitelé.
- **Vybavení:** Školská – 5. a 6. host na gauči v obýváku, ručníky vždy; Sokolská – TV funguje, Netflix není v ceně;
  Vojtěšská – 1kk (vpravo) a 2kk max. 2 hosté, 2+1 max. 4, ručníky jsou, polštáře navíc nenabízíme.
Zapsáno do znalostní báze na serveru (`obecne.yaml` a byty; záloha `data/zaloha-kb-2026-11-29`), ověřeno příkazem
`zkouska` (dřívější check-in a platba → odpověď sám, pozdní check-out → eskalace).
Otevřené: topení (Petrská, Školská), postup ke keyboxu (Sokolská), nonstop kontakt a náhradní klíč, patro Vojtěšská
1kk/2kk, faktury.

## D10 – Modely Claude a zprávy bez odpovědi (rozhodnuto 30. 11. 2026)
Modely: A) přejít na Claude Opus 5.5 + Sonnet 5.5 (o 20 % levnější, novější), B) nechat Opus 5 + Sonnet 5; překlady
A) stejným modelem jako odpovědi, B) Haiku 5.5 (úspora ~1 USD/měsíc). Výsledek: **A** a **A**, `EFFORT=medium`.
Zprávy, které nevyžadují odpověď (díky, ok, 👍, rozloučení, potvrzení domluveného): Vasil neodpovídá (stav
„neodpovidat“, do skupiny nic). Oznámený čas příjezdu dál krátce potvrdí. Dřív za 30 dní 25 odpovědí na čisté díky.

## D11 – Agent se jmenuje Conrad (rozhodnuto 30. 11. 2026)
Vasil přejmenován na **Conrad**. Ve skupině reaguje na „Conrade, …“, „Conrad“ i „Konrade“ (a dál na @zmínku bota
a odpověď na jeho zprávu); staré „Vasile, …“ už ignoruje (varianta „jen Conrade“, ne obě jména na přechod).
Zobrazované jméno bota v Telegramu = „Conrad“ (setMyName); uživatelské jméno @Vasilbnb_bot zůstává – změnit jde jen
v BotFatheru. Hostům se nic nemění (podpis „Rentys – Simon & Michael“). Klíče exportu pro analýzu (`od_vasila`,
`navrh_vasila`) zůstávají kvůli kompatibilitě se staršími exporty.

## D12 – Čas odjezdu do aplikace úklidů (rozhodnuto 2. 12. 2026)
Úklidová aplikace nově ukazuje uklízečkám, v kolik host odjede, a má k tomu API (`/api/agent/stays`, klíč
`UKLIDY_API_KLIC`). Varianty: A) jedna zpráva – stávající připomínka check-outu se přesune z 18:00 na 15:00 a přibude
do ní otázka na čas odjezdu, B) dvě zprávy (15:00 otázka, 18:00 připomínka), C) jen otázka. Výsledek: **A**
(přepínač `CAS_ODJEZDU`). Na oznámený čas Conrad krátce poděkuje (jako u času příjezdu). Čas pozdější než check-out
nezapisuje (pozdní check-out schvalují hostitelé). Zprávu nedostane host, který v bytě pokračuje další rezervací
(stejné jméno nebo e-mail, příjezd = den odjezdu), ani pobyt na 1 noc. Check-out Školské opraven na 11:00 (aplikace
úklidů i pokyny pro Conrada; znalostní báze měla 10:00).
Doplněno 4. 12. 2026: do aplikace jde **přesně čas, který host napsal** („letíme v 8“ → 08:00) – nic se neodečítá
ani neodhaduje, aby uklízečka nepřišla, když je host ještě v bytě. Rozmezí → pozdější čas. Bez konkrétního času
(„brzy ráno“, „za hodinu“) se nezapíše nic (standardní check-out). Pojistka v kódu: čas od modelu se zapíše, jen
když ve zprávě hosta stojí (číslem nebo slovem cs/en/de); jinak nic. Čas po check-outu (pozdní let) se nezapíše a
sám o sobě není žádost o pozdní check-out (dřív šlo do skupiny „ℹ️ … pozdní check-out je na vás“, zrušeno).

## D13 – Měsíční vyhodnocení bytů do Google tabulky (rozhodnuto 4. 12. 2026)
Hostitelé chtějí každý měsíc výkon bytů (obsazenost, průměrná cena za noc, tržba) – jedna tabulka za měsíc, každý byt
na vlastním listu, v Google Disku. Rozhodnutí (přepínač `MESICNI_VYKON`):
- Tržba **hrubá i čistá v Kč**; EUR kurzem ČNB ke dni příjezdu; čistá = hrubá − provize platformy ze Smoobu, chybí-li
  provize, poznámka (čistá je pak nadhodnocená). Rezervace přes přelom měsíce se dělí poměrem nocí.
- **Obsazenost = prodané noci / všechny noci měsíce**; blokované noci se neodečítají, jen se uvedou v poznámce.
- Zápis přes **Google Apps Script webovou aplikaci** v účtu hostitele (klíč `GOOGLE_SKRIPT_KLIC`). Varianty: servisní
  účet (s osobním Gmailem nemá kde ukládat soubory – kvóta 0), OAuth (aplikace v režimu Testování ztrácí přístup
  po 7 dnech, ověření Googlem je zdlouhavé), CSV/xlsx do skupiny (není v Disku). Apps Script nepotřebuje na serveru
  žádné přihlašovací údaje Googlu a nevyprší.
- **Bez tržního srovnání** (zatím): spolehlivá data o okolních bytech jsou jen placená a odhadovaná (AirROI ~0,10 USD
  za dotaz, jen Airbnb; AirDNA jen pro firmy; PriceLabs bez API). Lze přidat později.
- 1. v měsíci v 9:00 za předchozí měsíc + `/vykon <měsíc>`. Zpětně jen listopad 2026 – starší měsíce mají hostitelé
  zpracované ručně (4. 12.). Rezervace z doby před připojením Smoobu (hromadný import 26. 9. a 5. 10.: bez provize,
  rozpisu ceny a počtu hostů) se neřeší – provize se nedopočítává, tabulka ji jen uvede v poznámce.

## D14 – Výkon bytů průběžně každý den (rozhodnuto 4. 12. 2026)
Hostitelé chtějí tabulku k dispozici už během měsíce a do Telegramu jen odkaz na konci měsíce. Rozhodnutí: tabulka
aktuálního měsíce se přepisuje každý den ve **23:00** (`MESICNI_VYKON_CAS`), do skupiny při tom nic. **Poslední den
v měsíci** po aktualizaci jde do skupiny jen „📊 Výkon bytů – <měsíc>“ a odkaz, bez čísel a komentáře; nepovede-li se
to do půlnoci, dokončí se další den (opakování po 20 min, ⚠️ hned). Průběžná denní chyba se hlásí až druhý den po sobě.
Zpráva 1. v měsíci v 9:00 (D13) zrušena; `/vykon` také odpovídá jen odkazem. Průběžná obsazenost počítá rezervované
noci do konce měsíce (stav kalendáře), tabulka to uvádí.
Doplněno 4. 12. 2026: příkaz se jmenuje **`/tabulka`** (bez měsíce = aktuální měsíc; `/vykon` funguje dál jako
původní název, v nabídce není). Jednorázově 5. 12. v 9:00 odkazy na listopad a průběžný prosinec (systemd-run na
serveru, `python -m agent vykon 2026-11 2026-12 --do-skupiny`); dál prosinec až poslední den nebo na `/tabulka`.
