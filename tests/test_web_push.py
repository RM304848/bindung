"""Push im Web: Anmeldung ueber melden, Service Worker, Hinweis, Test (PLAN.md, Abschnitt 10).

Die Uhr steht auf Mittwoch, 11. November 2026. `webpush` ist ersetzt. Die Wege und die Pruefung
der Abos kommen von `melden`; hier steht, dass Bindung sie richtig anschliesst.
"""

from __future__ import annotations

import datetime as dt
import json
import re

import pytest
from melden import abos as melden_abos
from melden import sw_push_text

from bindung import kontakte, konten, personen, tagesmeldung

from .conftest import PASSWORT
from .test_push import ENDPUNKT, Webpush, antwort, browser_schluessel

JETZT = dt.datetime(2026, 11, 11, 12, 0, tzinfo=dt.UTC)
HEUTE = dt.date(2026, 11, 11)
HX = {"HX-Request": "true"}
PUBLIC_URL = "https://bindung.example.org"


@pytest.fixture(autouse=True)
def uhr(monkeypatch):
    monkeypatch.setattr(personen, "_jetzt", lambda: JETZT)


@pytest.fixture(autouse=True)
def kontakt(monkeypatch):
    """Der Kontakt kommt aus BINDUNG_PUSH_KONTAKT. Nicht BINDUNG_PUBLIC_URL: die setzt zugang auf
    `Secure` fuer das Cookie der Anmeldung, und der Testclient (http) schickte es dann nicht mit."""
    monkeypatch.delenv("BINDUNG_PUBLIC_URL", raising=False)
    monkeypatch.setenv("BINDUNG_PUSH_KONTAKT", PUBLIC_URL)


@pytest.fixture
def nid(con, nutzer) -> int:
    return con.execute("SELECT id FROM nutzer WHERE name = ?", (nutzer,)).fetchone()["id"]


@pytest.fixture
def ersatz(monkeypatch) -> Webpush:
    import melden.senden as melden_senden

    ersatz = Webpush()
    monkeypatch.setattr(melden_senden, "webpush", ersatz)
    return ersatz


def abo_koerper(endpunkt: str = ENDPUNKT) -> dict:
    p256dh, auth_ = browser_schluessel()
    return {"endpoint": endpunkt, "expirationTime": None, "keys": {"p256dh": p256dh,
                                                                  "auth": auth_}}


def wartende(con, nid: int, name: str = "Anna Beispiel") -> int:
    pid = personen.anlegen(con, nid, name)
    kontakte.eintragen(con, nid, pid, datum=HEUTE - dt.timedelta(days=80), art="anruf")
    return pid


def abo_anlegen(con, nid: int, endpunkt: str = ENDPUNKT) -> None:
    koerper = abo_koerper(endpunkt)
    melden_abos.speichern(con, nid, endpunkt, koerper["keys"]["p256dh"],
                          koerper["keys"]["auth"])


# ------------------------------------------------------------------ Anmeldung

@pytest.mark.parametrize("methode, pfad", [
    ("get", "/push/schluessel"), ("post", "/push/abo"), ("delete", "/push/abo"),
    ("post", "/push/test"), ("post", "/hinweis/weggeklickt"), ("get", "/einstellungen")])
def test_everything_but_the_worker_needs_login(client, methode, pfad):
    antwort_ = getattr(client, methode)(pfad)
    assert antwort_.status_code == 303 and antwort_.headers["location"].startswith("/anmeldung")


def test_the_public_key_is_served(angemeldet):
    from bindung import push

    antwort_ = angemeldet.get("/push/schluessel")
    assert antwort_.status_code == 200
    assert antwort_.json() == {"schluessel": push.schluessel().oeffentlich}
    assert "no-store" in antwort_.headers["cache-control"]


def test_subscribing_stores_the_subscription_once(angemeldet, con, nid):
    koerper = abo_koerper()
    for _ in range(2):
        assert angemeldet.post("/push/abo", json=koerper).status_code == 204
    zeilen = melden_abos.abos(con, nid)
    assert len(zeilen) == 1 and zeilen[0]["endpunkt"] == ENDPUNKT
    assert zeilen[0]["schluessel_auth"] == koerper["keys"]["auth"]


def test_unsubscribing_removes_it_and_is_idempotent(angemeldet, con, nid):
    angemeldet.post("/push/abo", json=abo_koerper())
    for _ in range(2):
        assert angemeldet.request("DELETE", "/push/abo", json={"endpoint": ENDPUNKT}
                                  ).status_code == 204
    assert melden_abos.zaehlen(con, nid) == 0


@pytest.mark.parametrize("koerper", [
    {}, {"endpoint": ENDPUNKT}, {"endpoint": ENDPUNKT, "keys": "nein"},
    {"endpoint": "http://push.example.org/x", "keys": {"p256dh": "abc", "auth": "abc"}},
    {"endpoint": "https://127.0.0.1/x", "keys": {"p256dh": "abc", "auth": "abc"}},
    {"endpoint": ENDPUNKT, "keys": {"p256dh": "a b", "auth": "abc"}}, [], "text"])
def test_a_bad_subscription_is_refused_with_a_reason(angemeldet, con, nid, koerper):
    antwort_ = angemeldet.post("/push/abo", json=koerper)
    assert antwort_.status_code == 422 and antwort_.json()["fehler"]
    assert melden_abos.zaehlen(con, nid) == 0


def test_a_body_that_is_not_json_is_refused(angemeldet):
    antwort_ = angemeldet.post("/push/abo", content=b"kein json",
                               headers={"Content-Type": "application/json"})
    assert antwort_.status_code == 422
    assert angemeldet.request("DELETE", "/push/abo", content=b"{").status_code == 422


def test_a_write_from_a_foreign_origin_is_refused(angemeldet, con, nid):
    """Die schreibenden Wege von melden hinter Bindungs Ursprungspruefung."""
    fremd = {"Origin": "https://fremd.example.org"}
    assert angemeldet.post("/push/abo", json=abo_koerper(), headers=fremd).status_code == 403
    assert angemeldet.post("/push/test", headers=fremd).status_code == 403
    assert melden_abos.zaehlen(con, nid) == 0


def test_one_user_neither_removes_nor_sees_the_others_browsers(angemeldet, con, nid):
    anderer = konten.anlegen(con, "Anderer", PASSWORT)
    abo_anlegen(con, anderer, "https://push.example.org/anderer")
    abo_anlegen(con, nid)
    # Fremden Endpunkt abmelden: 204 (wie jeder unbekannte), aber nichts passiert.
    angemeldet.request("DELETE", "/push/abo",
                       json={"endpoint": "https://push.example.org/anderer"})
    assert melden_abos.zaehlen(con, anderer) == 1 and melden_abos.zaehlen(con, nid) == 1


# ------------------------------------------------------------ Service Worker

def test_the_worker_is_served_from_the_root_without_cache(client):
    antwort_ = client.get("/sw.js")    # ohne Anmeldung
    assert antwort_.status_code == 200
    assert antwort_.headers["content-type"].startswith("text/javascript")
    assert antwort_.headers["cache-control"] == "no-cache"
    assert antwort_.headers["service-worker-allowed"] == "/"
    assert 'addEventListener("push"' in antwort_.text
    assert 'addEventListener("notificationclick"' in antwort_.text


def test_the_worker_appends_melden_s_push_part_to_gefuehls_worker(client):
    text = client.get("/sw.js").text
    assert sw_push_text() in text
    assert text.index("KONFIG") < text.index(sw_push_text())   # erst gefuehl, dann der Push-Teil


def test_the_worker_caches_only_public_pages_and_the_offline_page(client):
    """Kein Offline-Betrieb: im Cache liegen nur die Seite "nicht erreichbar" und das
    Stylesheet (aus gefuehls Vorlage), und der Worker faengt nur Seitenaufrufe ab."""
    text = client.get("/sw.js").text
    assert re.findall(r"\.add(?:All)?\(([^)]*)\)", text) == ["KONFIG.pages"]
    konfig = json.loads(re.search(r"var KONFIG = (\{.*?\});", text).group(1))
    assert konfig["offline"] == "/gefuehl/offline"
    assert konfig["pages"][0] == "/gefuehl/offline"
    assert all(p.startswith("/gefuehl/") for p in konfig["pages"])
    assert 'if (ereignis.request.mode !== "navigate") { return; }' in text
    assert "caches.put" not in text and ".put(" not in text
    offline = client.get("/gefuehl/offline")    # ohne Anmeldung, ohne Daten
    assert offline.status_code == 200
    assert client.get(konfig["pages"][1]).status_code == 200


def test_the_script_of_melden_is_served_and_asks_only_after_a_click(client):
    """Die Erlaubnis fragt melden nur im Zug eines Klicks auf „an“ (anschalten); nie beim Laden."""
    skript = client.get("/statisch/melden/melden.js")
    assert skript.status_code == 200
    text = skript.text
    assert text.count("requestPermission()") == 1
    assert text.index("function anschalten(") < text.index("requestPermission()") < \
        text.index("function abschalten(")


# --------------------------------------------------------------------- Hinweis

def test_the_hinweis_shows_the_digest_above_the_app_as_a_melden_block(angemeldet, con, nid):
    wartende(con, nid)
    seite = angemeldet.get("/").text
    assert 'id="hinweis"' in seite and "1 Person wartet" in seite and "Anna Beispiel" in seite
    liste = seite.index('id="liste"')          # oben in der Liste, nicht ueber der ganzen App
    assert liste < seite.index('id="hinweis"') < seite.index('id="karten"')
    assert 'data-melden data-praefix="/push"' in seite
    assert 'data-melden-an' in seite and 'data-melden-aus' in seite
    assert 'style="' not in seite[seite.index('id="hinweis"'):seite.index('id="karten"')]
    assert "Benachrichtigungen erlauben" in seite and "Heute ausblenden" in seite
    assert "Dock" in seite                              # der Satz fuer Safari
    assert '<script src="/statisch/melden/melden.js?v=' in seite


def test_no_hinweis_when_there_is_nothing_to_say(angemeldet, con, nid):
    personen.anlegen(con, nid, "Anna Beispiel")
    assert 'id="hinweis"' not in angemeldet.get("/").text


def test_dismissing_hides_it_for_today_only(angemeldet, con, nid, monkeypatch):
    wartende(con, nid)
    assert angemeldet.post("/hinweis/weggeklickt", headers=HX).text == ""
    assert tagesmeldung.hinweis_weggeklickt(con, nid, HEUTE)
    assert 'id="hinweis"' not in angemeldet.get("/").text
    monkeypatch.setattr(personen, "_jetzt", lambda: JETZT + dt.timedelta(days=1))
    assert 'id="hinweis"' in angemeldet.get("/").text


def test_dismissing_without_script_goes_back_to_the_start(angemeldet, con, nid):
    wartende(con, nid)
    antwort_ = angemeldet.post("/hinweis/weggeklickt")
    assert antwort_.status_code == 303 and antwort_.headers["location"] == "/"


def test_dismissal_belongs_to_the_user(angemeldet, con, nid):
    anderer = konten.anlegen(con, "Anderer", PASSWORT)
    angemeldet.post("/hinweis/weggeklickt", headers=HX)
    assert not tagesmeldung.hinweis_weggeklickt(con, anderer, HEUTE)


def test_with_a_subscription_the_hinweis_is_hidden_by_css_once_melden_knows_it(angemeldet, con,
                                                                              nid):
    """Der Server weiss nicht, ob DIESER Browser ein Abo hat; das sagt melden.js. Hat er
    eines, blendet die Regel in bindung.css den Platz des Hinweises aus (der unsichtbare
    Knopf data-melden-aus wird dann sichtbar, nicht die Meldung)."""
    wartende(con, nid)
    abo_anlegen(con, nid)
    seite = angemeldet.get("/").text
    assert 'id="hinweis"' in seite          # der Server rendert ihn; das CSS entscheidet
    css = angemeldet.get("/statisch/bindung.css").text
    assert '.hinweisplatz:has([data-melden-aus]:not([style*="none"])) { display: none; }' in css


def test_the_hinweis_is_not_part_of_list_answers(angemeldet, con, nid):
    wartende(con, nid)
    assert 'id="hinweis"' not in angemeldet.get("/liste?karte=aufmerksamkeit", headers=HX).text


# ------------------------------------------------------------- Einstellungen

def test_the_settings_block_is_melden_s_with_bindungs_texts(angemeldet):
    seite = angemeldet.get("/einstellungen").text
    assert 'id="einstellung-benachrichtigungen"' in seite
    assert 'id="melden"' in seite and 'data-praefix="/push"' in seite
    assert "In diesem Browser aktivieren" in seite and "Deaktivieren" in seite
    assert "Testmeldung senden" in seite and "Dock" in seite
    assert "Zur eingestellten Uhrzeit schickt Bindung die Tagesmeldung" in seite
    assert '<script src="/statisch/melden/melden.js?v=' in seite


def test_the_settings_script_is_loaded_once(angemeldet):
    assert angemeldet.get("/einstellungen").text.count("/statisch/melden/melden.js") == 1


# ----------------------------------------------------------------- Testmeldung

def test_the_test_message_goes_to_every_browser_and_answers_in_json(angemeldet, con, nid, ersatz):
    abo_anlegen(con, nid)
    abo_anlegen(con, nid, "https://push.example.org/zweites")
    antwort_ = angemeldet.post("/push/test")
    assert antwort_.status_code == 200 and antwort_.json() == {"abos": 2, "gesendet": 2}
    assert len(ersatz.aufrufe) == 2
    nutzlast = json.loads(ersatz.aufrufe[0]["data"])
    assert nutzlast["titel"] == "Bindung" and nutzlast["tag"] == "tagesmeldung"
    assert nutzlast["text"].startswith("Testmeldung")


def test_the_test_message_goes_only_to_the_own_browsers(angemeldet, con, nid, ersatz):
    anderer = konten.anlegen(con, "Anderer", PASSWORT)
    abo_anlegen(con, anderer, "https://push.example.org/anderer")
    abo_anlegen(con, nid)
    angemeldet.post("/push/test")
    assert [a["subscription_info"]["endpoint"] for a in ersatz.aufrufe] == [ENDPUNKT]


def test_without_browsers_the_test_sends_nothing(angemeldet, ersatz):
    assert angemeldet.post("/push/test").json() == {"abos": 0, "gesendet": 0}
    assert ersatz.aufrufe == []


def test_a_failed_test_counts_the_browsers_that_took_it_and_drops_the_dead(angemeldet, con, nid,
                                                                          monkeypatch):
    import melden.senden as melden_senden

    abo_anlegen(con, nid)
    abo_anlegen(con, nid, "https://push.example.org/tot")

    def webpush(**kwargs):
        if kwargs["subscription_info"]["endpoint"].endswith("/tot"):
            raise antwort(410)

    monkeypatch.setattr(melden_senden, "webpush", webpush)
    assert angemeldet.post("/push/test").json() == {"abos": 2, "gesendet": 1}
    assert melden_abos.zaehlen(con, nid) == 1


def test_without_a_contact_the_test_says_why(angemeldet, con, nid, ersatz, monkeypatch):
    monkeypatch.delenv("BINDUNG_PUSH_KONTAKT", raising=False)
    abo_anlegen(con, nid)
    antwort_ = angemeldet.post("/push/test")
    assert antwort_.status_code == 503 and "Kontakt" in antwort_.json()["fehler"]
    assert ersatz.aufrufe == []
