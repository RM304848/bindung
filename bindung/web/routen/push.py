"""Push: Anmeldung und Test von `melden`; Worker und Hinweis hier (PLAN.md, Abschnitt 10).

- `GET /push/schluessel`, `POST /push/abo`, `DELETE /push/abo`, `POST /push/test`: der Router
  von `melden` unter `/push` (dieselben Adressen wie vor der Bibliothek). Die Abos gehoeren dem
  angemeldeten Nutzer; die schreibenden Wege lassen nur den eigenen Ursprung zu.
- `GET /sw.js`            der Service Worker, aus dem Wurzelpfad, damit er die ganze App abdeckt
- `POST /hinweis/weggeklickt`  der Hinweis ist fuer heute weg

Gesehen und geloescht wird nur das eigene Abo.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from gefuehl import pwa
from gefuehl.shell import OFFLINE_URL
from melden import sw_push_text
from melden.router import router as melden_router

from bindung import basispfad, personen, pfade, push, tagesmeldung
from bindung.web import basis

router = APIRouter()

# Schreibende Routen nur vom eigenen Ursprung (Ticket 004); GET bleibt offen.
SCHREIBEN = [Depends(basis.nur_eigener_ursprung)]


def _besitzer(request: Request) -> int | None:
    nutzer = basis.nutzer(request)
    return nutzer["id"] if nutzer else None


TESTMELDUNG = {"titel": tagesmeldung.TITEL, "tag": "tagesmeldung", "url": "/",
               "icon": tagesmeldung.SYMBOL,
               "text": "Testmeldung: So sieht die Tagesmeldung aus."}

router.include_router(melden_router(
    verbindung=basis.con,
    besitzer=_besitzer,
    testnutzlast=lambda: TESTMELDUNG,
    schluessel_pfad=lambda: pfade.VAPID_PATH,
    kontakt=push.kontakt_ermitteln,
    praefix="/push",
    abhaengigkeiten=[Depends(basis.nur_eigener_ursprung)],
))


@router.get("/sw.js")
def service_worker(request: Request):
    """Der Worker von gefuehl (Seite "nicht erreichbar", Stylesheet) plus der Push-Teil von melden.

    Aus dem Wurzelpfad, sonst deckt der Worker nur `/statisch/` ab; nie aus dem Cache.
    """
    g = basis.gefuehl(request)
    js = pwa.service_worker(app=g.app, pages=g.cache_pages,
                            offline_url=basispfad.zu(OFFLINE_URL))
    js += "\n" + sw_push_text()
    return Response(js, media_type="text/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@router.post("/hinweis/weggeklickt", dependencies=SCHREIBEN)
def hinweis_wegklicken(request: Request):
    con, nutzer_id = basis.con(request), basis.nutzer(request)["id"]
    tagesmeldung.hinweis_wegklicken(con, nutzer_id, personen.heute(con, nutzer_id))
    if request.headers.get("hx-request"):
        return HTMLResponse("")   # der Streifen wird durch nichts ersetzt
    return RedirectResponse(basispfad.zu("/"), status_code=303)
