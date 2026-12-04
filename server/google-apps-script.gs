/**
 * Conrad – zápis Google tabulek na Disk (měsíční vyhodnocení bytů, agent/vykon.py, DECISIONS D13).
 *
 * Běží ve VAŠEM Google účtu jako webová aplikace („Spustit jako: Já“, přístup „Kdokoli“). Agent na serveru
 * nemá žádné heslo ani přístup ke Googlu – jen adresu této aplikace a tajný klíč níže (GOOGLE_SKRIPT_URL,
 * GOOGLE_SKRIPT_KLIC v .env). Bez správného klíče skript nic neudělá.
 *
 * Co umí: ve složce GOOGLE_SLOZKA (bez ní si jednou založí vlastní) založí tabulku s daným názvem – existuje-li,
 * přepíše její obsah – a vrátí odkaz. Nic jiného na Disku nečte ani nemaže (kromě listů uvnitř svých tabulek).
 *
 * Nastavení: viz README, oddíl „Měsíční vyhodnocení bytů“.
 */
const KLIC = 'SEM_VLOZTE_KLIC';

function doPost(e) {
  try {
    const data = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    if (KLIC === 'SEM_VLOZTE_KLIC' || KLIC.length < 20) return odpoved({ok: false, chyba: 'skript nemá nastavený klíč'});
    if (data.klic !== KLIC) return odpoved({ok: false, chyba: 'špatný klíč'});
    if (data.akce === 'test') {
      return odpoved(data.slozka_id ? {ok: true, slozka: najdiSlozku(null, data.slozka_id).getName()} : {ok: true});
    }
    const zamek = LockService.getScriptLock();
    zamek.waitLock(60000);
    try {
      const slozka = najdiSlozku(data.slozka, data.slozka_id);
      const tabulka = najdiTabulku(slozka, data.tabulka);
      zapisListy(tabulka, data.listy || []);
      return odpoved({ok: true, url: tabulka.getUrl()});
    } finally {
      zamek.releaseLock();
    }
  } catch (chyba) {
    return odpoved({ok: false, chyba: String(chyba && chyba.message || chyba).slice(0, 300)});
  }
}

function odpoved(obsah) {
  return ContentService.createTextOutput(JSON.stringify(obsah)).setMimeType(ContentService.MimeType.JSON);
}

/** Vaše složka (GOOGLE_SLOZKA); bez ní se jednou založí vlastní, její ID si skript pamatuje. */
function najdiSlozku(nazev, id) {
  if (id) {
    let vase;
    try {
      vase = DriveApp.getFolderById(id);
    } catch (chyba) {
      throw new Error('složka z GOOGLE_SLOZKA neexistuje nebo k ní tento Google účet nemá přístup');
    }
    if (vase.isTrashed()) throw new Error('složka z GOOGLE_SLOZKA je v koši');
    return vase;
  }
  if (!nazev) throw new Error('chybí název složky');
  const vlastnosti = PropertiesService.getScriptProperties();
  const ulozene = vlastnosti.getProperty('slozka_' + nazev);
  if (ulozene) {
    try {
      const slozka = DriveApp.getFolderById(ulozene);
      if (!slozka.isTrashed()) return slozka;
    } catch (chyba) { /* smazaná – založí se znovu */ }
  }
  const nalezene = DriveApp.getRootFolder().getFoldersByName(nazev);
  let slozka = null;
  while (nalezene.hasNext()) {
    const f = nalezene.next();
    if (!f.isTrashed()) { slozka = f; break; }
  }
  slozka = slozka || DriveApp.createFolder(nazev);
  vlastnosti.setProperty('slozka_' + nazev, slozka.getId());
  return slozka;
}

/** Tabulka se stejným názvem ve složce se znovu použije (obsah se přepíše), jinak se založí nová. */
function najdiTabulku(slozka, nazev) {
  if (!nazev) throw new Error('chybí název tabulky');
  const soubory = slozka.getFilesByName(nazev);
  while (soubory.hasNext()) {
    const f = soubory.next();
    if (!f.isTrashed() && f.getMimeType() === MimeType.GOOGLE_SHEETS) return SpreadsheetApp.openById(f.getId());
  }
  const tabulka = SpreadsheetApp.create(nazev);
  tabulka.setSpreadsheetLocale('cs_CZ');
  tabulka.setSpreadsheetTimeZone('Europe/Prague');
  DriveApp.getFileById(tabulka.getId()).moveTo(slozka);
  return tabulka;
}

/** Každý list: hodnoty (indexy od 0), číselné formáty, tučné řádky, ukotvení. Listy navíc se smažou. */
function zapisListy(tabulka, listy) {
  if (!listy.length) throw new Error('žádné listy');
  const nazvy = listy.map(function (l) { return String(l.nazev).slice(0, 99); });
  listy.forEach(function (l, i) {
    let list = tabulka.getSheetByName(nazvy[i]) || tabulka.insertSheet(nazvy[i]);
    list.clear();
    list.setFrozenRows(0);
    list.setFrozenColumns(0);
    const hodnoty = (l.hodnoty || []).map(function (r) { return r || []; });
    const sirka = Math.max(1, Math.max.apply(null, hodnoty.map(function (r) { return r.length; })));
    if (hodnoty.length) {
      const obdelnik = hodnoty.map(function (r) {
        const radek = [];
        for (let j = 0; j < sirka; j++) {
          let v = j < r.length ? r[j] : '';
          if (v === null || v === undefined) v = '';
          if (typeof v === 'string' && v.charAt(0) === '=') v = "'" + v;   // text, nikdy vzorec
          radek.push(v);
        }
        return radek;
      });
      if (list.getMaxColumns() < sirka) list.insertColumnsAfter(list.getMaxColumns(), sirka - list.getMaxColumns());
      list.getRange(1, 1, obdelnik.length, sirka).setValues(obdelnik);
    }
    (l.formaty || []).forEach(function (f) {
      const r0 = f.radky[0], r1 = f.radky[1], s0 = f.sloupce[0], s1 = f.sloupce[1];
      list.getRange(r0 + 1, s0 + 1, r1 - r0 + 1, s1 - s0 + 1).setNumberFormat(f.format);
    });
    (l.tucne_radky || []).forEach(function (r) {
      list.getRange(r + 1, 1, 1, sirka).setFontWeight('bold');
    });
    if (l.zmrazit_radky) list.setFrozenRows(l.zmrazit_radky);
    if (l.zmrazit_sloupce) list.setFrozenColumns(l.zmrazit_sloupce);
    list.autoResizeColumns(1, sirka);
    for (let j = 1; j <= sirka; j++) {   // dlouhé nadpisy a poznámky přetečou do vedlejších buněk
      if (list.getColumnWidth(j) > 260) list.setColumnWidth(j, 260);
    }
  });
  tabulka.getSheets().forEach(function (list) {
    if (nazvy.indexOf(list.getName()) < 0) tabulka.deleteSheet(list);
  });
  nazvy.forEach(function (nazev, i) {
    tabulka.setActiveSheet(tabulka.getSheetByName(nazev));
    tabulka.moveActiveSheet(i + 1);
  });
  tabulka.setActiveSheet(tabulka.getSheetByName(nazvy[0]));
}

/** Ruční spuštění v editoru (tlačítko ▶ Spustit) – jen kvůli udělení oprávnění k Disku a Tabulkám. */
function povolit() {
  DriveApp.getRootFolder();
  SpreadsheetApp.getActiveSpreadsheet();
  Logger.log('Oprávnění jsou v pořádku.');
}
