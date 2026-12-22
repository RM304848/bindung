"""Manifest, Symbole, Kopfzeilen, Beenden, erster Start der Mac-App (PLAN.md, Abschnitte 3, 7)."""

from __future__ import annotations

import importlib.util
import re
import struct
from pathlib import Path

import pytest
from gefuehl import tokens

from bindung import tagesmeldung
from bindung.web import basis
from bindung.web.routen import anwendung

WURZEL = Path(__file__).resolve().parent.parent
STATISCH = WURZEL / "bindung" / "web" / "statisch"


def _farben(modus: str) -> dict[str, str]:
    """Die Farben von gefuehl (`Dunkel` oder `Hell`): dort stehen sie, nicht in Bindung."""
    return tokens.MODES[modus]


def _png_kante(pfad: Path) -> tuple[int, int, int]:
    """(Breite, Hoehe, Farbart) aus dem Kopf einer PNG-Datei."""
    daten = pfad.read_bytes()
    assert daten[:8] == b"\x89PNG\r\n\x1a\n", pfad.name
    breite, hoehe, _tiefe, farbart = struct.unpack(">IIBB", daten[16:26])
    return breite, hoehe, farbart


@pytest.fixture
def app_modus(monkeypatch):
    """Als liefe der Starter: `BEENDEN` ist gesetzt, und es merkt sich, ob es gerufen wurde."""
    gerufen = []
    monkeypatch.setattr(basis, "BEENDEN", lambda: gerufen.append(True))
    return gerufen


# ------------------------------------------------------------------ Manifest

def test_the_manifest_is_open_and_valid_json(client):
    antwort = client.get("/manifest.webmanifest")   # keine Sitzung
    assert antwort.status_code == 200
    assert antwort.headers["content-type"].startswith("application/manifest+json")
    manifest = antwort.json()
    assert manifest["name"] == "Bindung" and manifest["short_name"] == "Bindung"
    assert manifest["start_url"] == "/" and manifest["scope"] == "/"
    assert manifest["display"] == "standalone" and manifest["lang"] == "de"


def test_the_manifest_colours_come_from_gefuehl(client):
    manifest = client.get("/manifest.webmanifest").json()
    assert manifest["background_color"] == _farben("Dunkel")["grund"]
    assert manifest["theme_color"] == _farben("Dunkel")["grund"]


def test_the_manifest_has_the_main_pages_as_shortcuts(client):
    kurzwege = client.get("/manifest.webmanifest").json()["shortcuts"]
    assert [(k["name"], k["url"]) for k in kurzwege] == [
        ("Personen", "/"), ("Diese Woche", "/?karte=woche"), ("Touchpoint", "/?touchpoint=1"),
        ("+ Kontakt", "/?neu=1")]


def test_every_shortcut_is_a_page_that_exists(angemeldet):
    for k in angemeldet.get("/manifest.webmanifest").json()["shortcuts"]:
        assert angemeldet.get(k["url"]).status_code == 200, k["url"]


def test_the_manifest_icons_exist_and_are_served(client):
    symbole = client.get("/manifest.webmanifest").json()["icons"]
    zwecke = {(s["sizes"], s["purpose"]) for s in symbole}
    assert ("192x192", "any") in zwecke and ("512x512", "any") in zwecke
    assert ("512x512", "maskable") in zwecke
    for symbol in symbole:
        antwort = client.get(symbol["src"])   # offen, mit Fingerabdruck
        assert antwort.status_code == 200, symbol["src"]
        assert antwort.headers["content-type"].startswith(symbol["type"])
        if symbol["type"] == "image/png":
            kante = int(symbol["sizes"].split("x")[0])
            datei = STATISCH / Path(symbol["src"].split("?")[0]).name
            assert _png_kante(datei)[:2] == (kante, kante), symbol["src"]


def test_the_icon_files_are_the_sizes_the_pages_promise():
    for name, kante in (("symbol-180.png", 180), ("symbol-192.png", 192), ("symbol-512.png", 512),
                        ("symbol-maskable-512.png", 512), ("symbol-menue.png", 44)):
        assert _png_kante(STATISCH / name)[:2] == (kante, kante), name
    # Das Menuebild braucht Durchsicht (RGBA): als Vorlage faerbt macOS es selbst ein.
    assert _png_kante(STATISCH / "symbol-menue.png")[2] == 6
    # Apple fuellt Durchsichtiges schwarz: das Symbol fuer den Home-Bildschirm ist deckend.
    daten = (STATISCH / "symbol-180.png").read_bytes()
    assert b"tRNS" not in daten


def test_the_svg_symbol_uses_the_dark_ground_and_accent_of_gefuehl():
    svg = (STATISCH / "symbol.svg").read_text(encoding="utf-8")
    assert _farben("Dunkel")["grund"] in svg and _farben("Dunkel")["akzent"] in svg
    assert "<text" not in svg


def _erzeuger():
    spec = importlib.util.spec_from_file_location(
        "erzeugen", WURZEL / "werkzeuge" / "symbole" / "erzeugen.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_the_committed_pngs_are_what_the_script_makes_from_the_svg():
    """Wer symbol.svg oder die Palette aendert, ohne das Skript zu starten, faellt hier auf."""
    erzeuger = _erzeuger()
    for name, kante, art in erzeuger.PNGS:
        assert (STATISCH / name).read_bytes() == erzeuger.app_symbol(kante, art), name


def test_the_digest_icon_is_a_file_that_is_served(angemeldet):
    assert tagesmeldung.SYMBOL == "/statisch/symbol-192.png"
    assert angemeldet.get(tagesmeldung.SYMBOL).status_code == 200


# ----------------------------------------------------------------- Kopfzeilen

def _kopf(html: str) -> str:
    return html.split("</head>")[0]


def _kopf_pruefen(html: str) -> None:
    kopf = _kopf(html)
    assert kopf, "kein <head> gefunden"
    kennung = basis.statisch_kennung
    assert (f'rel="icon" type="image/svg+xml" href="/statisch/symbol.svg?v={kennung("symbol.svg")}"'
            in kopf)
    assert (f'rel="apple-touch-icon" href="/statisch/symbol-180.png?v={kennung("symbol-180.png")}"'
            in kopf)
    assert re.search(r'href="/gefuehl/static/gefuehl\.css\?v=[0-9a-f]{8}"', kopf)
    assert f'href="/statisch/bindung.css?v={kennung("bindung.css")}"' in kopf


def test_the_login_page_carries_the_icon_and_stylesheets(client):
    _kopf_pruefen(client.get("/anmeldung").text)


def test_the_app_page_carries_the_icon_manifest_and_theme_links(angemeldet):
    html = angemeldet.get("/").text
    _kopf_pruefen(html)
    kopf = _kopf(html)
    assert 'rel="manifest" href="/manifest.webmanifest"' in kopf
    assert '<meta name="apple-mobile-web-app-capable" content="yes">' in kopf
    assert '<meta name="apple-mobile-web-app-title" content="Bindung">' in kopf
    for modus, farbe in (("Hell", "light"), ("Dunkel", "dark")):
        assert (f'<meta name="theme-color" content="{_farben(modus)["grund"]}" '
                f'media="(prefers-color-scheme: {farbe})">') in kopf


# ---------------------------------------------------------------- Lebenszeichen

def test_healthz_is_open_and_does_not_reveal_the_data_folder(client, daten):
    antwort = client.get("/healthz")
    assert antwort.status_code == 200
    korper = antwort.json()
    assert korper["app"] == "Bindung" and korper["ok"] is True
    assert korper["daten"] == anwendung.daten_kennung()
    assert str(daten) not in antwort.text and "Users" not in antwort.text


def test_the_data_fingerprint_differs_per_folder(daten, monkeypatch, tmp_path):
    erste = anwendung.daten_kennung()
    monkeypatch.setattr("bindung.pfade.DATEN", tmp_path / "anderswo")
    assert anwendung.daten_kennung() != erste


# ---------------------------------------------------------------------- Beenden

def test_quit_is_a_404_outside_the_mac_app(angemeldet):
    assert angemeldet.post("/api/beenden").status_code == 404
    assert "data-beenden" not in angemeldet.get("/").text


def test_quit_needs_a_session(client, app_modus):
    assert client.post("/api/beenden").status_code == 303
    assert app_modus == []


def test_quit_works_inside_the_mac_app_and_the_button_is_there(angemeldet, app_modus):
    assert 'data-beenden>Beenden</button>' in angemeldet.get("/").text
    antwort = angemeldet.post("/api/beenden")
    assert antwort.status_code == 200 and antwort.json() == {"ok": True}
    assert app_modus == [True]


def test_quit_refuses_a_foreign_origin(angemeldet, app_modus):
    antwort = angemeldet.post("/api/beenden", headers={"Origin": "http://boese.example"})
    assert antwort.status_code == 403
    assert app_modus == []
    gleich = angemeldet.post("/api/beenden", headers={"Origin": "http://testserver"})
    assert gleich.status_code == 200
