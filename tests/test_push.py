"""Push in Bindung: die Integration mit `melden` (PLAN.md, Abschnitt 10).

Schluessel, Abo-Pruefung, Senden und das Loeschen toter Abos testet `melden` selbst. Hier steht,
was Bindung dazu beisteuert: die Datei und der Kontakt, die Tabelle `push_abo` mit dem Schema
aus `schema.sql` und den Zeilen, die schon in Datenbanken stehen, und das Senden ueber `push`.
`webpush` ist ersetzt.
"""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import stat
from types import SimpleNamespace

import melden.senden as melden_senden
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from melden import abos as melden_abos
from melden.schluessel import KontaktFehler
from py_vapid import Vapid02
from pywebpush import WebPushException

from bindung import pfade, push

PUBLIC_URL = "https://bindung.example.org"


def b64(roh: bytes) -> str:
    return base64.urlsafe_b64encode(roh).rstrip(b"=").decode()


def browser_schluessel() -> tuple[str, str]:
    """Ein echtes Schluesselpaar, wie es ein Browser meldet: (p256dh, auth)."""
    privat = ec.generate_private_key(ec.SECP256R1())
    roh = privat.public_key().public_bytes(serialization.Encoding.X962,
                                           serialization.PublicFormat.UncompressedPoint)
    return b64(roh), b64(os.urandom(16))


ENDPUNKT = "https://push.example.org/v1/abcdef"


class Webpush:
    """Ersetzt `webpush` in `melden.senden` und merkt sich die Aufrufe."""

    def __init__(self, fehler: Exception | None = None) -> None:
        self.aufrufe: list[dict] = []
        self.fehler = fehler

    def __call__(self, **kwargs):
        self.aufrufe.append(kwargs)
        if self.fehler:
            raise self.fehler
        return SimpleNamespace(status_code=201)


def antwort(status: int) -> WebPushException:
    return WebPushException(f"Push failed: {status}", response=SimpleNamespace(status_code=status))


@pytest.fixture
def kontakt(monkeypatch) -> str:
    """Bindung hat eine oeffentliche Adresse; ohne sie gaebe es keinen Kontakt."""
    monkeypatch.delenv("BINDUNG_PUSH_KONTAKT", raising=False)
    monkeypatch.setenv("BINDUNG_PUBLIC_URL", PUBLIC_URL)
    return PUBLIC_URL


@pytest.fixture
def ersatz(monkeypatch) -> Webpush:
    ersatz = Webpush()
    monkeypatch.setattr(melden_senden, "webpush", ersatz)
    return ersatz


@pytest.fixture
def nid(con, nutzer) -> int:
    return con.execute("SELECT id FROM nutzer WHERE name = ?", (nutzer,)).fetchone()["id"]


@pytest.fixture
def abo(con, nid, kontakt):
    p256dh, auth_ = browser_schluessel()
    melden_abos.speichern(con, nid, ENDPUNKT, p256dh, auth_)
    return melden_abos.abos(con, nid)[0]


# --------------------------------------------------------------- Schluessel

def test_keys_are_made_on_first_use_in_bindungs_file(daten):
    assert daten / "vapid.json" == pfade.VAPID_PATH and not pfade.VAPID_PATH.exists()
    erster = push.schluessel()
    assert pfade.VAPID_PATH.exists()
    assert push.schluessel().oeffentlich == erster.oeffentlich      # gelesen, nicht neu erzeugt
    assert stat.S_IMODE(pfade.VAPID_PATH.stat().st_mode) == 0o600


def test_an_old_key_file_keeps_its_public_key(daten):
    """Die Datei, die Bindung vor `melden` geschrieben hat (mit `sub`): Der Browser bekommt
    denselben oeffentlichen Schluessel, also bleiben alle angemeldeten Geraete gueltig."""
    vapid = Vapid02()
    vapid.generate_keys()
    roh = vapid.public_key.public_bytes(serialization.Encoding.X962,
                                        serialization.PublicFormat.UncompressedPoint)
    alt = {"privat_pem": vapid.private_pem().decode("ascii"), "oeffentlich": b64(roh),
           "sub": "mailto:bindung@localhost"}
    pfade.VAPID_PATH.parent.mkdir(parents=True, exist_ok=True)
    pfade.VAPID_PATH.write_text(json.dumps(alt, indent=2))
    vorher = pfade.VAPID_PATH.read_bytes()

    assert push.schluessel().oeffentlich == alt["oeffentlich"]
    assert pfade.VAPID_PATH.read_bytes() == vorher                   # die Datei bleibt, wie sie ist


def test_the_key_signs_for_pywebpush(daten, kontakt, monkeypatch):
    """Die Schluessel passen wirklich zu pywebpush (curl=True sendet nichts)."""
    from pywebpush import webpush

    monkeypatch.chdir(daten.parent)   # curl=True schreibt `encrypted.data` ins Arbeitsverzeichnis
    daten.parent.mkdir(exist_ok=True)
    p256dh, auth_ = browser_schluessel()
    text = webpush({"endpoint": ENDPUNKT, "keys": {"p256dh": p256dh, "auth": auth_}}, "x",
                   vapid_private_key=Vapid02.from_pem(push.schluessel().privat_pem.encode()),
                   vapid_claims={"sub": push.kontakt_ermitteln()}, curl=True)
    assert "authorization: vapid" in text and ENDPUNKT in text


def test_an_incomplete_key_file_sends_nothing_and_is_kept(con, abo, ersatz):
    pfade.VAPID_PATH.parent.mkdir(parents=True, exist_ok=True)
    pfade.VAPID_PATH.write_text(json.dumps({"oeffentlich": "x"}))
    vorher = pfade.VAPID_PATH.read_bytes()
    assert push.senden(con, abo, {"titel": "Bindung"}) is False
    assert ersatz.aufrufe == [] and pfade.VAPID_PATH.read_bytes() == vorher


# ------------------------------------------------------------------ Kontakt

def test_the_contact_from_the_environment_wins(daten, monkeypatch):
    monkeypatch.setenv("BINDUNG_PUSH_KONTAKT", "mailto:server@example.org")
    monkeypatch.setenv("BINDUNG_PUBLIC_URL", PUBLIC_URL)
    assert push.kontakt_ermitteln() == "mailto:server@example.org"


def test_without_the_variable_the_public_address_is_the_contact(daten, monkeypatch):
    monkeypatch.delenv("BINDUNG_PUSH_KONTAKT", raising=False)
    monkeypatch.setenv("BINDUNG_PUBLIC_URL", PUBLIC_URL)
    assert push.kontakt_ermitteln() == PUBLIC_URL


@pytest.mark.parametrize("wert", ["http://localhost:8785", "http://127.0.0.1:8785", ""])
def test_a_local_address_is_never_the_contact(daten, monkeypatch, wert):
    monkeypatch.delenv("BINDUNG_PUSH_KONTAKT", raising=False)
    monkeypatch.setenv("BINDUNG_PUBLIC_URL", wert)
    with pytest.raises(KontaktFehler):
        push.kontakt_ermitteln()


def test_a_local_mailto_contact_is_refused(daten, monkeypatch):
    monkeypatch.setenv("BINDUNG_PUSH_KONTAKT", "mailto:bindung@localhost")
    with pytest.raises(KontaktFehler):
        push.kontakt_ermitteln()


def test_without_any_contact_nothing_is_sent(con, abo, ersatz, monkeypatch):
    monkeypatch.delenv("BINDUNG_PUSH_KONTAKT", raising=False)
    monkeypatch.delenv("BINDUNG_PUBLIC_URL", raising=False)
    assert push.senden(con, abo, {"titel": "Bindung"}) is False
    assert ersatz.aufrufe == []


# ------------------------------------------------------------------ Tabelle

def test_the_schema_of_a_new_database_has_push_abo(con):
    """`schema.sql` legt die Tabelle an (mit Fremdschluessel); `melden` aendert sie nicht."""
    zeile = con.execute("SELECT sql FROM sqlite_master WHERE name = 'push_abo'").fetchone()
    assert "REFERENCES nutzer (id) ON DELETE CASCADE" in zeile["sql"]


def test_an_existing_table_is_left_alone_with_its_rows(con, nid):
    """Die Tabelle aus Bindungs echtem Schema mit einem Abo: `anlegen_tabelle` aendert nichts."""
    con.execute("INSERT INTO push_abo (nutzer_id, endpunkt, schluessel_p256dh, schluessel_auth) "
                "VALUES (?, ?, 'abc', 'def')", (nid, ENDPUNKT))
    con.commit()
    schema = [tuple(z) for z in con.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = 'push_abo' ORDER BY name")]
    zeilen = [tuple(z) for z in con.execute("SELECT * FROM push_abo")]

    push.tabelle_anlegen(con)

    assert [tuple(z) for z in con.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = 'push_abo' ORDER BY name")
    ] == schema
    assert [tuple(z) for z in con.execute("SELECT * FROM push_abo")] == zeilen


def test_melden_reads_bindungs_rows_with_the_integer_owner(con, nid):
    """Zeilen, die Bindung schon geschrieben hat (Besitzer als Ganzzahl), liest `melden`."""
    con.execute("INSERT INTO push_abo (nutzer_id, endpunkt, schluessel_p256dh, schluessel_auth) "
                "VALUES (?, ?, 'abc', 'def')", (nid, ENDPUNKT))
    con.commit()
    assert [z["endpunkt"] for z in melden_abos.abos(con, nid)] == [ENDPUNKT]
    assert melden_abos.zaehlen(con, nid) == 1
    p256dh, auth_ = browser_schluessel()
    melden_abos.speichern(con, nid, ENDPUNKT + "/2", p256dh, auth_)
    # Der Text der Nummer landet in der INTEGER-Spalte als Zahl, wie die Zeilen von Bindung.
    assert con.execute("SELECT typeof(nutzer_id) FROM push_abo WHERE endpunkt = ?",
                       (ENDPUNKT + "/2",)).fetchone()[0] == "integer"


def test_a_missing_table_is_created_by_melden():
    con = sqlite3.connect(":memory:")
    push.tabelle_anlegen(con)
    assert con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'push_abo'"
                       ).fetchone()[0] == 1


# ------------------------------------------------------------------ Senden

def test_the_payload_goes_unchanged_with_bindungs_contact(con, abo, ersatz):
    nutzlast = {"titel": "Bindung", "text": "Zoe wartet", "url": "/", "tag": "tagesmeldung"}
    assert push.senden(con, abo, nutzlast) is True
    aufruf = ersatz.aufrufe[0]
    assert json.loads(aufruf["data"]) == nutzlast
    assert aufruf["vapid_claims"] == {"sub": PUBLIC_URL}
    assert aufruf["subscription_info"]["endpoint"] == ENDPUNKT


def test_a_dead_subscription_is_deleted_through_bindung(con, nid, abo, monkeypatch, kontakt):
    monkeypatch.setattr(melden_senden, "webpush", Webpush(antwort(410)))
    assert push.senden(con, abo, {"titel": "Bindung"}) is False
    assert melden_abos.zaehlen(con, nid) == 0
