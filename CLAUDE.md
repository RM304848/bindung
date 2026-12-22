# bindung

Web-App, um den Kontakt zu den Menschen zu halten, die einem wichtig sind:
Python 3.12, SQLite, Typer-CLI `bindung`, FastAPI + Jinja2 (serverseitig
gerendert, HTMX fuer Teilaktualisierungen), Oberflaeche aus dem gemeinsamen
Paket `gefuehl` (Shell, Komponenten, Dunkel/Hell/System). Auf dem Telefon eine
Leiste unten mit vier Bereichen, am Computer die Seitenleiste des Shells;
Liste mit drei Karten und Personenseite nebeneinander. Die vier Bereiche sind Personen, Diese Woche, Touchpoint, + Kontakt; Einstellungen stehen im Konto-Menue. Mehrere Nutzer mit eigener Anmeldung.
Start: `.venv/bin/bindung serve`, dann http://127.0.0.1:8785.

**`PLAN.md` ist die Vorgabe, `CONTEXT.md` das Vokabular.** Aendert sich eine
Entscheidung, wird der Plan im selben Schritt angepasst (Abschnitt 13). Der
Code benutzt die Woerter aus `CONTEXT.md` und keine anderen fuer dieselbe
Sache (Person, Kontakt, Zustand, Stichtag ...).

## Feste Rahmen

- Die Daten bleiben auf dem eigenen Server. Nichts geht irgendwohin, ausser
  der Web-Push-Nachricht an den Push-Dienst des Browsers (nur der Text der
  Tagesmeldung).
- Der MCP-Zugang (`bindung mcp`, `docs/mcp.md`) oeffnet keinen Port: er spricht ueber
  stdin/stdout mit dem Client, der ihn startet. Er geht nur ueber die Funktionen der
  Seiten, nie ueber SQL, und handelt fuer genau einen Nutzer. Was ein Werkzeug
  zurueckgibt, sieht das Modell des Clients (auch Notizen); stdout gehoert dem Protokoll.
- Keine KI zur Laufzeit, mit einer Ausnahme: die Suche in den Touchpoint-Notizen
  nach Bedeutung (`bindung/suche.py`, ein Einbettungsmodell im Image, rechnet auf dem
  eigenen Server). Faelligkeit, Tagesmeldung und Kalender kommen aus festen Regeln.
  Sonst schreibt KI nur Code.
- Keine echten Menschen im Repository: keine echten Namen, Firmen,
  Telefonnummern oder Notizen in Code, Tests, Vorlagen oder Bildschirmfotos.
  Testdaten sind erfunden. Das Repository ist oeffentlich.
- Module bauen Pfade nicht selbst, sondern lesen sie aus `bindung/pfade.py`
  (`pfade.DB_PATH`, `pfade.VAPID_PATH`, `pfade.SICHERUNG_DIR`) -- als Attribut
  des Moduls, nicht per `from ... import`, damit ein Test sie umbiegen kann.
  Die Wurzel ist der Datenordner (`bindung ort`), `BINDUNG_DATEN` stellt ihn
  um. `tests/test_pfade.py` haelt die Zahl der eigenen Pfade auf null.
- Containertauglich von Anfang an: `BINDUNG_HOST` (Vorgabe `127.0.0.1`),
  `BINDUNG_PORT` (Vorgabe `8785`), `BINDUNG_SICHER=1` sagt der Seite "Adresse zum Kopieren", dass https davorsteht (das Cookie von zugang wird mit `BINDUNG_PUBLIC_URL=https://...` `Secure`), `BINDUNG_PUSH_KONTAKT` ist der `sub` der Push-Schluessel
  (optional; Vorgabe die oeffentliche Adresse, ohne beides wird nichts gesendet), `BINDUNG_TAGESAUFGABE=0` schaltet die
  Tagesaufgabe aus. Nichts im Code darf einen Mac voraussetzen; nur die Mac-App
  (`starter.py`, `menueleiste.py`, `werkzeuge/paket/`) darf es, und sie importiert
  AppKit erst, wo sie es braucht. Die Mac-App liest `BINDUNG_APP_PORT` (Vorgabe
  `8788`), `BINDUNG_KEIN_BROWSER=1` und `BINDUNG_KEINE_MENUELEISTE=1`.
- Jede Tabelle mit Nutzerdaten traegt `nutzer_id`, jede Abfrage filtert danach.
  Es gibt keine Sicht ueber Nutzer hinweg.
- Zeiten stehen als UTC-Text in der Datenbank, Tage als ISO-Tag in der
  Zeitzone des Nutzers (Vorgabe Europe/Berlin).
- Eine Schemaaenderung ist ein neuer Eintrag in `db.MIGRATIONEN` (SQL-Text oder eine Funktion; eine Funktion laeuft in einer Transaktion), nicht eine
  Aenderung an `schema.sql` allein.
- Code, Kommentare, Vorlagen, CLI-Text und Commit-Nachrichten sind deutsch;
  im Code ASCII-Umlaute (ae/oe/ue), in Vorlagen und Oberflaechentexten echte.
- Das Wort der Oberflaeche fuer einen Kontakt ist **Touchpoint** (`CONTEXT.md`);
  im Code heisst er weiter `kontakt` (Tabelle, Modul `kontakte`, Routen, CSS).
  Das ist die einzige gewollte Trennung zwischen Oberflaechen- und Codewort.
- Die Darstellung (Dunkel, Hell, System) wohnt im Cookie `gefuehl` und im Menue oben
  rechts, nicht mehr in `nutzer.darstellung` (die Spalte bleibt ungenutzt bis zu einer
  geprueften Migration). `bindung.css` enthaelt keine Farbwerte, nur gefuehls Tokens
  (`tests/test_design.py`). Texte der Oberflaeche in `bindung/web/texte/de.json`;
  `docs/design_conventions.yaml` verweist auf gefuehls Regeln.
- Jeder Release (Tag) bekommt vor dem Taggen einen Abschnitt in `CHANGELOG.md`,
  geschrieben fuer die Nutzer.

## Nutzer, Zugang und Eigentum (Regel fuer alle Apps)

Seit dem 01.12.2026 gilt fuer Nutzer, Zugang zu Apps und Eigentum an Daten
eine gemeinsame Regel fuer rezepte, Rezeptologie, Bindung und finctl:
`../homeserver/docs/access.md` (Repository `homeserver`). Kurz: ein
Anmeldedienst fuer alle Apps (OIDC), Gruppen `app-bindung-user`,
`-superuser`, `-admin`, Rechte addieren sich, jeder Datensatz gehoert einem
Nutzer oder einer Gruppe, nichts ist sichtbar, was nicht freigegeben ist.

Fuer Bindung heisst das (umgesetzt am 02.12.2026, Version 0.3.0):
- Die Anmeldung kommt aus dem Paket `zugang` (`vendor/`): drei Arten (ohne
  Anmeldung, eigene Passwoerter, Pocket ID per `BINDUNG_LOGIN=pocket-id`).
  `nutzer.zugang_id` ist zugangs UUID; Bindungs ganzzahlige `nutzer.id` bleibt der
  Schluessel der Daten (`nutzer_id`). Rollen: `user` und `admin`, kein `superuser`
  (Bindung teilt nichts). `admin` verwaltet, liest nie fremde Daten.
- Bindung haelt Menschen, die man kennt, nicht Konten. Bindung ist nicht mehr die
  Quelle dafuer, wer jemand in anderen Apps ist.
- Es gibt keine Sicht ueber Nutzer hinweg. Teilen mit einer Gruppe waere eine neue
  Entscheidung in `PLAN.md`, kein stiller Nebeneffekt.
- Jede Tabelle hat einen Besitzer (`nutzer_id`); `tests/test_zugriff.py` haelt das fest
  (SQLite kennt keine Row-Level-Security, das ersetzen Filter plus Zugriffsfunktion).
- zugang aktualisieren: neues Paket in `vendor/` legen, `SHA256SUMS` und die Version in
  `pyproject.toml` anpassen, `requirements.lock` neu erzeugen.
- gefuehl aktualisieren: genauso (Wheel in `vendor/`, `SHA256SUMS`, Pin in
  `pyproject.toml`); danach Tests und Sichtpruefung Dunkel/Hell, Telefon/Computer.
- melden aktualisieren: genauso (Wheel in `vendor/`, `SHA256SUMS`, Pin in
  `pyproject.toml`). Schluessel und Abos bleiben, weil `melden` dieselbe Datei und dasselbe Format liest.

## Wo was liegt

| Ort | Inhalt |
|---|---|
| `bindung/pfade.py` | die eine Wurzel und alle Pfade daraus |
| `bindung/db.py`, `schema.sql` | Verbindung (`verbinden()` ist der einzige Weg), Schema, Migrationen |
| `bindung/konten.py` | die Verbindung zu zugang: `zugang()`, Nutzerzeile je Anmeldung (`fuer_identitaet`), `anlegen`, `entfernen`, Uebernahme der alten Nutzer (Migration 3), Pruefung der alten scrypt-Hashes |
| `bindung/zugriff.py` | die eine Zugriffsfunktion `darf(identitaet, aktion, besitzer=)` und `nutzer_fuer`; verweigert ist die Vorgabe |
| `bindung/export.py` | alle Daten eines Nutzers als Dokument (Gehen, access.md Punkt 7) |
| `vendor/` | die gebauten Pakete `zugang`, `gefuehl`, `melden` (Wheels + `SHA256SUMS`); Docker installiert sie von dort |
| `bindung/personen.py` | Personen und Tags als Funktionen auf der Verbindung (Suche, Archiv, "Mehrere hinzufuegen") |
| `bindung/kontakte.py` | Kontakte als Funktionen: eintragen (loescht den naechsten Termin, keine Zukunft), `schaetzung_eintragen`, aendern, loeschen, Zuletzt besprochen, letzte Notizen, `suchen` (Text in den Notizen ueber alle Personen) |
| `bindung/angehoerige.py` | Angehoerige als Funktionen: anlegen, aendern, loeschen, verknuepfen und entknuepfen mit Gegenstueck (umgekehrte Rolle), Geburtstag als Stichtag mitgefuehrt, Auswahl der verknuepfbaren Personen |
| `bindung/stichtage.py` | Stichtage als Funktionen: Datum mit oder ohne Jahr (`bauen`, `pruefen`, `text_de`), `naechstes_vorkommen` (29. Februar), `im_vorlauf`, `Vorkommen` (Tage, Alter, Plakettentext) |
| `bindung/faelligkeit.py` | Faelligkeit und Zustand nach PLAN.md 6: reine Regeln (`zustand`, `faellig_am`, `kaelte_grenze`), `bindungen()` rechnet alle Personen in einer Abfrage, Karten, Sortierung, Worte (`vor_text`, `plakette`) |
| `bindung/kalender.py` | Kalender nach RFC 5545 von Hand: Bausteine (`maskieren`, `falten`, `ereignis`), `kalender_text` (Stichtage jaehrlich, „Melden bei“ mit Erinnerung), Kalenderadresse (`nutzer_zu_token`, `token_erneuern`, `pfad`) |
| `bindung/einstellungen.py` | Einstellungen des Nutzers: lesen, pruefen und speichern (Erinnern, Zeitzonen-Liste, Darstellung); Passwort in `auth.passwort_aendern` |
| `bindung/tagesmeldung.py` | die Tagesmeldung als reine Regeln: `bauen(con, nutzer_id, heute)` gibt Titel, Zeilen, Ziel (`/?karte=...`) und Nutzlast oder `None`; `hinweis` und `hinweis_wegklicken` (einmal am Tag, `digest_protokoll`) |
| `bindung/push.py` | duenne Schicht ueber `melden`: Tabelle anlegen (`tabelle_anlegen`), Schluessel (`schluessel`, `pfade.VAPID_PATH` im Datenordner, Modus 0600), Kontakt (`kontakt_ermitteln`: `BINDUNG_PUSH_KONTAKT`, sonst die oeffentliche Adresse), `senden` (Protokoll bei Fehlern, gibt `False` zurueck). Die Routen `/push/*` und Abos liegen in `melden`; Gründe und Zeitpunkte bleiben hier in `tagesaufgabe.py` |
| `bindung/tagesaufgabe.py` | `tick(con, jetzt)` (je Nutzer: Uhrzeit erreicht, Tag in `digest_protokoll` beansprucht, senden) und die Schleife im Server (`laufen()`, jede Minute); `BINDUNG_TAGESAUFGABE=0` schaltet sie aus, die Tests tun das |
| `bindung/cli.py` | Typer: `serve`, `app`, `mcp`, `ort`, `nutzer anlegen/passwort/liste/verknuepfen/exportieren/entfernen` |
| `bindung/mcp/protokoll.py` | MCP ueber stdio ohne Bibliothek (nach finctl): JSON-RPC 2.0, eine Zeile je Nachricht, `initialize`, `tools/list`, `tools/call`, `resources/list`, `resources/read`; ein Werkzeugfehler ist `isError`, stdout waehrend eines Aufrufs geht nach stderr; `laufen(ein, aus, nutzer)` |
| `bindung/mcp/werkzeuge.py` | die Werkzeuge (lesen: `personen_suchen`, `person`, `touchpoints_suchen`, `wer_wartet`, `diese_woche`, `tags`; schreiben: `person_anlegen`, `touchpoint_eintragen`, `profilnotiz_setzen`, `stichtag_anlegen`) und Ressourcen (`bindung://glossar`, `bindung://heute`); nur ueber die Funktionen der Seiten, nie SQL; `nutzer_waehlen`, `aufrufen`, `Meldung` |
| `bindung/starter.py` | die Mac-App und `bindung app`: Server auf `127.0.0.1:8788` ohne Neuladen, Browser oeffnen; antwortet dort schon Bindung, nur der Browser; laeuft `bindung serve` mit denselben Daten, bleibt die Tagesaufgabe aus; setzt `basis.BEENDEN` |
| `bindung/menueleiste.py` | Symbol in der Menueleiste (pyobjc, nur macOS): Bindung oeffnen, Datenordner zeigen, Beenden; Bild `statisch/symbol-menue.png` als Vorlage |
| `bindung/web/server.py` | `bauen()`: App und Tuer (fragt `z.require` und `zugriff.nutzer_fuer`); Anmeldung, Startbildschirm und Abmeldung kommen von zugang, mit Bindungs Seiten `login.html`, `setup.html`, `denied.html` |
| `bindung/web/basis.py` | die `Gefuehl`-Instanz (`gefuehl_fuer`), `seite()` (Seite im Shell), `texte()`, Bereiche und Manifest-Shortcuts, Verbindung und Nutzer der Anfrage, offene Pfade, Filter (`datum_de`, `vor_datum`), `BEENDEN`, `nur_eigener_ursprung` |
| `bindung/web/ansicht.py` | die Ansicht in der Adresse (`?tag=&filter=&karte=&suche=&person=`), Kontext fuer Seitenleiste, Karten und Liste, die Teile-Helfer (`antwort`, `aktualisierung`, `spalte_bauen`); `familie_teile` (Angehoerige und Stichtage zusammen neu zeichnen) |
| `bindung/web/routen/` | je Seitengruppe ein Router (`anwendung.py`: `/healthz`, `/manifest.webmanifest`, `POST /api/beenden` nur in der Mac-App; `personen.py`: Seite, Liste, Personenseite, Tags; `kontakte.py`: Blatt Kontakt eintragen, Personenwahl hinter „Touchpoint“, Zuletzt besprochen; `angehoerige.py`: Abschnitt Angehoerige und die Auswahl beim Verknuepfen; `stichtage.py`: Abschnitt Stichtage; `kalender.py`: `/kalender/<geheimnis>.ics` offen, `/kalender/herunterladen` mit Anmeldung; `einstellungen.py`: Seite `/einstellungen`, je Abschnitt ein Formular; `push.py`: `/push/schluessel`, `/push/abo`, `/push/test`, `/sw.js` offen, `/hinweis/weggeklickt`) |
| `bindung/web/vorlagen/` | Jinja-Vorlagen: `rahmen` (erweitert gefuehls `base.html`), `basis` (nur Anmeldeseiten vor dem Login), `start`, `einstellungen`; Teile mit `_` (`_seitenleiste`, `_liste`, `_listenkoerper`, `_zeile`, `_karten`, `_pane`, `_personenseite`, `_person_form`, `_mehrere`, `_personentags`, `_hinweis`, `_einstellung_benachrichtigungen`, `_kontaktlinks`, `_verlauf`, `_kontakt_blatt`, `_touchpoint_wahl`, `_touchpoint_personen`, `_faelligkeit`, `_angehoerige`, `_angehoeriger`, `_stichtage`, `_stichtag`, `_kandidaten`, `einstellungen` und `_einstellung_<abschnitt>` ...) |
| `bindung/web/statisch/` | `bindung.css` (nur Layout mit Tokens, keine Farben), `htmx.min.js`, `bindung.js` (Spalte auf dem Telefon, Blatt schliessen, Adresse kopieren, Kopfzeile nach HTMX-Tausch (`kopfAnpassen`), Beenden), `symbol.svg` und `symbol-*.png` (nur von `werkzeuge/symbole/erzeugen.py` geschrieben), `/statisch/melden/` (Block und Skript aus `melden`: `melden.js`, Vorlage `melden_block.html`); Push-Teil des Service Workers kommt aus `melden.sw_push_text()` in `/sw.js` |
| `docs/mcp.md` | Einrichtung von `bindung mcp` in Claude Desktop und anderen Clients, was der Bot darf |
| `werkzeuge/symbole/erzeugen.py` | die PNGs und das `.iconset` aus `symbol.svg` und der Palette, ohne Abhaengigkeit (`--iconset DIR` fuer die Mac-App) |
| `werkzeuge/paket/` | die Mac-App: `bauen.sh` (Symbol, PyInstaller, Rauchtest, `dist/Bindung-<Version>-mac.dmg`), `bindung.spec`, `start.py`, `rauchtest.py` |
| `werkzeuge/release_notes.py` | druckt den Abschnitt einer Version aus `CHANGELOG.md` fuer `gh release create --notes-file` |
| `docs/release.md` | die Schritte zum Veroeffentlichen eines Releases |
| `docs/design_conventions.yaml` | Regeln fuer die Oberflaeche, mit Grund; `tests/test_design.py` prueft sie |

## Tests

`.venv/bin/python -m pytest` -- alle gruen, vor jedem Commit. Jeder Test laeuft
in einem Wegwerf-Datenordner (`tests/conftest.py`); nichts davon beruehrt die
echten Daten.

`ruff` laeuft mit (`tests/test_lint.py`): null Funde, nicht "wenige". Was
geduldet wird, gehoert mit Begruendung in `[tool.ruff.lint]` in
`pyproject.toml`. Browser-Tests mit Playwright (spaeter) laufen allein, nicht
im Gesamtlauf.

Vor einer Aenderung an Vorlagen oder Stylesheet in
`docs/design_conventions.yaml` nachschlagen; eine neue Konvention kommt dort
hinein.

## Parallele Sessions
- Memory-Repo: `~/dev/_memory/bindung` (BOARD.md, DECISIONS.md, tasks/). Rollen: `/parallel-sessions plan|work|integrate`.
- Der Haupt-Checkout wird nicht von Hand bearbeitet (muss für `merge --ff-only` sauber bleiben).
