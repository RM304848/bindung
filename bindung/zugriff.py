"""Die eine Zugriffsfunktion: wer darf was (homeserver/docs/access.md, Punkt 6).

Verweigert ist die Vorgabe: was hier nicht ausdruecklich erlaubt wird, ist verboten.
Rechte addieren sich; es gibt keine Verbote und keine geerbten Rechte.

| Aktion         | erlaubt, wenn                                                          |
|----------------|-----------------------------------------------------------------------|
| `eigene_daten` | die Rolle `user` da ist UND die Daten dem Angemeldeten gehoeren        |
| `verwalten`    | die Rolle `admin` da ist (Nutzer, Anmeldeart; nie fremde Daten)       |

`admin` gibt kein Recht auf fremde Daten, `user` keines auf fremde. Es gibt keine Sicht
ueber Nutzer hinweg (PLAN.md, Abschnitt 4); Teilen waere eine neue Entscheidung dort.
Alles andere -- Seiten, CLI, MCP -- ruft diese Funktion oder `nutzer_fuer`, nie eine eigene
Pruefung. Die Abfragen filtern zusaetzlich nach `nutzer_id` (zweite Sicherung).
"""

from __future__ import annotations

import sqlite3

from zugang import Identity

from bindung import konten


def darf(identitaet: Identity | None, aktion: str, *, besitzer: str | None = None) -> bool:
    """`besitzer` ist die zugang-ID dessen, dem die Daten gehoeren."""
    if identitaet is None:
        return False
    if aktion == "eigene_daten":
        return ("user" in identitaet.roles and besitzer is not None
                and besitzer == identitaet.user_id)
    if aktion == "verwalten":
        return "admin" in identitaet.roles
    return False


def nutzer_fuer(con: sqlite3.Connection, identitaet: Identity | None) -> sqlite3.Row | None:
    """Die Nutzerzeile, an der die Daten dieses Menschen haengen -- oder `None`.

    Der einzige Weg von einer Anmeldung zu Daten: wer hier `None` bekommt, sieht nichts.
    """
    if not darf(identitaet, "eigene_daten", besitzer=identitaet.user_id if identitaet else None):
        return None
    return konten.fuer_identitaet(con, identitaet)
