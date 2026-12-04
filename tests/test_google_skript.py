"""server/google-apps-script.gs (D13) se opravdu spustí: Node ho načte s napodobeným Google Diskem a Tabulkami
a zavolá doPost se stejnými daty, jaká posílá agent (vykon.py). Hlídá syntaxi i logiku dřív, než skript hostitel
vloží do Googlu. Bez Node se přeskočí."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from agent import config, vykon
from test_vykon import mesic  # noqa: F401  – stejná data jako testy výpočtu

SKRIPT = Path(__file__).resolve().parent.parent / "server" / "google-apps-script.gs"
KLIC = "testovaci-klic-dost-dlouhy-123"

HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const [kod, vstup] = [fs.readFileSync(process.argv[2], 'utf8'), JSON.parse(fs.readFileSync(0, 'utf8'))];
const iter = (a) => { let i = 0; return {hasNext: () => i < a.length, next: () => a[i++]}; };
const slozky = {}, soubory = [], vlastnosti = {}, zaznam = {zapsano: {}};
function slozka(id, nazev) {
  const s = {id, nazev, getId: () => id, getName: () => nazev, isTrashed: () => false,
             getFilesByName: (n) => iter(soubory.filter((f) => f.slozka === id && f.nazev === n))};
  return (slozky[id] = s);
}
slozka('VASE_SLOZKA', '01_Provoz');
function list(nazev) {
  const l = {nazev, sloupcu: 26, getName: () => l.nazev, clear() {}, setFrozenRows() {}, setFrozenColumns() {},
    getMaxColumns: () => l.sloupcu, insertColumnsAfter(po, n) { l.sloupcu += n; },
    getRange(r, c, nr, nc) {
      if (r < 1 || c < 1 || nr < 1 || nc < 1) throw new Error('špatný rozsah');
      return {setValues(v) {
                if (v.length !== nr || v.some((x) => x.length !== nc)) throw new Error('hodnoty nesedí na rozsah');
                if (v.some((x) => x.some((y) => y === null || y === undefined))) throw new Error('null v hodnotách');
                zaznam.zapsano[l.nazev] = v; },
              setNumberFormat() {}, setFontWeight() {}}; },
    autoResizeColumns() {}, getColumnWidth: () => 400, setColumnWidth() {}};
  return l;
}
function tabulka(nazev) {
  const t = {id: 'T' + soubory.length, listy: [list('List 1')], locale: null};
  Object.assign(t, {getId: () => t.id, getUrl: () => 'https://docs.google.test/' + t.id,
    setSpreadsheetLocale(x) { t.locale = x; }, setSpreadsheetTimeZone() {},
    getSheetByName: (n) => t.listy.find((l) => l.nazev === n) || null,
    insertSheet(n) { const l = list(n); t.listy.push(l); return l; },
    getSheets: () => t.listy.slice(), deleteSheet(l) { t.listy = t.listy.filter((x) => x !== l); },
    setActiveSheet(l) { t.aktivni = l; }, moveActiveSheet(i) {
      t.listy = t.listy.filter((x) => x !== t.aktivni); t.listy.splice(i - 1, 0, t.aktivni); }});
  soubory.push({nazev, slozka: null, id: t.id, t, isTrashed: () => false, getMimeType: () => 'sheets',
                getId: () => t.id});
  return t;
}
const ctx = vm.createContext({
  ContentService: {MimeType: {JSON: 'json'},
                   createTextOutput: (s) => ({obsah: s, setMimeType() { return this; }})},
  MimeType: {GOOGLE_SHEETS: 'sheets'},
  LockService: {getScriptLock: () => ({waitLock() {}, releaseLock() {}})},
  PropertiesService: {getScriptProperties: () => ({getProperty: (k) => vlastnosti[k] || null,
                                                   setProperty: (k, v) => { vlastnosti[k] = v; }})},
  DriveApp: {
    getFolderById(id) { if (!slozky[id]) throw new Error('nenalezeno'); return slozky[id]; },
    getRootFolder: () => ({getFoldersByName: (n) => iter(Object.values(slozky).filter((s) => s.nazev === n))}),
    createFolder: (n) => slozka('NOVA_' + n, n),
    getFileById: (id) => { const f = soubory.find((x) => x.id === id);
                           return {moveTo(s) { f.slozka = s.getId(); }, getMimeType: () => 'sheets'}; }},
  SpreadsheetApp: {create: tabulka, openById: (id) => soubory.find((x) => x.id === id).t},
  Logger: {log() {}},
});
vm.runInContext(kod, ctx);
const vysledky = vstup.map((data) => JSON.parse(ctx.doPost({postData: {contents: JSON.stringify(data)}}).obsah));
console.log(JSON.stringify({vysledky, zapsano: zaznam.zapsano, slozky: Object.keys(slozky),
  tabulky: soubory.map((f) => ({nazev: f.nazev, slozka: f.slozka, listy: f.t.listy.map((l) => l.nazev),
                                locale: f.t.locale}))}));
"""


def spust(volani, tmp_path):
    if not shutil.which("node"):
        pytest.skip("Node není nainstalovaný")
    kod = SKRIPT.read_text().replace("const KLIC = 'SEM_VLOZTE_KLIC';", f"const KLIC = '{KLIC}';")
    (tmp_path / "skript.js").write_text(kod)
    (tmp_path / "harness.js").write_text(HARNESS)
    r = subprocess.run(["node", str(tmp_path / "harness.js"), str(tmp_path / "skript.js")],
                       input=json.dumps(volani), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_syntaxe_a_test_slozky(tmp_path):
    v = spust([{"klic": KLIC, "akce": "test", "slozka_id": "VASE_SLOZKA"},
               {"klic": KLIC, "akce": "test"},
               {"klic": "spatny", "akce": "test"},
               {"klic": KLIC, "akce": "test", "slozka_id": "NEEXISTUJE"}], tmp_path)
    assert v["vysledky"][0] == {"ok": True, "slozka": "01_Provoz"}
    assert v["vysledky"][1] == {"ok": True}
    assert v["vysledky"][2] == {"ok": False, "chyba": "špatný klíč"}
    assert v["vysledky"][3]["ok"] is False and "GOOGLE_SLOZKA" in v["vysledky"][3]["chyba"]


def test_zapis_skutecne_tabulky_do_vasi_slozky(mesic, monkeypatch, tmp_path):
    """Stejná data jako agent (fixture z test_vykon): tabulka ve vaší složce, Souhrn první, listy bytů, druhý
    zápis stejného měsíce přepíše tutéž tabulku."""
    monkeypatch.setattr(config, "GOOGLE_SLOZKA", "https://drive.google.com/drive/folders/VASE_SLOZKA")
    vykon.vytvor(mesic.smoobu, mesic.db, 2026, 11)
    data = dict(mesic.google.poslane[-1]["json"], klic=KLIC)
    v = spust([data, data], tmp_path)
    assert all(x["ok"] and x["url"].startswith("https://docs.google.test/") for x in v["vysledky"]), v["vysledky"]
    [t] = v["tabulky"]                                           # podruhé se nezaložila nová
    assert t["nazev"] == "Výkon bytů 2026-11 (listopad)" and t["slozka"] == "VASE_SLOZKA"
    assert t["listy"] == ["Souhrn", "Testbyt"] and t["locale"] == "cs_CZ"
    assert v["slozky"] == ["VASE_SLOZKA"]                        # žádná nová složka
    assert v["zapsano"]["Souhrn"][0][0].startswith("Výkon bytů")


def test_bez_slozky_zalozi_vlastni(mesic, tmp_path):
    vykon.vytvor(mesic.smoobu, mesic.db, 2026, 11)
    v = spust([dict(mesic.google.poslane[-1]["json"], klic=KLIC)], tmp_path)
    assert v["vysledky"][0]["ok"] and v["tabulky"][0]["slozka"] == "NOVA_" + vykon.SLOZKA

