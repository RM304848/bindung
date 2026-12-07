"""Hinter dem oeffentlichen Host (`BINDUNG_BASE_PATH=/bindung`): Links, Weiterleitungen,
Formulare, Statisches, Kalender und Push tragen den Pfad; die Routen bleiben gleich."""

import pytest

from bindung import basispfad
from tests.conftest import PASSWORT


@pytest.fixture
def unter_pfad(monkeypatch):
    monkeypatch.setenv("BINDUNG_BASE_PATH", "/bindung")


def test_zu_setzt_den_pfad_nur_vor_pfade(unter_pfad):
    assert basispfad.zu("/personen") == "/bindung/personen"
    assert basispfad.zu("/?karte=woche") == "/bindung/?karte=woche"
    assert basispfad.zu("https://example.test/x") == "https://example.test/x"


def test_ohne_pfad_bleibt_alles(monkeypatch):
    monkeypatch.delenv("BINDUNG_BASE_PATH", raising=False)
    assert basispfad.zu("/personen") == "/personen"


def test_ungueltiger_pfad_wird_abgelehnt(monkeypatch):
    from zugang.config import StartupError

    monkeypatch.setenv("BINDUNG_BASE_PATH", "bindung")
    with pytest.raises(StartupError):
        basispfad.basis()


def test_seite_traegt_den_pfad(unter_pfad, angemeldet):
    html = angemeldet.get("/einstellungen").text
    assert 'href="/bindung/einstellungen"' in html
    assert 'action="/bindung/gefuehl/praeferenz"' in html
    assert 'content="/bindung"' in html
    assert 'src="/bindung/gefuehl/static/gefuehl-pwa.js"' in html


def test_anmeldung_leitet_mit_pfad_um(unter_pfad, client):
    antwort = client.get("/einstellungen")
    assert antwort.status_code == 303
    assert antwort.headers["location"].startswith("/bindung/anmeldung")


def test_anmeldung_fuehrt_zurueck_mit_pfad(unter_pfad, client, nutzer):
    antwort = client.post("/anmeldung?next=/personen/3", data={"name": nutzer,
                                                              "password": PASSWORT})
    assert antwort.headers["location"] == "/bindung/personen/3"


def test_ansicht_adresse_traegt_den_pfad(unter_pfad):
    from bindung.web.ansicht import Ansicht

    assert Ansicht(person=4).url() == "/bindung/?person=4"


def test_manifest_und_kurzbefehle_tragen_den_pfad(unter_pfad, client):
    m = client.get("/manifest.webmanifest").json()
    assert m["start_url"] == m["scope"] == "/bindung/"
    assert all(s["url"].startswith("/bindung/") for s in m["shortcuts"])
    assert all(i["src"].startswith("/bindung/statisch/") for i in m["icons"])


def test_push_nachricht_traegt_pfad_und_symbol(unter_pfad):
    from bindung import tagesmeldung

    meldung = tagesmeldung.Tagesmeldung(
        titel="Heute", zaehlzeile="2 Kontakte", namenzeile="Anna", stichtagzeile="",
        url="/", wartende=2, stichtage=0)
    nutzlast = meldung.nutzlast
    assert nutzlast["url"] == "/bindung/"
    assert nutzlast["icon"] == "/bindung/statisch/symbol-192.png"
