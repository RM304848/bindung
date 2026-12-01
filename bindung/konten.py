"""Konten: Bindungs Nutzerzeile ist die Verknuepfung zu zugang (Anmeldung, Rollen, Passwoerter).

zugang haelt, wer sich anmelden darf (UUID, Name, Passwort, Rollen). Hier steht nur, was
Bindung dazu braucht: die Zeile `nutzer` mit den Einstellungen, an der alle Daten haengen
(`nutzer_id`), verknuepft ueber `nutzer.zugang_id`. Bindung ist nicht die Quelle dafuer, wer
jemand ist (homeserver/docs/access.md, Punkt 8). `nutzer.name` ist nur eine Kopie fuer die
Anzeige; zugang hat das Original.

Kein Web hier: dieses Modul kennt FastAPI nicht, nur die Datenbank und zugang.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import uuid
from pathlib import Path

from zugang import Identity, ModeError, Zugang
from zugang import store as zugang_store

from bindung import db, pfade

#: Bindungs eigene Seiten fuer zugang: `login.html`, `setup.html`, `denied.html`.
VORLAGEN = Path(__file__).resolve().parent / "web" / "vorlagen"

APP = "bindung"
#: Mehr Rollen gibt es nicht: Bindung teilt nichts, also kein "superuser".
ROLLEN = ("user", "admin")

#: Ein Fehler mit einem Satz fuer den Menschen (zugangs `ModeError`).
KontoFehler = ModeError


# ------------------------------------------------------------ altes Passwort

def _alt_pruefen(gespeichert: str, passwort: str) -> bool:
    """Der Hash der alten eigenen Anmeldung (`scrypt$n$r$p$salz$hash`); zugang ruft das nur
    fuer Hashes auf, die nicht argon2 sind, und ersetzt den Hash nach dem ersten Erfolg."""
    try:
        verfahren, n, r, p, salz, roh = gespeichert.split("$")
        if verfahren != "scrypt":
            return False
        erwartet = bytes.fromhex(roh)
        berechnet = hashlib.scrypt(passwort.encode(), salt=bytes.fromhex(salz), n=int(n),
                                   r=int(r), p=int(p), dklen=len(erwartet))
    except ValueError:
        return False
    return hmac.compare_digest(berechnet, erwartet)


# ------------------------------------------------------------------- zugang

_ZUGAENGE: dict[str, Zugang] = {}


def neu(env: dict | None = None) -> Zugang:
    """Ein frisches `Zugang` auf der Datenbank. `env=None`: die echte Umgebung."""
    db.verbinden().close()          # Schema und Migrationen zuerst
    return Zugang(app=APP, roles=ROLLEN, store=pfade.DB_PATH, env=env,
                  templates=VORLAGEN, legacy_verify=_alt_pruefen)


def zugang() -> Zugang:
    """Das eine `Zugang` je Datenbank (Tests biegen `pfade.DB_PATH` um)."""
    schluessel = str(pfade.DB_PATH)
    if schluessel not in _ZUGAENGE:
        _ZUGAENGE[schluessel] = neu()
    return _ZUGAENGE[schluessel]


def vergessen() -> None:
    """Fuer Tests."""
    _ZUGAENGE.clear()


# ----------------------------------------------------- Uebernahme (Migration 3)

def uebernehmen(con: sqlite3.Connection) -> None:
    """Migration 3: jeder bisherige Nutzer wird ein zugang-Nutzer, mit dem alten Hash.

    Laeuft in der Transaktion der Migration (`db._migrieren`). Die aelteste Person bekommt
    zusaetzlich die Rolle admin, alle anderen nur user. Gab es Nutzer, gilt der Modus
    "eigene Passwoerter": kein Startbildschirm fuer einen Bestand.
    """
    for anweisung in zugang_store.SCHEMA.split(";"):
        if anweisung.strip():
            con.execute(anweisung)
    zeilen = con.execute("SELECT id, name, passwort_hash FROM nutzer WHERE zugang_id IS NULL "
                         "ORDER BY id").fetchall()
    vorhanden = con.execute("SELECT COUNT(*) FROM zugang_user").fetchone()[0]
    for nummer, zeile in enumerate(zeilen):
        uid = str(uuid.uuid4())
        con.execute("INSERT INTO zugang_user (id, name, password_hash) VALUES (?, ?, ?)",
                    (uid, zeile["name"], zeile["passwort_hash"]))
        rollen = ("user", "admin") if nummer == 0 and vorhanden == 0 else ("user",)
        con.executemany("INSERT INTO zugang_role (user_id, role) VALUES (?, ?)",
                        [(uid, r) for r in rollen])
        con.execute("UPDATE nutzer SET zugang_id = ? WHERE id = ?", (uid, zeile["id"]))
    if zeilen:
        con.execute("INSERT OR IGNORE INTO zugang_setting (key, value) VALUES ('mode', 'local')")


# --------------------------------------------------------------- Nutzerzeilen

def _zeile_anlegen(con: sqlite3.Connection, zugang_id: str, name: str) -> int:
    """Die Zeile `nutzer` zu einem zugang-Nutzer; ein Name, der schon vergeben ist, bekommt
    eine Endung (die Anzeige ist nur eine Kopie)."""
    versuch = name
    for zaehler in range(2, 20):
        try:
            nummer = con.execute(
                "INSERT INTO nutzer (name, zugang_id, kalender_token) VALUES (?, ?, ?)",
                (versuch, zugang_id, secrets.token_urlsafe(32))).lastrowid
        except sqlite3.IntegrityError:
            con.rollback()
            versuch = f"{name} ({zaehler})"
            continue
        con.commit()
        return nummer
    raise KontoFehler("Für diesen Namen gibt es schon zu viele gleiche.")


def fuer_identitaet(con: sqlite3.Connection, identitaet: Identity) -> sqlite3.Row:
    """Die Nutzerzeile zu dieser Anmeldung; beim ersten Mal wird sie angelegt."""
    zeile = con.execute("SELECT * FROM nutzer WHERE zugang_id = ?",
                        (identitaet.user_id,)).fetchone()
    if zeile is None:
        _zeile_anlegen(con, identitaet.user_id, identitaet.name)
    elif zeile["name"] != identitaet.name:
        try:
            con.execute("UPDATE nutzer SET name = ? WHERE id = ?", (identitaet.name, zeile["id"]))
            con.commit()
        except sqlite3.IntegrityError:
            con.rollback()
    return con.execute("SELECT * FROM nutzer WHERE zugang_id = ?",
                       (identitaet.user_id,)).fetchone()


def _abgleichen(con: sqlite3.Connection) -> None:
    """Jeder zugang-Nutzer hat eine Zeile (zum Beispiel nach dem Startbildschirm)."""
    bekannt = {z[0] for z in con.execute("SELECT zugang_id FROM nutzer")}
    for u in zugang().users.list():
        if u.id not in bekannt:
            _zeile_anlegen(con, u.id, u.name)


def liste(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """Alle Nutzer, nach Name."""
    _abgleichen(con)
    return con.execute("SELECT id, name, zugang_id, erstellt_am FROM nutzer ORDER BY name"
                       ).fetchall()


def rollen_von(nutzer_id: int, con: sqlite3.Connection) -> frozenset[str]:
    zeile = con.execute("SELECT zugang_id FROM nutzer WHERE id = ?", (nutzer_id,)).fetchone()
    benutzer = zugang().store.get_user(zeile["zugang_id"]) if zeile else None
    return benutzer.roles if benutzer else frozenset()


# --------------------------------------------------------------------- Konten

def anlegen(con: sqlite3.Connection, name: str, passwort: str | None = None,
            rollen: tuple[str, ...] | None = None) -> int:
    """Legt einen Nutzer an und gibt seine Nummer zurueck.

    Der erste Nutzer wahlt damit "eigene Passwoerter" (der Startbildschirm entfaellt) und
    ist auch Verwalter. Jeder weitere ist `user`, wenn nichts anderes verlangt wird.
    """
    z = zugang()
    name = name.strip()
    if not name:
        raise KontoFehler("Der Name darf nicht leer sein.")
    if z.mode == "none":
        raise KontoFehler("Ohne Login gibt es nur einen Nutzer. Erst auf eigene Passwörter "
                          "umstellen (Einstellungen).")
    if z.mode is None:
        if not passwort:
            raise KontoFehler("Der Nutzer braucht ein Passwort.")
        z.set_mode("local", name=name, password=passwort, _initial=True)
        uid = next(u.id for u in z.users.list() if u.name == name)
    else:
        uid = z.users.create(name, passwort, rollen or ("user",))
    return _zeile_anlegen(con, uid, name)


def passwort_aendern(con: sqlite3.Connection, nutzer_id: int, aktuell: str, neu: str,
                     behalte_token: str | None) -> None:
    """Das Passwort aus den Einstellungen: das alte muss stimmen, diese Sitzung bleibt."""
    zeile = con.execute("SELECT zugang_id FROM nutzer WHERE id = ?", (nutzer_id,)).fetchone()
    if zeile is None:
        raise KontoFehler("Den Nutzer gibt es nicht.")
    zugang().users.change_password(zeile["zugang_id"], aktuell, neu, behalte_token)


def setze_passwort(con: sqlite3.Connection, name: str, passwort: str) -> None:
    """Fuer die Kommandozeile: ein neues Passwort, alle Sitzungen enden."""
    for u in zugang().users.list():
        if u.name.casefold() == name.strip().casefold():
            zugang().users.set_password(u.id, passwort)      # alle Sitzungen enden
            return
    raise KontoFehler(f"Den Nutzer „{name.strip()}“ gibt es nicht.")


def finden(con: sqlite3.Connection, name: str) -> sqlite3.Row:
    """Die Nutzerzeile zu einem Namen (ohne auf Gross und Klein zu achten)."""
    for zeile in liste(con):
        if zeile["name"].casefold() == name.strip().casefold():
            return zeile
    raise KontoFehler(f"Den Nutzer „{name.strip()}“ gibt es nicht.")


def entfernen(con: sqlite3.Connection, nutzer_id: int) -> None:
    """Loescht das Konto und alle Daten dieses Nutzers (die Fremdschluessel loeschen mit).

    Nicht rueckgaengig zu machen: wer das aufruft, hat vorher exportiert und bestaetigen
    lassen. Der letzte Verwalter bleibt, sonst kann niemand mehr die App verwalten.
    """
    z = zugang()
    zeile = con.execute("SELECT zugang_id FROM nutzer WHERE id = ?", (nutzer_id,)).fetchone()
    if zeile is None:
        raise KontoFehler("Den Nutzer gibt es nicht.")
    if z.mode != "pocket-id":
        andere = [u for u in z.users.list()
                  if u.id != zeile["zugang_id"] and "admin" in u.roles]
        if not andere:
            raise KontoFehler("Der letzte Verwalter bleibt: sonst kann niemand die App mehr "
                              "verwalten. Vorher einer anderen Person die Rolle admin geben.")
    con.execute("DELETE FROM nutzer WHERE id = ?", (nutzer_id,))
    con.commit()
    z.users.delete(zeile["zugang_id"])
