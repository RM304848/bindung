"""Die Zeile unter der Bindung-Kachel im Launchpad (zugang: `launchpad_line`).

Die Zahl ist die der Tagesmeldung (`tagesmeldung.wartende_anzahl`), ohne Namen. Lesen
veraendert nichts.
"""

from __future__ import annotations

import pytest
import respx
from fastapi.testclient import TestClient

from bindung import db, kontakte, konten, personen
from bindung.web.server import bauen

from .fake_pocket_id import FakePocketId
from .test_web_zugang import POCKET

KEY = "k" * 40
URL = "https://bindung.example.test"


@pytest.fixture
def pocket(daten):
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as router:
        yield FakePocketId(router)


def _client(env: dict) -> TestClient:
    return TestClient(bauen(konten.neu(env=env)), base_url=URL, follow_redirects=False)


def _nutzer(z, name: str, sub: str) -> int:
    """Ein Nutzer in zugang, verknuepft mit einem Pocket-ID-Konto, und seine Zeile in Bindung."""
    uid = z.users.create(name, None, ("user",))
    z.users.link_external_id(uid, sub)
    con = db.verbinden()
    nid = con.execute("INSERT INTO nutzer (name, zugang_id, kalender_token) VALUES (?, ?, ?)",
                      (name, uid, f"token-{sub}")).lastrowid
    con.commit()
    return nid


def _ueberfaellig(con, nid: int, name: str) -> None:
    """Eine Person, deren letzter Touchpoint lange her ist: sie wartet."""
    pid = personen.anlegen(con, nid, name)
    kontakte.eintragen(con, nid, pid, datum="2025-01-02", art="anruf")


@pytest.fixture
def zeile(pocket):
    """Die Zeile fuer eine Person mit dem Pocket-ID-Konto `sub`, mit Bindung ueber ein Launchpad."""
    def abfragen(client: TestClient, sub: str, schluessel: str | None = KEY):
        kopf = {"X-Person": sub}
        if schluessel is not None:
            kopf["Authorization"] = f"Bearer {schluessel}"
        return client.get("/launchpad/zeile", headers=kopf)
    return abfragen


def test_die_zeile_zaehlt_die_wartenden_je_person(pocket, zeile):
    z = konten.neu(env={**POCKET, "LAUNCHPAD_KEY": KEY})
    anna = _nutzer(z, "Anna", "sub-anna")
    ben = _nutzer(z, "Ben", "sub-ben")
    con = db.verbinden()
    _ueberfaellig(con, anna, "Cem Probe")
    _ueberfaellig(con, anna, "Dora Test")
    _ueberfaellig(con, ben, "Eva Muster")
    c = TestClient(bauen(z), base_url=URL, follow_redirects=False)
    assert zeile(c, "sub-anna").json() == {"zeile": "2 Personen sind dran"}
    assert zeile(c, "sub-ben").json() == {"zeile": "1 Person ist dran"}
    assert "Cem" not in zeile(c, "sub-ben").text   # keine Namen, und nie die Zahl des anderen


def test_nichts_zu_tun_ist_keine_zeile(pocket, zeile):
    z = konten.neu(env={**POCKET, "LAUNCHPAD_KEY": KEY})
    _nutzer(z, "Anna", "sub-anna")
    c = TestClient(bauen(z), base_url=URL, follow_redirects=False)
    assert zeile(c, "sub-anna").json() == {"zeile": None}


def test_unbekannte_person_ist_keine_zeile(pocket, zeile):
    z = konten.neu(env={**POCKET, "LAUNCHPAD_KEY": KEY})
    c = TestClient(bauen(z), base_url=URL, follow_redirects=False)
    antwort = zeile(c, "sub-niemand")
    assert antwort.status_code == 200 and antwort.json() == {"zeile": None}
    assert zeile(c, "").json() == {"zeile": None}


def test_falscher_oder_fehlender_schluessel_ist_401(pocket, zeile):
    z = konten.neu(env={**POCKET, "LAUNCHPAD_KEY": KEY})
    anna = _nutzer(z, "Anna", "sub-anna")
    _ueberfaellig(db.verbinden(), anna, "Cem Probe")
    c = TestClient(bauen(z), base_url=URL, follow_redirects=False)
    assert zeile(c, "sub-anna", schluessel="f" * 40).status_code == 401
    assert zeile(c, "sub-anna", schluessel=None).status_code == 401
    assert zeile(c, "sub-anna", schluessel=None).text == ""


def test_ohne_launchpad_key_gibt_es_keine_route(pocket, zeile):
    c = TestClient(bauen(konten.neu(env=POCKET)), base_url=URL, follow_redirects=False)
    assert zeile(c, "sub-anna").status_code == 404


def test_nur_der_pfad_der_zeile_ist_am_login_vorbei(pocket, zeile):
    z = konten.neu(env={**POCKET, "LAUNCHPAD_KEY": KEY})
    c = TestClient(bauen(z), base_url=URL, follow_redirects=False)
    assert c.get("/launchpad/zeile/mehr").status_code == 303
    assert c.get("/").status_code == 303


def test_lesen_veraendert_nichts(pocket, zeile):
    z = konten.neu(env={**POCKET, "LAUNCHPAD_KEY": KEY})
    anna = _nutzer(z, "Anna", "sub-anna")
    _ueberfaellig(db.verbinden(), anna, "Cem Probe")
    con = db.verbinden()
    vorher = [tuple(r) for r in con.execute("SELECT * FROM kontakt ORDER BY id")]
    c = TestClient(bauen(z), base_url=URL, follow_redirects=False)
    zeile(c, "sub-anna")
    zeile(c, "sub-anna")
    assert [tuple(r) for r in db.verbinden().execute("SELECT * FROM kontakt ORDER BY id")] == vorher
