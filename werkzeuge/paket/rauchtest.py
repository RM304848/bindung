"""Startet die gebaute App und prueft, dass sie wirklich laeuft.

    python werkzeuge/paket/rauchtest.py "dist/Bindung.app/Contents/MacOS/Bindung"

In einem leeren Datenordner, ohne Browser: antwortet sie, richtet sie den ersten Nutzer ein,
zeigt sie ihre Seiten, liefert sie Manifest, Service Worker, Stylesheet und Symbole, laesst
sie sich beenden, antwortet `Bindung mcp` mit Werkzeugen und Glossar? Einer App, der eine
Vorlage oder eine Datei fehlt, sieht man das beim Start nicht an -- sie stuerzt erst bei der
ersten Seite.

Die Menueleiste bleibt an: so wird auch geprueft, dass AppKit in der App steckt. Auf einem
Rechner ohne Bildschirm (ssh) hilft `BINDUNG_KEINE_MENUELEISTE=1` in der Umgebung.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def _freier_port() -> int:
    """Ein Port, auf dem gerade niemand lauscht: feste Nummern stoessen auf dem Heimserver
    mit anderen Apps zusammen (8797 Horizon, 8798 Aufstieg)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


#: Der Port der gebauten App und der von `bindung serve`, den sie nicht belegen darf.
PORT, SERVE_PORT = _freier_port(), _freier_port()
BASIS = f"http://127.0.0.1:{PORT}"
NAME, PASSWORT = "Rauchtest", "rauchtest-passwort"


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


_OEFFNER = urllib.request.build_opener(_KeineUmleitung)


def _holen(pfad: str, *, methode: str = "GET", daten: dict | None = None,
           cookie: str = "") -> tuple[int, dict, bytes]:
    """(Status, Kopfzeilen, Inhalt); Umleitungen werden nicht verfolgt, sondern gemeldet."""
    anfrage = urllib.request.Request(
        BASIS + pfad, method=methode, headers={"Cookie": cookie} if cookie else {},
        data=urllib.parse.urlencode(daten).encode() if daten is not None else None)
    try:
        with _OEFFNER.open(anfrage, timeout=15) as antwort:
            return antwort.status, dict(antwort.headers), antwort.read()
    except urllib.error.HTTPError as fehler:
        return fehler.code, dict(fehler.headers), fehler.read()


def _fehler(text: str) -> None:
    sys.exit(f"FEHLER: {text}")


def _erwarte(bedingung: bool, text: str) -> None:
    if not bedingung:
        _fehler(text)


def pruefen() -> int:
    """Alle Pruefungen gegen die laufende App; gibt die Zahl der Pruefungen zurueck."""
    n = 0

    def ok(bedingung: bool, text: str) -> None:
        nonlocal n
        _erwarte(bedingung, text)
        n += 1

    status, kopf, _ = _holen("/healthz")
    ok(status == 200, f"/healthz: {status}")
    # Erster Start: noch keine Anmeldeart gewaehlt, alles fuehrt zum Startbildschirm (zugang).
    status, kopf, _ = _holen("/")
    ok(status == 303 and kopf.get("location", "").startswith("/einrichten"), f"/: {status}")
    status, _, text = _holen("/einrichten")
    ok(status == 200 and "Willkommen" in text.decode(), f"/einrichten: {status}")
    status, _, _ = _holen("/einrichten", methode="POST",
                          daten={"mode": "local", "name": NAME, "password": PASSWORT})
    ok(status == 303, f"Einrichten: {status}")
    status, kopf, _ = _holen("/anmeldung", methode="POST",
                             daten={"name": NAME, "password": PASSWORT})
    ok(status == 303 and "set-cookie" in {k.lower() for k in kopf}, f"Anmelden: {status}")
    cookie = kopf.get("Set-Cookie", kopf.get("set-cookie", "")).split(";")[0]
    # Danach ist der Startbildschirm zu: die Anmeldeart ist gewaehlt.
    ok(_holen("/einrichten")[0] in (303, 403), "/einrichten blieb offen")

    status, _, seite = _holen("/", cookie=cookie)
    html = seite.decode("utf-8", "replace")
    ok(status == 200 and "Traceback" not in html, f"/: {status}")
    ok("data-beenden" in html, "Der Knopf Beenden fehlt.")
    for pfad in ("/?karte=aufmerksamkeit", "/einstellungen", "/?suche=anna"):
        status, _, text = _holen(pfad, cookie=cookie)
        ok(status == 200 and b"Traceback" not in text, f"{pfad}: {status}")

    # Stylesheet und Skripte mit Fingerabdruck, Symbole, Manifest, Service Worker.
    for muster, art in ((r'href="(/statisch/bindung\.css\?v=[0-9a-f]{10})"', "text/css"),
                        (r'href="(/gefuehl/static/[^"]+\.css[^"]*)"', "text/css"),
                        (r'src="(/statisch/bindung\.js\?v=[0-9a-f]{10})"', "javascript"),
                        (r'href="(/statisch/symbol\.svg\?v=[0-9a-f]{10})"', "image/svg"),
                        (r'rel="apple-touch-icon" href="(/statisch/symbol-180\.png\?v=\w{10})"',
                         "image/png")):
        treffer = re.search(muster, html)
        ok(treffer is not None, f"Kopfzeile fehlt: {muster}")
        status, kopf, _ = _holen(treffer.group(1))
        ok(status == 200 and art in kopf.get("content-type", ""),
           f"{treffer.group(1)}: {status} {kopf.get('content-type')}")

    treffer = re.search(r'rel="manifest" href="(/manifest\.webmanifest(?:\?v=[0-9a-f]+)?)"', html)
    ok(treffer is not None, "Der Link auf das Manifest fehlt.")
    status, kopf, inhalt = _holen("/manifest.webmanifest")   # ohne Sitzung: offen
    ok(status == 200 and "manifest+json" in kopf.get("content-type", ""), f"Manifest: {status}")
    manifest = json.loads(inhalt)
    ok(manifest["name"] == "Bindung" and manifest["display"] == "standalone", "Manifest falsch")
    for symbol in manifest["icons"]:
        status, kopf, _ = _holen(symbol["src"])
        ok(status == 200, f"Symbol {symbol['src']}: {status}")
    status, kopf, inhalt = _holen("/sw.js")
    ok(status == 200 and "javascript" in kopf.get("content-type", "") and b"push" in inhalt,
       f"/sw.js: {status}")

    # Beenden braucht die Sitzung; fremder Ursprung wird abgelehnt.
    ok(_holen("/api/beenden", methode="POST", daten={})[0] == 303, "Beenden ohne Sitzung")
    return n


def mcp_pruefen(programm: Path, umgebung: dict) -> int:
    """`Bindung mcp` aus der App: Handshake, Werkzeuge, ein Eintrag, das Glossar."""
    zeilen = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "rauchtest", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "person_anlegen", "arguments": {"name": "Rita Rauch"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "touchpoint_eintragen",
                    "arguments": {"person": "Rita Rauch", "art": "treffen"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "resources/read",
         "params": {"uri": "bindung://glossar"}},
    ]
    lauf = subprocess.run([str(programm), "mcp", "--nutzer", NAME], env=umgebung,
                          input="".join(json.dumps(z) + "\n" for z in zeilen),
                          capture_output=True, text=True, timeout=60)
    _erwarte(lauf.returncode == 0, f"Bindung mcp: {lauf.returncode}\n{lauf.stderr}")
    antworten = {a["id"]: a for a in map(json.loads, lauf.stdout.splitlines())}
    _erwarte(sorted(antworten) == [1, 2, 3, 4, 5], f"Bindung mcp antwortet: {lauf.stdout[:500]}")
    _erwarte(antworten[1]["result"]["serverInfo"]["name"] == "bindung", "MCP-Handshake")
    werkzeuge = {w["name"] for w in antworten[2]["result"]["tools"]}
    _erwarte({"person_anlegen", "touchpoint_eintragen", "wer_wartet"} <= werkzeuge,
             f"MCP-Werkzeuge: {werkzeuge}")
    for nummer in (3, 4):
        _erwarte(antworten[nummer]["result"]["isError"] is False,
                 f"MCP-Aufruf {nummer}: {antworten[nummer]}")
    glossar = antworten[5].get("result", {}).get("contents", [{}])[0].get("text", "")
    _erwarte("Touchpoint" in glossar, f"Glossar fehlt in der App: {antworten[5]}")
    return 6


def main() -> None:
    programm = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        daten = Path(tmp) / "daten"
        umgebung = {**os.environ, "BINDUNG_DATEN": str(daten), "BINDUNG_KEIN_BROWSER": "1",
                    "BINDUNG_APP_PORT": str(PORT), "BINDUNG_PORT": str(SERVE_PORT),
                    "BINDUNG_TAGESAUFGABE": "0"}
        lauf = subprocess.Popen([str(programm)], env=umgebung, cwd=tmp,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            zuletzt = "keine Antwort"
            for _ in range(120):
                try:
                    status, _, text = _holen("/healthz")
                    if status == 200 and json.loads(text).get("app") == "Bindung":
                        break
                    zuletzt = f"{status}: {text[:200]!r}"
                except (OSError, ValueError) as fehler:
                    zuletzt = repr(fehler)
                if lauf.poll() is not None:
                    sys.exit(f"Die App hat sich beendet ({lauf.returncode}).\n"
                             + lauf.stdout.read().decode("utf-8", "replace"))
                time.sleep(0.5)
            else:
                sys.exit(f"Die App kam nicht hoch. Zuletzt: {zuletzt}")
            zahl = pruefen()
            _erwarte((daten / "bindung.db").exists(), "Die Datenbank liegt nicht im Datenordner.")
            # Beenden braucht eine Sitzung; `pruefen` gibt ihren Cookie nicht heraus: neu anmelden.
            status, kopf, _ = _holen("/anmeldung", methode="POST",
                                     daten={"name": NAME, "password": PASSWORT})
            cookie = kopf.get("Set-Cookie", kopf.get("set-cookie", "")).split(";")[0]
            _erwarte(status == 303 and cookie, f"Anmeldung: {status}")
            _erwarte(_holen("/api/beenden", methode="POST", daten={}, cookie=cookie)[0] == 200,
                     "Beenden wurde abgelehnt.")
            lauf.wait(timeout=15)
            # Der Bot-Zugang aus derselben App, auf denselben Daten (der Nutzer von eben).
            zahl += mcp_pruefen(programm, umgebung)
            print(f"Rauchtest bestanden: {zahl} Pruefungen, beendet mit {lauf.returncode}.")
        finally:
            if lauf.poll() is None:
                lauf.kill()
                print(lauf.stdout.read().decode("utf-8", "replace"))


if __name__ == "__main__":
    main()
