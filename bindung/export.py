"""Alle Daten eines Nutzers als ein Dokument (access.md, Punkt 7: Gehen).

Nur dessen eigene Zeilen, nach `nutzer_id`; keine Hashes, keine Geraete-Schluessel der
Benachrichtigungen, keine geheime Kalenderadresse (die liesse sich damit weiterreichen).
"""

from __future__ import annotations

import datetime as dt
import sqlite3

#: Tabellen mit `nutzer_id`, die nicht in den Export gehoeren: Schluessel der Geraete.
AUSGENOMMEN = {"push_abo"}
#: Spalten der Nutzerzeile, die nicht in den Export gehoeren.
_NICHT = {"id", "zugang_id", "kalender_token"}


def _tabellen(con: sqlite3.Connection) -> list[str]:
    return [z[0] for z in con.execute(
        "SELECT m.name FROM sqlite_master m, pragma_table_info(m.name) p "
        "WHERE m.type = 'table' AND p.name = 'nutzer_id' ORDER BY m.name")
        if z[0] not in AUSGENOMMEN]


def fuer_nutzer(con: sqlite3.Connection, nutzer_id: int) -> dict:
    """Ein JSON-faehiges Dokument mit den Einstellungen und allen Tabellen des Nutzers."""
    zeile = con.execute("SELECT * FROM nutzer WHERE id = ?", (nutzer_id,)).fetchone()
    if zeile is None:
        raise KeyError(nutzer_id)
    tabellen = {}
    for name in _tabellen(con):
        tabellen[name] = [
            {k: z[k] for k in z.keys() if k != "nutzer_id"}  # noqa: SIM118
            for z in con.execute(f"SELECT * FROM {name} WHERE nutzer_id = ? ORDER BY 1",
                                 (nutzer_id,))]
    return {
        "format": "bindung-export-1",
        "exportiert_am": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "nutzer": {k: zeile[k] for k in zeile.keys() if k not in _NICHT},  # noqa: SIM118
        "tabellen": tabellen,
    }
