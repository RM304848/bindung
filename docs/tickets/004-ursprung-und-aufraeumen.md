# 004: Schreiben nur vom eigenen Ursprung, Aufräumen nach der Durchsicht

Status: **umgesetzt** (angelegt und umgesetzt 15.12.2026). Umsetzung durch Haiku, Prüfung durch Opus.

Opus hat den Code am 15.12.2026 durchgesehen. Die Daten sind je Nutzer sauber getrennt, Ruff
ist ohne Funde, die Tests sind grün (1108). Ein echter Fehler und einige Aufräumarbeiten
bleiben. Keine Migration, keine Änderung an Vorlagen oder Texten.

## 1. Schreibende Anfragen nur vom eigenen Ursprung (Fehler)

Von 27 schreibenden Routen prüfen nur `/api/beenden` und die Push-Routen von `melden` den
Ursprung (`basis.nur_eigener_ursprung`). Die anderen 25 nehmen eine Anfrage einer fremden Seite
an. Nachgestellt: `POST /personen` mit `Origin: https://boese.example` legt eine Person an
(200), `POST /einstellungen/kalender/neu` ersetzt die Kalenderadresse. Das Cookie von zugang ist
`SameSite=Lax` und schützt gegen fremde Websites, aber nicht gegen andere Adressen unter
derselben Domain (andere Apps, SplitPro, Pocket ID) und gar nicht ohne Anmeldung (Modus
„kein Login“ auf 127.0.0.1). Am schwersten wiegt `POST /einstellungen/zugang/modus`.

- Jede schreibende Route (POST, PUT, PATCH, DELETE) hängt an `basis.nur_eigener_ursprung`. Am
  einfachsten auf Ebene des Routers: `router = APIRouter(dependencies=[Depends(...)])` gilt für
  alle Routen des Routers, also auch für GET. Das stört nicht: ein GET der eigenen Seite schickt
  kein fremdes `Origin`. Trotzdem lieber je schreibender Route
  `dependencies=SCHREIBEN` mit `SCHREIBEN = [Depends(basis.nur_eigener_ursprung)]` (wie in
  Horizon), damit offene GETs wie `/kalender/<geheimnis>.ics` unberührt bleiben.
- Ein Test (`tests/test_ursprung.py`) geht über alle Routen der App (`app.routes`) und prüft:
  jede Route mit POST, PUT, PATCH oder DELETE hat die Abhängigkeit, ausser den Wegen von
  zugang (`/anmeldung`, `/einrichten`, `/abmelden`, `/auth/*`), die zugang selbst regelt. Dazu
  ein Beispiel echt: `POST /personen` mit fremdem `Origin` ist 403 und legt nichts an, mit dem
  eigenen Host ist es wie bisher.

## 2. Aufräumen

1. **Leerer Design-Test.** `test_every_textarea_carries_the_hook` in `tests/test_design.py` wird
   46-mal übersprungen: die Regel `textarea_mit_attribut` ging mit dem Diktieren (Commit
   208021c). Den Test und die Art `textarea_mit_attribut` in der Liste der bekannten Arten
   entfernen.
2. **Ungenutzter Code.**
   - `einstellungen.darstellung_speichern` (die Darstellung wohnt im Cookie von gefuehl).
     `DARSTELLUNGEN` bleibt, falls noch gelesen; sonst auch weg. Die Spalte
     `nutzer.darstellung` bleibt (CLAUDE.md).
   - `konten.rollen_von`.
   - `ansicht.stichtag_personen` und sein Test in `tests/test_web_stichtage.py`; in
     CLAUDE.md („Wo was liegt“, Zeile zu `ansicht.py`) den Verweis streichen.
3. **Transaktionen.** Das Muster `try: ... except Exception: con.rollback(); raise` und
   `con.commit()` steht 7-mal (5× `angehoerige.py`, `personen.py`, `kontakte.py`). Einmal nach
   `db.py` als Kontextmanager `db.transaktion(con)`: bei Erfolg `commit`, bei jeder Ausnahme
   `rollback` und weiterwerfen. Die sieben Stellen benutzen ihn. Das Verhalten bleibt gleich.
4. **`docs/tickets/README.md`** anlegen: je Ticket eine Zeile mit Nummer, Titel, Link, Status.

## Nicht hier

- Die offenen Wünsche zur Oberfläche (Spalten, Kopfzeile, mobil „+ Touchpoint“) und die
  zurückgestellten Tickets 001 und 003.
- Die Verweise auf `~/dev/_memory/bindung` in CLAUDE.md (Entscheidung des Besitzers).
- Release und CHANGELOG macht Opus danach.

## Fertig, wenn

- `.venv/bin/python -m pytest` grün, ohne übersprungene Design-Tests; Ruff ohne Funde.
- Der neue Ursprungs-Test schlägt fehl, wenn man einer schreibenden Route die Abhängigkeit
  nimmt.
