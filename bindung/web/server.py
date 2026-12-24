"""Die App und die Tuer davor.

Anmeldung, Startbildschirm und Abmeldung kommen von zugang (`z.install`); die Tuer fragt
`z.require` und die Zugriffsfunktion (`zugriff.py`), ob und als wer jemand hinein darf.
Die Seiten selbst stehen in `bindung/web/routen/`, je Seitengruppe ein Modul.

Kein CDN: die Seiten bringen ihr Stylesheet (gefuehl und `bindung.css`) und HTMX selbst
mit, die App laeuft ohne Netz.
"""

from __future__ import annotations

import contextlib

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from melden import STATISCH as MELDEN_STATISCH
from zugang import Zugang

from bindung import db, konten, push, tagesaufgabe, tagesmeldung, zugriff
from bindung import personen as personenregeln
from bindung.web import basis
from bindung.web.routen import (
    angehoerige,
    anwendung,
    einstellungen,
    kalender,
    kontakte,
    personen,
    stichtage,
)
from bindung.web.routen import (
    push as push_routen,
)


@contextlib.asynccontextmanager
async def _lebensdauer(_app: FastAPI):
    """Die Tagesaufgabe (Tagesmeldung per Push) laeuft, solange die App laeuft.

    Vorher prueft sie, dass die Tabelle der Abos da ist (`melden` legt sie nur an, wenn sie fehlt).
    """
    con = db.verbinden()
    try:
        push.tabelle_anlegen(con)
    finally:
        con.close()
    async with tagesaufgabe.laufen():
        yield


def _zur_anmeldung(request: Request, ziel: str) -> Response:
    if request.headers.get("hx-request"):
        return Response(status_code=401, headers={"HX-Redirect": ziel})
    return RedirectResponse(ziel, status_code=303)


def _verweigert(request: Request) -> Response:
    return basis.schlichte_seite(request, "verweigert.html", status_code=403)


def _launchpad_zeile(user) -> str | None:
    """Die Zeile fuers Launchpad: wie viele Personen heute dran sind, ohne Namen; sonst nichts.

    Liest nur. Die Zahl kommt von `tagesmeldung.wartende_anzahl`, derselben Rechnung wie die
    Tagesmeldung.
    """
    con = db.verbinden()
    try:
        zeile = con.execute("SELECT id FROM nutzer WHERE zugang_id = ?", (user.id,)).fetchone()
        if zeile is None:
            return None
        nutzer_id = zeile["id"]
        anzahl = tagesmeldung.wartende_anzahl(con, nutzer_id,
                                              personenregeln.heute(con, nutzer_id))
    finally:
        con.close()
    if not anzahl:
        return None
    return "1 Person ist dran" if anzahl == 1 else f"{anzahl} Personen sind dran"


def bauen(z: Zugang | None = None) -> FastAPI:
    """Baut die App. Ohne `z` gilt das `Zugang` der echten Datenbank (`konten.zugang()`)."""
    z = z or konten.zugang()
    app = FastAPI(title="Bindung", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=_lebensdauer)
    app.state.zugang = z
    # Hinter Pocket ID (Heimserver) zeigt die Shell den Knopf zum Launchpad und teilt das
    # Cookie mit den anderen Apps; sonst bleibt beides auf diesem Computer.
    g = basis.gefuehl_fuer(bool(z.config.pocket_id))
    app.state.gefuehl = g
    # Die Zeile unter der Kachel im Launchpad; es gibt sie nur mit Pocket ID und LAUNCHPAD_KEY.
    z.launchpad_line(app, _launchpad_zeile)
    # Vor dem Ordner `statisch`: das Skript der Bibliothek liegt unter `/statisch/melden/`.
    app.mount("/statisch/melden", StaticFiles(directory=str(MELDEN_STATISCH)), name="melden")
    app.mount("/statisch", StaticFiles(directory=str(basis.STATISCH)), name="statisch")

    @app.middleware("http")
    async def _tuer(request: Request, call_next):
        """Wer ist das, und darf er seine Daten sehen? Wer nichts darf, kommt nur auf offene Pfade.

        Die Verbindung gehoert der Anfrage: hier geoeffnet, am Ende geschlossen.
        Statische Dateien fassen die Datenbank nicht an.
        """
        pfad = request.url.path
        if pfad.startswith(("/statisch/", "/gefuehl/static/")):
            return await call_next(request)
        con = db.verbinden()
        try:
            request.state.con = con
            request.state.nutzer = None
            request.state.identitaet = None
            if not basis.ist_offen(pfad):
                try:
                    identitaet = z.require(request)
                except HTTPException as weiter:
                    if weiter.status_code != 303:
                        raise
                    return _zur_anmeldung(request, weiter.headers["Location"])
                request.state.identitaet = identitaet
                request.state.nutzer = zugriff.nutzer_fuer(con, identitaet)
                if request.state.nutzer is None:
                    return _verweigert(request)
            return await call_next(request)
        finally:
            con.close()

    z.add_template_globals(**basis.TEMPLATES.env.globals)
    z.install(app)
    app.include_router(anwendung.router)
    app.include_router(personen.router)
    app.include_router(kontakte.router)
    app.include_router(angehoerige.router)
    app.include_router(stichtage.router)
    app.include_router(kalender.router)
    app.include_router(einstellungen.router)
    app.include_router(push_routen.router)  # vor gefuehl: sein /sw.js bringt zusaetzlich Push
    g.install(app)                        # /gefuehl/static, /manifest.webmanifest, Darstellung
    return app
