"""Was alle Seiten brauchen: Vorlagen, Verbindung, angemeldeter Nutzer.

Hier haengt nichts an der App: dieses Modul kennt weder `app` noch einen
Router, damit die Richtung der Abhaengigkeiten eindeutig bleibt
(`server.py` -> `routen/*` -> `basis.py`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from collections.abc import Callable
from functools import cache
from pathlib import Path

from fastapi import HTTPException, Request
from gefuehl import Gefuehl, Section, Texte
from jinja2 import FileSystemLoader
from melden import STATISCH as MELDEN_STATISCH
from melden import VORLAGEN as MELDEN_VORLAGEN
from melden.texte import mit as melden_texte_mit

from bindung import angehoerige, basispfad, faelligkeit, stichtage

PAKET = Path(__file__).resolve().parent
VORLAGEN = PAKET / "vorlagen"
STATISCH = PAKET / "statisch"

TEXTE = {"de": json.loads((PAKET / "texte" / "de.json").read_text(encoding="utf-8"))}


@cache
def _fingerabdruck(pfad: Path) -> str:
    """Ein kurzer Fingerabdruck des Inhalts einer Datei; je Prozess einmal gelesen."""
    return hashlib.sha256(pfad.read_bytes()).hexdigest()[:10]


def statisch_kennung(name: str) -> str:
    """Der Fingerabdruck einer Datei aus `statisch/`.

    Er haengt als `?v=` an der Adresse: aendert sich die Datei mit einem Update,
    aendert sich die Adresse, und kein Browser zeigt ein altes Stylesheet oder
    Skript aus seinem Cache. Je Prozess einmal gelesen; `serve --reload`
    startet den Prozess neu.
    """
    return _fingerabdruck(STATISCH / name)


def statisch(name: str) -> str:
    """Die Adresse einer statischen Datei mit Fingerabdruck, fuer die Vorlagen."""
    return f"/statisch/{name}?v={statisch_kennung(name)}"


def melden_skript() -> str:
    """Das Skript der Bibliothek `melden` (Anmelden im Browser), mit Fingerabdruck.

    Es liegt im Paket `melden` und wird unter `/statisch/melden/` ausgeliefert (siehe `server.py`).
    """
    return f"/statisch/melden/melden.js?v={_fingerabdruck(MELDEN_STATISCH / 'melden.js')}"


def _melden_texte() -> dict[str, str]:
    """Die Texte des Blocks in Bindungs Wortlaut: `bindung.melden.<name>` aus `de.json`."""
    eigene = {}
    for schluessel, wert in TEXTE["de"].items():
        if schluessel.startswith("bindung.melden."):
            eigene[schluessel.removeprefix("bindung.melden.")] = wert
    return melden_texte_mit(eigene)


#: Gesetzt vom Starter der Mac-App (`bindung/starter.py`): beendet den Server. Nur dann
#: gibt es den Knopf "Beenden" und `POST /api/beenden`; unter `bindung serve` bleibt es `None`.
BEENDEN: Callable[[], None] | None = None

#: Die Hauptbereiche: Tab-Leiste auf dem Telefon, Seitenleiste am Computer, und dieselben
#: Seiten als `shortcuts` des Manifests (Launchpad, langes Druecken des Symbols).
BEREICHE = (
    ("personen", "/", "liste"),
    ("woche", "/?karte=woche", "heute"),
    ("touchpoint", "/?touchpoint=1", "plus"),
    ("kontakt", "/?neu=1", "konto"),   # gefuehls Symbol "konto" ist die Person
)


def bereich_text(schluessel: str) -> str:
    return TEXTE["de"][f"bindung.abschnitt.{schluessel}"]


def _tauschen(env) -> None:
    """Bindungs Namen fuer die Vorlagen: Filter und Funktionen neben denen von gefuehl."""
    env.globals["statisch"] = statisch
    env.globals["app_modus"] = lambda: BEENDEN is not None
    env.filters["erste_zeile"] = _erste_zeile
    env.filters["telefonnummer"] = _telefonnummer
    env.filters["datum_de"] = _datum_de
    env.filters["vor_datum"] = _vor_datum
    env.filters["zustand_text"] = faelligkeit.zustand_text
    env.filters["zustand_wort"] = faelligkeit.zustand_wort
    env.filters["rolle_wort"] = angehoerige.rolle_wort
    env.filters["stichtag_de"] = stichtage.text_de


def _erste_zeile(text: str | None) -> str:
    """Die erste nicht leere Zeile eines Freitexts."""
    for zeile in (text or "").splitlines():
        if zeile.strip():
            return zeile.strip()
    return ""


def _telefonnummer(text: str | None) -> str:
    """Eine Nummer fuer `tel:`: Ziffern und ein fuehrendes Plus, sonst nichts."""
    return re.sub(r"(?!^\+)\D", "", (text or "").strip())


def _tag(wert: str | dt.date) -> dt.date:
    return wert if isinstance(wert, dt.date) else dt.date.fromisoformat(wert)


def _datum_de(wert: str | dt.date | None) -> str:
    """Ein ISO-Tag als 24.09.2026."""
    return _tag(wert).strftime("%d.%m.%Y") if wert else ""


def _vor_datum(wert: str | dt.date, heute: dt.date) -> str:
    """„vor 3 Wochen“ fuer ein Datum, von `heute` aus gesehen."""
    return faelligkeit.vor_text((heute - _tag(wert)).days)




def gefuehl_fuer(hosted: bool) -> Gefuehl:
    """Die Shell fuer den aktuellen Basispfad (`BINDUNG_BASE_PATH`), je eine je Kombination."""
    return _gefuehl(hosted, basispfad.basis())


@cache
def _gefuehl(hosted: bool, base: str) -> Gefuehl:
    """Die Verbindung zu gefuehl: Shell, Bausteine, Manifest. `hosted` ist wahr hinter Pocket ID.

    Zwei Faelle gibt es (auf dem Heimserver und auf dem eigenen Computer), je einen Mal gebaut.
    Die Wahl von Dunkel, Hell oder System liegt in gefuehls Cookie, nicht in Bindungs Datenbank.
    """
    g = Gefuehl(
        app="bindung", name="Bindung", hosted=hosted, base=base,
        sections=[Section(k, bereich_text(k), url, symbol) for k, url, symbol in BEREICHE],
        icons=[
            {"src": statisch("symbol-192.png"), "sizes": "192x192", "type": "image/png",
             "purpose": "any"},
            {"src": statisch("symbol-512.png"), "sizes": "512x512", "type": "image/png",
             "purpose": "any"},
            {"src": statisch("symbol-maskable-512.png"), "sizes": "512x512",
             "type": "image/png", "purpose": "maskable"},
            {"src": statisch("symbol.svg"), "sizes": "any", "type": "image/svg+xml",
             "purpose": "any"},
        ],
        shortcuts=[{"name": bereich_text(k), "url": url} for k, url, _ in BEREICHE],
        description="Den Kontakt zu den Menschen halten, die einem wichtig sind.",
        templates_dir=VORLAGEN, texte=TEXTE)
    _tauschen(g.env)
    g.env.loader.loaders.append(FileSystemLoader(str(MELDEN_VORLAGEN)))   # melden_block.html
    g.env.globals["melden_skript"] = lambda: basispfad.zu(melden_skript())
    g.env.globals["melden_texte"] = _melden_texte()
    g.env.globals["statisch"] = lambda name: basispfad.zu(statisch(name))
    g.env.globals["gf_css"] = g.css_url   # die Seiten vor der Anmeldung binden es selbst ein
    return g


#: Vorlagen fuer Teile (HTMX-Antworten) und fuer die Seiten vor der Anmeldung: sie brauchen
#: Bindungs Filter, aber nicht die Shell.
TEMPLATES = gefuehl_fuer(False).templates


def gefuehl(request: Request) -> Gefuehl:
    return request.app.state.gefuehl


#: Pfade, die ohne Sitzung erreichbar sind.
#: `/gefuehl/static/` ist das Stylesheet des Designs, `/gefuehl/offline` die Seite
#: "nicht erreichbar".
#: `/sw.js` ist der Service Worker: eine Skriptdatei ohne Daten, die der Browser auch dann
#: abrufen muss, wenn gerade keine Sitzung im Spiel ist.
#: `/manifest.webmanifest` holt der Browser ohne Cookies ab (kein `use-credentials`), und
#: `/healthz` fragt der Starter der Mac-App, ob schon eine Bindung antwortet. Keines enthaelt Daten.
#: Die Seiten von zugang (`/einrichten`, `/anmeldung`, `/abmelden`, `/auth/*`) regelt zugang selbst.
OFFENE_PFADE = ("/anmeldung", "/sw.js", "/manifest.webmanifest", "/healthz", "/einrichten",
                "/abmelden", "/auth/login", "/auth/callback", "/gefuehl/offline",
                # Die Zeile fuers Launchpad: prueft ihren Schluessel selbst (zugang), sonst nichts.
                "/launchpad/zeile")
OFFENE_PRAEFIXE = ("/statisch/", "/gefuehl/static/")
#: Die Kalenderadresse (`/kalender/<geheimnis>.ics`) traegt ihr Geheimnis in der URL und
#: ist offen. `/kalender/herunterladen` (ohne `.ics`) bleibt hinter der Anmeldung.
KALENDER_PRAEFIX, KALENDER_ENDUNG = "/kalender/", ".ics"


def ist_offen(pfad: str) -> bool:
    """Darf dieser Pfad ohne Anmeldung aufgerufen werden?"""
    return (pfad in OFFENE_PFADE or pfad.startswith(OFFENE_PRAEFIXE)
            or (pfad.startswith(KALENDER_PRAEFIX) and pfad.endswith(KALENDER_ENDUNG)))


_HOST = re.compile(r"^[A-Za-z0-9.\-]+(:\d{1,5})?$|^\[[0-9A-Fa-f:]+\](:\d{1,5})?$")


def _kopf(request: Request, name: str) -> str:
    """Der erste Wert einer Kopfzeile (Proxys haengen weitere mit Komma an)."""
    return request.headers.get(name, "").split(",")[0].strip()


def aussenadresse(request: Request) -> tuple[str, str]:
    """(Schema, Host), unter denen der Nutzer die App erreicht -- fuer Adressen zum Kopieren.

    Hinter einem TLS-Proxy sieht die App `http` und den Host des Proxys. `BINDUNG_SICHER=1`
    sagt, dass er davorsteht (https); sonst gelten `X-Forwarded-Proto` und
    `X-Forwarded-Host`, wenn der Proxy sie setzt. Die Werte landen nur in der Seite des
    Nutzers selbst, deshalb muss man dem Proxy hier nicht vertrauen; ein ungueltiger Host
    faellt auf den der Anfrage zurueck.
    """
    weitergeleitet = _kopf(request, "x-forwarded-proto").lower()
    if os.environ.get("BINDUNG_SICHER") == "1":
        schema = "https"
    elif weitergeleitet in ("http", "https"):
        schema = weitergeleitet
    else:
        schema = request.url.scheme
    host = _kopf(request, "x-forwarded-host") or request.headers.get("host", "")
    return schema, host if _HOST.match(host) else request.url.netloc


def nur_eigener_ursprung(request: Request) -> None:
    """Schreibende Anfragen nur von der eigenen Seite.

    Eine fremde Webseite kann den Browser des Besitzers dazu bringen, an 127.0.0.1 zu
    schicken. `Origin` verraet, woher die Anfrage kommt; ein Formular dieser Seite nennt
    denselben Host. Ohne `Origin` (Kommandozeile, Tests) wird nichts blockiert.
    """
    ursprung = request.headers.get("origin")
    if ursprung and ursprung.split("://", 1)[-1] != request.headers.get("host"):
        raise HTTPException(403, "Anfrage von fremdem Ursprung abgelehnt")


def con(request: Request) -> sqlite3.Connection:
    """Die Verbindung dieser Anfrage; die Tuer in `server.py` oeffnet und schliesst sie."""
    return request.state.con


def nutzer(request: Request) -> sqlite3.Row | None:
    """Der angemeldete Nutzer, sonst `None`."""
    return request.state.nutzer


def zugang(request: Request):
    """Das `Zugang` dieser App (Modus, Nutzer, Rollen)."""
    return request.app.state.zugang


def kein_login(request: Request) -> bool:
    """Gilt "kein Login"? Dann gibt es nichts abzumelden."""
    return zugang(request).mode == "none"


def texte(request: Request):
    """Die Funktion `t(schluessel)` fuer Teile (HTMX-Antworten): Bindungs Texte in der Sprache,
    die der Mensch in der Shell gewaehlt hat."""
    g = gefuehl(request)
    return Texte(g.praeferenz(request).sprache, g.extra_texte).t


def seite(request: Request, vorlage: str, *, seitentitel: str, aktiv: str | None = None,
          zurueck: str | None = None, status_code: int = 200, **kontext):
    """Rendert eine Seite in der Shell von gefuehl, mit dem Nutzer im Kontext."""
    kontext.setdefault("nutzer", nutzer(request))
    kontext.setdefault("kein_login", kein_login(request))
    kontext.setdefault("t", texte(request))
    return gefuehl(request).page(request, vorlage, title=seitentitel, active=aktiv, back=zurueck,
                                 status_code=status_code, **kontext)


def schlichte_seite(request: Request, vorlage: str, status_code: int = 200, **kontext):
    """Eine Seite ohne Shell (Anmeldung, kein Zugang): nur das Stylesheet des Designs."""
    return TEMPLATES.TemplateResponse(request, vorlage, kontext, status_code=status_code)
