"""Die Datenbank: verbinden, Schema anlegen, Versionen mitfuehren.

`verbinden()` ist der einzige Weg an die SQLite-Datei. Es legt den Ordner an,
wendet das Schema idempotent an und spielt fehlende Migrationen nach.

Eine spaetere Aenderung am Schema kommt NICHT in schema.sql allein, sondern als
neuer Eintrag in `MIGRATIONEN`: schema.sql legt frische Datenbanken auf dem
Stand von Version 1 an, die Migrationen bringen jede Datenbank von dort auf
den heutigen Stand. Eine bestehende Datenbank liest schema.sql nie neu ein --
`CREATE TABLE IF NOT EXISTS` aendert keine vorhandene Tabelle.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

from bindung import pfade

SCHEMA = Path(__file__).with_name("schema.sql")

#: Nummerierte Migrationen ab Version 2. `MIGRATIONEN[0]` hebt Version 1 auf 2.
#: Jeder Eintrag ist ein SQL-Skript (mehrere Anweisungen erlaubt).
MIGRATIONEN: list[str | Callable[[sqlite3.Connection], None]] = [
    # 2: Darstellung (hell, dunkel oder dem Geraet folgen), je Nutzer.
    ("ALTER TABLE nutzer ADD COLUMN darstellung TEXT NOT NULL DEFAULT 'system' "
     "CHECK (darstellung IN ('system', 'hell', 'dunkel'));"),
    # 3: Anmeldung ueber zugang. Jeder Nutzer bekommt zugangs UUID (`zugang_id`); die alten
    # Hashes wandern mit in zugangs Tabellen. Eine Funktion statt SQL, in einer Transaktion.
    lambda con: _zugang_verknuepfen(con),
    # 4: Die eigene Anmeldung ist weg: keine Hashes, keine Sitzungen mehr in Bindungs Tabellen.
    # Erst nach der Uebernahme in 3; vorher liegt eine Sicherung (`_sichern`).
    lambda con: (con.execute("ALTER TABLE nutzer DROP COLUMN passwort_hash"),
                 con.execute("DROP TABLE IF EXISTS sitzung")),
    # 5: Die Sprache des Diktats ist weg (Diktieren entfernt, PLAN.md Abschnitt 13). Das spaetere
    # Spracherkennungsmodell legt seine Sprachwahl neu an.
    "ALTER TABLE nutzer DROP COLUMN diktat_sprache;",
]

#: Der Stand, auf dem schema.sql eine frische Datenbank anlegt.
BASISVERSION = 1


def aktuelle_version() -> int:
    """Die Version, die `verbinden()` herstellt."""
    return BASISVERSION + len(MIGRATIONEN)


def _version(con: sqlite3.Connection) -> int:
    zeile = con.execute("SELECT MAX(version) FROM schema_version").fetchone()
    return zeile[0] if zeile and zeile[0] is not None else 0


def verbinden(pfad: Path | str | None = None) -> sqlite3.Connection:
    """Eine Verbindung mit Zeilen als `sqlite3.Row`, Fremdschluesseln und WAL.

    Ohne `pfad` gilt `pfade.DB_PATH`. Die Modulkonstante wird zur Laufzeit
    gelesen (nicht als Vorgabewert gebunden), damit ein Test sie am Modul
    umbiegen kann.
    """
    ziel = Path(pfad) if pfad is not None else pfade.DB_PATH
    ziel.parent.mkdir(parents=True, exist_ok=True)
    # Der Server oeffnet die Verbindung in der Schicht vor der Route und
    # benutzt sie im Arbeitsfaden der Route. Sie gehoert genau einer Anfrage
    # und wird nie gleichzeitig benutzt, also ist das sicher.
    con = sqlite3.connect(ziel, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    _migrieren(con)
    return con


def _zugang_verknuepfen(con: sqlite3.Connection) -> None:
    from bindung import konten

    con.execute("ALTER TABLE nutzer ADD COLUMN zugang_id TEXT")
    con.execute("CREATE UNIQUE INDEX idx_nutzer_zugang ON nutzer (zugang_id)")
    konten.uebernehmen(con)


def _sichern(con: sqlite3.Connection, name: str) -> None:
    """Eine Kopie der Datenbank vor einer Migration, die Daten umbaut (nur mit Nutzern)."""
    if con.execute("SELECT COUNT(*) FROM nutzer").fetchone()[0] == 0:
        return
    con.commit()
    pfade.SICHERUNG_DIR.mkdir(parents=True, exist_ok=True)
    ziel = pfade.SICHERUNG_DIR / f"bindung-vor-{name}-{dt.datetime.now(dt.UTC):%Y%m%dT%H%M%SZ}.db"
    kopie = sqlite3.connect(ziel)
    try:
        con.backup(kopie)
    finally:
        kopie.close()
    ziel.chmod(0o600)


def _migrieren(con: sqlite3.Connection) -> None:
    stand = _version(con)
    if stand == 0:
        con.execute("INSERT INTO schema_version (version) VALUES (?)", (BASISVERSION,))
        stand = BASISVERSION
    for nummer in range(stand + 1, aktuelle_version() + 1):
        schritt = MIGRATIONEN[nummer - BASISVERSION - 1]
        if callable(schritt):
            if nummer == 3:
                _sichern(con, "zugang")
            # Alles oder nichts: bei einem Fehler bleibt die Datenbank, wie sie war.
            con.commit()
            con.execute("BEGIN IMMEDIATE")
            try:
                schritt(con)
                con.execute("UPDATE schema_version SET version = ?", (nummer,))
            except BaseException:
                con.rollback()
                raise
            con.commit()
            continue
        con.executescript(schritt)
        con.execute("UPDATE schema_version SET version = ?", (nummer,))
    con.commit()


@contextlib.contextmanager
def transaktion(con: sqlite3.Connection) -> Iterator[None]:
    """Ein Block als Transaktion: Commit bei Erfolg, sonst Rollback und weiterwerfen."""
    try:
        yield
    except Exception:
        con.rollback()
        raise
    con.commit()


def version(con: sqlite3.Connection) -> int:
    """Der Stand der Datenbank hinter `con`."""
    return _version(con)
