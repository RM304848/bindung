"""Kontakte: eintragen, aendern, loeschen, lesen (PLAN.md, Abschnitte 5 bis 7).

Reine Funktionen auf einer `sqlite3.Connection`, ohne Web. Jede Funktion
bekommt die `nutzer_id` und filtert danach; eine Nummer, die einem anderen
Nutzer gehoert, ist fuer diese Funktionen nicht vorhanden (`NichtGefunden`).

Ein Kontakt wird nie ueberschrieben, nur ergaenzt -- `aendern` korrigiert einen
Tippfehler, es ersetzt keine Geschichte. Faelligkeit und Zustand rechnet
`faelligkeit.py`; hier steht nur, was in der Tabelle `kontakt` steht.
"""

from __future__ import annotations

import datetime as dt
import sqlite3

from bindung import db, personen
from bindung.personen import EingabeFehler, NichtGefunden

#: Die Arten, die der Nutzer waehlt, mit ihrem Namen in der Oberflaeche.
ARTEN = {"anruf": "Anruf", "nachricht": "Nachricht", "email": "E-Mail",
         "treffen": "Treffen", "sonstiges": "Sonstiges"}
#: Der grobe letzte Kontakt aus „Mehrere hinzufuegen“: ohne Notiz, nur ein Datum.
SCHAETZUNG = "schaetzung"
ART_NAMEN = {**ARTEN, SCHAETZUNG: "Schätzung"}

FELDER = ("datum", "art", "notiz")


def _tag(wert: object, heute: dt.date) -> str:
    """Ein Datum als ISO-Tag; kein Datum oder ein Tag in der Zukunft wird abgelehnt."""
    text = str(wert or "").strip()
    try:
        tag = dt.date.fromisoformat(text)
    except ValueError:
        raise EingabeFehler("Das Datum ist ungültig.") from None
    if tag > heute:
        raise EingabeFehler("Das Datum liegt in der Zukunft. Trag nur ein, was schon war.")
    return tag.isoformat()


def _termin(wert: object, heute: dt.date) -> str | None:
    """Der naechste Termin aus dem Blatt: leer, oder ein Tag ab heute."""
    text = str(wert or "").strip()
    if not text:
        return None
    try:
        tag = dt.date.fromisoformat(text)
    except ValueError:
        raise EingabeFehler("Der nächste Termin ist kein gültiges Datum.") from None
    if tag < heute:
        raise EingabeFehler("Der nächste Termin liegt in der Vergangenheit.")
    return tag.isoformat()


def _art(wert: object) -> str:
    art = str(wert or "").strip()
    if art not in ARTEN:
        raise EingabeFehler("Wähle aus, wie ihr euch ausgetauscht habt.")
    return art


def _notiz(wert: object) -> str | None:
    text = str(wert or "").strip()
    return text or None


def laden(con: sqlite3.Connection, nutzer_id: int, kontakt_id: int) -> sqlite3.Row | None:
    """Der Kontakt, oder `None` -- auch wenn er einem anderen Nutzer gehoert."""
    return con.execute("SELECT * FROM kontakt WHERE id = ? AND nutzer_id = ?",
                       (kontakt_id, nutzer_id)).fetchone()


def _kontakt(con: sqlite3.Connection, nutzer_id: int, kontakt_id: int) -> sqlite3.Row:
    zeile = laden(con, nutzer_id, kontakt_id)
    if zeile is None:
        raise NichtGefunden(f"Kontakt {kontakt_id}")
    return zeile


def eintragen(con: sqlite3.Connection, nutzer_id: int, person_id: int, *,
              datum: str | dt.date, art: str, notiz: str | None = None,
              naechster_termin: str | None = None) -> int:
    """Traegt einen Kontakt ein und ersetzt den naechsten Termin der Person.

    Der naechste Termin ersetzt das Intervall nur fuer ein Mal (PLAN.md,
    Abschnitt 6); mit dem Kontakt hat der alte seine Arbeit getan. Ohne
    `naechster_termin` ist er danach leer. Beides wird zusammen gespeichert,
    oder bei einer abgelehnten Eingabe keines.
    """
    if personen.laden(con, nutzer_id, person_id) is None:
        raise NichtGefunden(f"Person {person_id}")
    heute = personen.heute(con, nutzer_id)
    tag = _tag(datum.isoformat() if isinstance(datum, dt.date) else datum, heute)
    art = _art(art)
    termin = _termin(naechster_termin, heute)
    with db.transaktion(con):
        kontakt_id = con.execute(
            "INSERT INTO kontakt (nutzer_id, person_id, datum, art, notiz) VALUES (?, ?, ?, ?, ?)",
            (nutzer_id, person_id, tag, art, _notiz(notiz))).lastrowid
        con.execute("UPDATE person SET naechster_termin = ? WHERE id = ? AND nutzer_id = ?",
                    (termin, person_id, nutzer_id))
    return kontakt_id


def schaetzung_eintragen(con: sqlite3.Connection, nutzer_id: int, person_id: int,
                         grober_kontakt: str) -> int:
    """Traegt den groben letzten Touchpoint ein, wie „Mehrere hinzufuegen“ ihn setzt.

    `grober_kontakt` ist ein Schluessel aus `personen.GROBER_KONTAKT`.

    Eine Schaetzung hat ein ungefaehres Datum, keine Notiz, und loescht den naechsten Termin
    nicht: sie ist kein Gespraech, nur der Startwert fuer die Faelligkeit.
    """
    if grober_kontakt not in personen.GROBER_KONTAKT:
        raise EingabeFehler("Unbekannte Angabe zum letzten Touchpoint.")
    if personen.laden(con, nutzer_id, person_id) is None:
        raise NichtGefunden(f"Person {person_id}")
    tage = personen.GROBER_KONTAKT[grober_kontakt]
    tag = personen.heute(con, nutzer_id) - dt.timedelta(days=tage)
    kontakt_id = con.execute(
        "INSERT INTO kontakt (nutzer_id, person_id, datum, art) VALUES (?, ?, ?, ?)",
        (nutzer_id, person_id, tag.isoformat(), SCHAETZUNG)).lastrowid
    con.commit()
    return kontakt_id


def ohne_touchpoint(con: sqlite3.Connection, nutzer_id: int) -> list[sqlite3.Row]:
    """Die aktiven Personen ohne jeden Touchpoint, nach Name (Liste „Ohne letzten Touchpoint“)."""
    return personen.liste(con, nutzer_id, ohne_kontakt=True)


def ohne_touchpoint_eintragen(con: sqlite3.Connection, nutzer_id: int,
                              auswahl: dict[int, str]) -> int:
    """Traegt je gewaehlter Person eine Schaetzung ein; gibt die Anzahl zurueck.

    `auswahl` ordnet Personennummern einen Schluessel aus `personen.GROBER_KONTAKT` zu, oder
    `unbekannt` (dann bleibt die Person unberuehrt). Nummern, die nicht (mehr) zu den
    `ohne_touchpoint` gehoeren -- fremde, archivierte, oder die inzwischen einen Touchpoint
    haben -- werden still ausgelassen. Alle Angaben werden vor dem ersten Schreiben geprueft.
    """
    offen = {z["id"] for z in ohne_touchpoint(con, nutzer_id)}
    gewuenscht = [(person_id, grob) for person_id, grob in auswahl.items()
                  if person_id in offen and grob != personen.UNBEKANNT]
    for _, grob in gewuenscht:
        if grob not in personen.GROBER_KONTAKT:
            raise EingabeFehler("Unbekannte Angabe zum letzten Touchpoint.")
    for person_id, grob in gewuenscht:
        schaetzung_eintragen(con, nutzer_id, person_id, grob)
    return len(gewuenscht)


def aendern(con: sqlite3.Connection, nutzer_id: int, kontakt_id: int, **felder) -> None:
    """Korrigiert Datum, Art oder Notiz; was nicht genannt ist, bleibt.

    Eine Schaetzung hat weder Art noch Notiz -- an ihr aenderst du nur das Datum.
    Der naechste Termin der Person bleibt unberuehrt.
    """
    unbekannt = set(felder) - set(FELDER)
    if unbekannt:
        raise ValueError(f"Unbekannte Felder: {sorted(unbekannt)}")
    alt = _kontakt(con, nutzer_id, kontakt_id)
    if alt["art"] == SCHAETZUNG and (set(felder) - {"datum"}):
        raise EingabeFehler("An einer Schätzung lässt sich nur das Datum ändern.")
    werte: dict[str, str | None] = {}
    if "datum" in felder:
        werte["datum"] = _tag(felder["datum"], personen.heute(con, nutzer_id))
    if "art" in felder:
        werte["art"] = _art(felder["art"])
    if "notiz" in felder:
        werte["notiz"] = _notiz(felder["notiz"])
    if not werte:
        return
    zuweisung = ", ".join(f"{spalte} = ?" for spalte in werte)
    con.execute(f"UPDATE kontakt SET {zuweisung} WHERE id = ? AND nutzer_id = ?",
                (*werte.values(), kontakt_id, nutzer_id))
    con.commit()


def loeschen(con: sqlite3.Connection, nutzer_id: int, kontakt_id: int) -> int:
    """Loescht den Kontakt und gibt die Nummer seiner Person zurueck."""
    person_id = _kontakt(con, nutzer_id, kontakt_id)["person_id"]
    con.execute("DELETE FROM kontakt WHERE id = ? AND nutzer_id = ?", (kontakt_id, nutzer_id))
    con.commit()
    return person_id


def liste(con: sqlite3.Connection, nutzer_id: int, person_id: int) -> list[sqlite3.Row]:
    """Zuletzt besprochen: die Kontakte der Person, juengster zuerst."""
    if personen.laden(con, nutzer_id, person_id) is None:
        raise NichtGefunden(f"Person {person_id}")
    return con.execute(
        "SELECT * FROM kontakt WHERE person_id = ? AND nutzer_id = ? "
        "ORDER BY datum DESC, id DESC", (person_id, nutzer_id)).fetchall()


def suchen(con: sqlite3.Connection, nutzer_id: int, text: str, *,
           person_id: int | None = None, art: str | None = None) -> list[sqlite3.Row]:
    """Die Kontakte, deren Notiz `text` enthaelt, juengster zuerst -- ueber alle Personen.

    Gross- und Kleinschreibung zaehlen nicht (`casefold` statt SQL: `LIKE` kennt nur
    ASCII). Aktive und archivierte Personen; jede Zeile traegt dazu `person_name` und
    `person_archiviert_am`. `person_id` und `art` schraenken ein. Eine Schaetzung hat
    keine Notiz und wird nie gefunden.
    """
    begriff = str(text or "").strip().casefold()
    if not begriff:
        raise EingabeFehler("Gib einen Suchtext ein.")
    bedingungen, werte = ["k.nutzer_id = ?", "k.notiz IS NOT NULL"], [nutzer_id]
    if person_id is not None:
        if personen.laden(con, nutzer_id, person_id) is None:
            raise NichtGefunden(f"Person {person_id}")
        bedingungen.append("k.person_id = ?")
        werte.append(person_id)
    if art is not None:
        bedingungen.append("k.art = ?")
        werte.append(_art(art))
    zeilen = con.execute(
        "SELECT k.*, p.name AS person_name, p.archiviert_am AS person_archiviert_am "
        "FROM kontakt k JOIN person p ON p.id = k.person_id AND p.nutzer_id = k.nutzer_id "
        f"WHERE {' AND '.join(bedingungen)} ORDER BY k.datum DESC, k.id DESC", werte).fetchall()
    return [z for z in zeilen if begriff in z["notiz"].casefold()]


def alle_notizen(con: sqlite3.Connection, nutzer_id: int) -> list[tuple[int, str]]:
    """(Person, Notiz) aller Touchpoints mit Notiz, juengste zuerst."""
    return [(z["person_id"], z["notiz"]) for z in con.execute(
        "SELECT person_id, notiz FROM kontakt WHERE nutzer_id = ? AND notiz IS NOT NULL "
        "ORDER BY datum DESC, id DESC", (nutzer_id,))]


def letzter_kontakt(con: sqlite3.Connection, nutzer_id: int, person_id: int) -> dt.date | None:
    """Das Datum des juengsten Kontakts, oder `None`."""
    zeile = con.execute(
        "SELECT MAX(datum) AS datum FROM kontakt WHERE person_id = ? AND nutzer_id = ?",
        (person_id, nutzer_id)).fetchone()
    return dt.date.fromisoformat(zeile["datum"]) if zeile["datum"] else None


def letzte_notizen(con: sqlite3.Connection, nutzer_id: int) -> dict[int, str]:
    """Je Person die Notiz des juengsten Kontakts, der eine hat -- fuer die Zeile der Liste.

    Eine Schaetzung hat nie eine Notiz und zaehlt deshalb nicht.
    """
    notizen: dict[int, str] = {}
    for zeile in con.execute(
            "SELECT person_id, notiz FROM kontakt WHERE nutzer_id = ? AND notiz IS NOT NULL "
            "AND art != ? ORDER BY datum DESC, id DESC", (nutzer_id, SCHAETZUNG)):
        notizen.setdefault(zeile["person_id"], zeile["notiz"])
    return notizen


def mit_echtem_kontakt(con: sqlite3.Connection, nutzer_id: int) -> set[int]:
    """Die Personen mit mindestens einem Kontakt, der keine Schaetzung ist."""
    return {z["person_id"] for z in con.execute(
        "SELECT DISTINCT person_id FROM kontakt WHERE nutzer_id = ? AND art != ?",
        (nutzer_id, SCHAETZUNG))}
