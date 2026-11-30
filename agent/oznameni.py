"""Upozornění pro hostitele – přes Telegram (i s tlačítky), případně jen do konzole a logu."""
import json
import logging

import requests

from . import config, hodiny

log = logging.getLogger("agent")
MAX_DELKA = 4000  # Telegram povolí max. 4096 znaků na zprávu


class TelegramChyba(requests.RequestException):
    pass


def _post(metoda, data, timeout):
    """Volání Telegram API. Chyby se hlásí bez URL, aby se token bota nedostal do logu."""
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{metoda}", json=data, timeout=timeout
        )
    except requests.RequestException as e:
        raise TelegramChyba(f"Telegram {metoda}: spojení selhalo ({type(e).__name__})") from None
    if resp.status_code >= 400:
        popis = resp.json().get("description", "") if resp.content else ""
        raise TelegramChyba(f"Telegram {metoda}: {resp.status_code} {popis}")
    return resp.json().get("result")


def _api(metoda, timeout=20, **data):
    return _post(metoda, data, timeout)


def telegram_zapnuty():
    return bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)


def akce_psani():
    """Ukáže ve skupině „Conrad píše…“, než připraví odpověď."""
    try:
        _api("sendChatAction", chat_id=config.TELEGRAM_CHAT_ID, action="typing")
    except requests.RequestException:
        pass


def posli(text, tlacitka=None, odpoved_na=None, navrh_id=None):
    """Pošle zprávu hostiteli. tlacitka = [(popisek, callback_data), ...] se připojí k poslední části.
    Vrací message_id poslední odeslané části. Když Telegram nejde, uloží zprávu do fronty (doručí se v dalším cyklu,
    viz dorucit_frontu) a vrátí None – upozornění se nesmí ztratit."""
    log.info("UPOZORNĚNÍ:\n%s", text)
    if not telegram_zapnuty():
        print("\n" + "=" * 60 + "\n" + text + "\n" + "=" * 60)
        return None
    message_id = _posli_ted(text, tlacitka, odpoved_na)
    if message_id is None:
        from .databaze import Databaze
        Databaze().conn.execute(
            "INSERT INTO fronta_upozorneni (text, tlacitka, navrh_id, cas) VALUES (?, ?, ?, ?)",
            (text, json.dumps(tlacitka or [], ensure_ascii=False), navrh_id, hodiny.ted_iso())).connection.commit()
        log.warning("Telegram nejde – upozornění čeká ve frontě")
    return message_id


def dorucit_frontu(db):
    """Doručí upozornění, která se dřív nepodařilo poslat (v pořadí). Když Telegram pořád nejde, skončí a zkusí to
    v dalším cyklu. U návrhů zapíše tg_message_id, aby fungovala tlačítka."""
    for id_, text, tlacitka, navrh_id, cas in db.conn.execute(
            "SELECT id, text, tlacitka, navrh_id, cas FROM fronta_upozorneni ORDER BY id").fetchall():
        kdy = cas.replace("T", " ")[5:16] if cas else "?"
        message_id = _posli_ted(f"⏳ Zpožděné upozornění (z {kdy}):\n{text}", [tuple(t) for t in json.loads(tlacitka or "[]")])
        if message_id is None:
            return
        db.conn.execute("DELETE FROM fronta_upozorneni WHERE id = ?", (id_,))
        db.conn.commit()
        if navrh_id:
            db.uprav_navrh(navrh_id, tg_message_id=message_id)


def _posli_ted(text, tlacitka=None, odpoved_na=None):
    """Samotné odeslání do Telegramu (bez logu a fronty). Vrací message_id, nebo None při chybě."""
    casti = [text[i:i + MAX_DELKA] for i in range(0, len(text), MAX_DELKA)] or [""]
    message_id = None
    for i, cast in enumerate(casti):
        data = {"chat_id": config.TELEGRAM_CHAT_ID, "text": cast, "disable_web_page_preview": True}
        if odpoved_na and i == 0:
            data["reply_parameters"] = {"message_id": odpoved_na, "allow_sending_without_reply": True}
        if tlacitka and i == len(casti) - 1:
            data["reply_markup"] = {
                "inline_keyboard": [[{"text": p, "callback_data": c}] for p, c in tlacitka]
            }
        try:
            message_id = _api("sendMessage", **data)["message_id"]
        except requests.RequestException as e:
            log.error("Nepodařilo se poslat upozornění na Telegram: %s", e)
            print(text)
            return None
    return message_id


def posli_hned(text, odpoved_na=None):
    """Odpověď na příkaz (/status) – bez fronty: zastaralá odpověď s kódy by po výpadku Telegramu byla k ničemu.
    Vrací message_id, nebo None."""
    log.info("ODPOVĚĎ NA PŘÍKAZ (%d znaků)", len(text))
    if not telegram_zapnuty():
        print("\n" + text)
        return None
    return _posli_ted(text, odpoved_na=odpoved_na)


def smaz_zpravu(message_id):
    """Smaže zprávu ve skupině. Vrací False, jen když to má smysl zkusit znovu (Telegram teď nejde)."""
    try:
        _api("deleteMessage", chat_id=config.TELEGRAM_CHAT_ID, message_id=message_id)
        return True
    except TelegramChyba as e:
        if " 400 " in str(e) or " 403 " in str(e):  # už smazaná / starší než 48 h / bot nemá právo – nezkoušet znovu
            log.warning("Zprávu %s nejde smazat: %s", message_id, e)
            return True
        log.warning("Zprávu %s se teď nepodařilo smazat: %s", message_id, e)
        return False


def nastav_prikazy(prikazy):
    """Nabídka příkazů po napsání „/“ ve skupině: [(příkaz, popis), ...]."""
    try:
        _api("setMyCommands", commands=[{"command": c, "description": d} for c, d in prikazy],
             scope={"type": "chat", "chat_id": config.TELEGRAM_CHAT_ID})
    except requests.RequestException as e:
        log.warning("Nepodařilo se nastavit nabídku příkazů: %s", e)


def odeber_tlacitka(message_id):
    try:
        _api("editMessageReplyMarkup", chat_id=config.TELEGRAM_CHAT_ID, message_id=message_id,
             reply_markup={"inline_keyboard": []})
    except requests.RequestException as e:
        log.warning("Nepodařilo se odebrat tlačítka: %s", e)


def potvrd_kliknuti(callback_id, text=""):
    try:
        _api("answerCallbackQuery", callback_query_id=callback_id, text=text)
    except requests.RequestException as e:
        log.warning("Nepodařilo se potvrdit kliknutí: %s", e)


def nove_udalosti(offset, cekat=20):
    """Dlouhé dotazování na nové zprávy a kliknutí (čeká až `cekat` sekund)."""
    return _post("getUpdates", {"offset": offset, "timeout": cekat,
                                "allowed_updates": ["message", "callback_query"]}, cekat + 10) or []
