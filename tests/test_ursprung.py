"""Schreibende Routen nur vom eigenen Ursprung (docs/tickets/004).

Jede Route mit POST, PUT, PATCH oder DELETE haengt an `basis.nur_eigener_ursprung` -- ausser den
Wegen von zugang, die zugang selbst regelt. Die Abhaengigkeit ist ein Durchgang: fremdes `Origin`
gibt 403, ohne `Origin` (Kommandozeile, Tests) oder mit dem eigenen Host geht es wie bisher.
"""

from __future__ import annotations

from fastapi.routing import APIRoute

from bindung.web import basis
from bindung.web.server import bauen

SCHREIBEND = {"POST", "PUT", "PATCH", "DELETE"}
ZUGANG_WEGE = ("/anmeldung", "/einrichten", "/abmelden")
# gefuehl bringt diese Route selbst mit (vendored Paket, ohne Abhaengigkeit). Sie setzt nur das
# Cookie der Darstellung. Ausnahme, bis gefuehl den Ursprung selbst prueft oder bindung ihn setzt.
GEFUEHL_WEGE = ("/gefuehl/praeferenz",)


def _alle_routen(routen):
    """Alle Routen der App. FastAPI legt eingebundene Router als `_IncludedRouter` ab."""
    for route in routen:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from _alle_routen(route.original_router.routes)
        elif getattr(route, "routes", None):
            yield from _alle_routen(route.routes)


def _hat_ursprung(abhaengigkeit) -> bool:
    if abhaengigkeit.call is basis.nur_eigener_ursprung:
        return True
    return any(_hat_ursprung(d) for d in abhaengigkeit.dependencies)


def _ausgenommen(pfad: str) -> bool:
    return pfad in ZUGANG_WEGE or pfad in GEFUEHL_WEGE or pfad.startswith("/auth/")


def test_jede_schreibende_route_prueft_den_ursprung():
    schreibend = [r for r in _alle_routen(bauen().routes)
                  if SCHREIBEND & r.methods and not _ausgenommen(r.path)]
    assert len(schreibend) >= 27, "zu wenige schreibende Routen gefunden"
    ohne = [f"{','.join(sorted(r.methods))} {r.path}" for r in schreibend
            if not any(_hat_ursprung(d) for d in r.dependant.dependencies)]
    assert not ohne, f"ohne nur_eigener_ursprung: {ohne}"


def test_fremder_ursprung_legt_nichts_an(angemeldet, con):
    antwort = angemeldet.post("/personen", data={"name": "Erfunden Fremd"},
                              headers={"origin": "https://boese.example"})
    assert antwort.status_code == 403
    anzahl = con.execute("SELECT COUNT(*) FROM person WHERE name = ?",
                         ("Erfunden Fremd",)).fetchone()[0]
    assert anzahl == 0


def test_eigener_ursprung_legt_an(angemeldet, con):
    antwort = angemeldet.post("/personen", data={"name": "Erfunden Eigen"},
                              headers={"origin": "http://testserver"})
    assert antwort.status_code != 403
    anzahl = con.execute("SELECT COUNT(*) FROM person WHERE name = ?",
                         ("Erfunden Eigen",)).fetchone()[0]
    assert anzahl == 1
