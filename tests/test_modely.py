"""Modely Claude (rozhodnuto 30. 11. 2026): odpovědi hostům, překlady, chat a přehledy Claude Opus 5.5, jednoduché
zprávy hostů Claude Sonnet 5.5. Obě s výslovným effortem (EFFORT) a se záložním modelem, když požadavek odmítnou
(server-side fallback). Síť se nevolá – klient API je náhražka."""
import json
import pathlib
from types import SimpleNamespace as NS

import pytest

from agent import config, mozek

ODPOVED = {"rozhodnuti": "odpovedet", "odpoved_hostovi": "Hi!", "navrh_pro_hostitele": "", "duvod": "",
           "jazyk_hosta": "en"}


class FakeKlient:
    """Zaznamená parametry volání a pozná, jestli šlo přes beta endpoint (záložní model)."""

    def __init__(self, odpoved):
        self.volani, self.odpoved = [], odpoved
        self.beta = NS(messages=NS(create=lambda **kw: self._create(True, kw)))
        self.messages = NS(create=lambda **kw: self._create(False, kw))

    def _create(self, beta, kw):
        self.volani.append(dict(kw, _beta=beta))
        return NS(stop_reason="end_turn", content=[NS(type="text", text=json.dumps(self.odpoved))],
                  usage=NS(input_tokens=1_000_000, output_tokens=0, cache_creation_input_tokens=0,
                           cache_read_input_tokens=0, server_tool_use=None))


@pytest.fixture
def klient(monkeypatch):
    k = FakeKlient(ODPOVED)
    monkeypatch.setattr(mozek, "client", lambda: k)
    return k


def test_vychozi_modely_a_effort():
    zdroj = pathlib.Path("agent/config.py").read_text()
    assert 'os.getenv("MODEL", "claude-opus-5-5")' in zdroj
    assert 'os.getenv("MODEL_JEDNODUCHE", "claude-sonnet-5-5")' in zdroj
    assert 'os.getenv("EFFORT", "medium")' in zdroj


@pytest.mark.parametrize("model", [None, "claude-sonnet-5-5"])  # None = hlavní model (Opus 5.5)
def test_odpoved_hostovi_se_zaloznim_modelem_a_effortem(klient, model):
    mozek.rozhodni_o_zprave("pravidla", "byt", "kontext", model=model)
    [v] = klient.volani
    assert v["model"] == (model or "claude-opus-5-5")
    assert v["_beta"] and v["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in v["betas"]
    assert v["output_config"]["effort"] == "medium" and v["output_config"]["format"]["type"] == "json_schema"


def test_preklad_odpovedi_hostitele_stejnym_modelem(monkeypatch):
    k = FakeKlient({"zprava": "Hello!"})
    monkeypatch.setattr(mozek, "client", lambda: k)
    assert mozek.priprav_zpravu_hostitele("Ahoj", "en") == "Hello!"
    [v] = k.volani
    assert v["model"] == "claude-opus-5-5" and v["_beta"] and v["output_config"]["effort"] == "medium"


def test_naklady_podle_ceniku_noveho_modelu(klient, tmp_path):
    mozek.rozhodni_o_zprave("pravidla", "byt", "kontext")   # 1 milion vstupních tokenů
    zaznam = json.loads((config.DATA_DIR / "naklady.jsonl").read_text().splitlines()[-1])
    assert zaznam["usd"] == pytest.approx(4.0) and zaznam["model"] == "claude-opus-5-5"
