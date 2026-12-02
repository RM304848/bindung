"""Bindung in den drei Anmeldearten: kein Login, eigene Passwoerter, Pocket ID."""

from __future__ import annotations

import pytest
import respx
from fastapi.testclient import TestClient

from bindung import db, konten
from bindung.web.server import bauen

from .conftest import PASSWORT
from .fake_pocket_id import CLIENT_ID, ISSUER, FakePocketId

POCKET = {
    "BINDUNG_LOGIN": "pocket-id",
    "BINDUNG_OIDC_ISSUER": ISSUER,
    "BINDUNG_OIDC_CLIENT_ID": CLIENT_ID,
    "BINDUNG_OIDC_CLIENT_SECRET": "geheim",
    "BINDUNG_PUBLIC_URL": "https://bindung.example.test",
}


def test_ohne_gewaehlten_modus_fuehrt_alles_zum_startbildschirm(daten):
    with TestClient(bauen(), follow_redirects=False) as c:
        r = c.get("/")
        assert r.status_code == 303 and r.headers["location"].startswith("/einrichten")
        seite = c.get("/einrichten").text
        assert "Willkommen" in seite and "Pocket" not in seite


def test_kein_login_oeffnet_direkt_und_legt_die_zeile_an(daten):
    with TestClient(bauen(), follow_redirects=False) as c:
        c.post("/einrichten", data={"mode": "none"})
        assert c.get("/").status_code == 200
        assert c.get("/einstellungen").status_code == 200
    con = db.verbinden()
    assert con.execute("SELECT COUNT(*) FROM nutzer").fetchone()[0] == 1


def test_eigene_passwoerter_ueber_den_startbildschirm(daten):
    with TestClient(bauen(), follow_redirects=False) as c:
        c.post("/einrichten", data={"mode": "local", "name": "Anna", "password": PASSWORT})
        assert c.get("/").status_code == 303                       # noch nicht angemeldet
        assert c.post("/anmeldung", data={"name": "Anna", "password": PASSWORT}
                      ).status_code == 303
        assert c.get("/").status_code == 200
        c.post("/abmelden")
        assert c.get("/").status_code == 303


def test_ohne_login_verweigert_der_server_ein_offenes_netz(daten):
    from typer.testing import CliRunner

    from bindung import cli

    ergebnis = CliRunner().invoke(cli.app, ["serve", "--host", "0.0.0.0"])
    assert ergebnis.exit_code == 1
    assert "127.0.0.1" in ergebnis.output


@pytest.fixture
def pocket(daten):
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as router:
        fake = FakePocketId(router)
        yield fake


def _pocket_client(daten):
    z = konten.neu(env=POCKET)
    return TestClient(bauen(z), base_url="https://bindung.example.test", follow_redirects=False)


def test_pocket_id_neue_person_bekommt_ein_eigenes_leeres_bindung(pocket):
    c = _pocket_client(None)
    assert pocket.finish(c, pocket.start(c)).status_code == 303
    assert c.get("/").status_code == 200
    con = db.verbinden()
    zeilen = con.execute("SELECT name, zugang_id FROM nutzer").fetchall()
    assert [z["name"] for z in zeilen] == ["anna"] and zeilen[0]["zugang_id"]


def test_pocket_id_ohne_gruppe_kein_zugang(pocket):
    pocket.claims = {"groups": []}
    c = _pocket_client(None)
    assert pocket.finish(c, pocket.start(c)).status_code == 403
    assert c.get("/").status_code == 303


def test_pocket_id_nur_admin_ohne_user_sieht_keine_daten(pocket):
    pocket.claims = {"groups": ["app-bindung-admin"]}
    c = _pocket_client(None)
    pocket.finish(c, pocket.start(c))
    assert c.get("/").status_code == 403


def test_pocket_id_zeigt_keinen_startbildschirm(pocket):
    c = _pocket_client(None)
    assert c.get("/einrichten").status_code == 404


def test_pocket_id_verknuepfter_nutzer_behaelt_seine_daten(pocket, con):
    from bindung import personen

    nid = konten.anlegen(con, "Anna", PASSWORT)
    personen.anlegen(con, nid, "Annas Bekannte")
    z = konten.neu(env=POCKET)
    benutzer = {u.name: u for u in z.users.list()}["Anna"]
    z.users.link_external_id(benutzer.id, "sub-anna")
    c = TestClient(bauen(z), base_url="https://bindung.example.test", follow_redirects=False)
    pocket.finish(c, pocket.start(c))
    assert "Annas Bekannte" in c.get("/").text
