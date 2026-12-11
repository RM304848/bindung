"""Push: Bindung schickt die Tagesmeldung ueber die Bibliothek `melden` (PLAN.md, Abschnitt 10).

Schluessel, Abos, Senden und der Block in den Einstellungen liegen in `melden`. Hier bleibt,
was nur Bindung weiss:

- wo die Schluessel liegen: `pfade.VAPID_PATH` im Datenordner, dieselbe Datei wie vor `melden`.
  Abos und Browser bleiben gueltig, weil sich weder Datei noch Schluessel aendern.
- der Kontakt (`sub`): `BINDUNG_PUSH_KONTAKT`, sonst die oeffentliche Adresse
  (`BINDUNG_PUBLIC_URL`). Eine lokale Adresse wird nie gesendet (siehe `melden.schluessel`).
- die Tabelle `push_abo`: `melden` legt sie nur an, wenn sie fehlt; eine bestehende bleibt.
- wem die Abos gehoeren: dem angemeldeten Nutzer (`nutzer.id`), siehe `routen/push.py`.

Gesendet wird nur der Text der Tagesmeldung (CLAUDE.md, Feste Rahmen).
"""

from __future__ import annotations

import logging
import os
import sqlite3

from melden import abos as melden_abos
from melden.schluessel import KontaktFehler, SchluesselFehler, kontakt, sicherstellen
from melden.senden import senden as melden_senden

from bindung import pfade

log = logging.getLogger(__name__)


def tabelle_anlegen(con: sqlite3.Connection) -> None:
    """Legt `push_abo` an, falls sie fehlt. Eine vorhandene Tabelle bleibt unberuehrt."""
    melden_abos.anlegen_tabelle(con)


def schluessel():
    """Das Schluesselpaar aus dem Datenordner; beim ersten Bedarf erzeugt."""
    return sicherstellen(pfade.VAPID_PATH)


def kontakt_ermitteln() -> str:
    """Der `sub`: `BINDUNG_PUSH_KONTAKT`, sonst die oeffentliche Adresse der App (https).

    Ohne eine von beiden gibt es keinen Kontakt (`KontaktFehler`): dann wird nichts gesendet.
    """
    return kontakt(umgebung=os.environ.get("BINDUNG_PUSH_KONTAKT"),
                   oeffentliche_url=os.environ.get("BINDUNG_PUBLIC_URL"))


def senden(con: sqlite3.Connection, abo: sqlite3.Row, nutzlast: dict) -> bool:
    """Schickt die Nutzlast an ein Abo. `True`, wenn der Push-Dienst sie angenommen hat.

    Wirft nie: fehlt der Kontakt oder sind die Schluessel kaputt, wird das protokolliert und
    `False` zurueckgegeben. Die Tagesaufgabe darf daran nicht scheitern.
    """
    try:
        return melden_senden(con, abo, nutzlast, schluessel=schluessel(),
                             kontakt=kontakt_ermitteln())
    except (KontaktFehler, SchluesselFehler) as fehler:
        log.warning("Push an Abo %s nicht gesendet: %s", abo["id"], fehler)
        return False
