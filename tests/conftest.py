"""Gemeinsamer Rahmen fuer alle Tests.

Kein Test darf die echten Daten beruehren -- weder lesen noch schreiben. Zwei
Sicherungen:

1. VOR dem ersten `import bindung` zeigt `BINDUNG_DATEN` (und HOME) in einen
   Wegwerfordner. `pfade.py` liest die Wurzel beim Import; wer sie zu spaet
   umstellt, hat schon den echten Ordner gebunden.
2. Jeder Test bekommt zusaetzlich seinen EIGENEN Datenordner (`daten`,
   autouse): die Konstanten in `pfade` werden umgebogen. Module lesen sie zur
   Laufzeit als `pfade.X` (CLAUDE.md), deshalb genuegt das.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

_SITZUNG = Path(tempfile.mkdtemp(prefix="bindung-sitzung-"))
atexit.register(shutil.rmtree, _SITZUNG, ignore_errors=True)
(_SITZUNG / "heim").mkdir()
os.environ["BINDUNG_DATEN"] = str(_SITZUNG / "daten")
os.environ.update(HOME=str(_SITZUNG / "heim"), APPDATA=str(_SITZUNG / "heim" / "appdata"),
                  XDG_DATA_HOME=str(_SITZUNG / "heim" / "share"),
                  USERPROFILE=str(_SITZUNG / "heim"))
# Die Tagesaufgabe darf in Tests nicht von selbst laufen (echte Uhr, echte Abos).
os.environ["BINDUNG_TAGESAUFGABE"] = "0"
for _name in ("BINDUNG_SICHER", "BINDUNG_HOST", "BINDUNG_PORT", "BINDUNG_PUSH_KONTAKT"):
    os.environ.pop(_name, None)

import pytest  # noqa: E402
from argon2 import PasswordHasher  # noqa: E402
from zugang import passwords as _zugang_passwoerter  # noqa: E402

from bindung import konten, pfade  # noqa: E402

PASSWORT = "geheimes-passwort"

# argon2 mit Absicht billig: in den Tests wuerde es die Laufzeit vervielfachen. Die Form des
# Hashes (`$argon2id$...`) bleibt dieselbe.
_zugang_passwoerter._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
_zugang_passwoerter._DUMMY = _zugang_passwoerter._hasher.hash("dummy-password-for-timing")


@pytest.fixture(autouse=True)
def daten(tmp_path, monkeypatch) -> Path:
    """Ein leerer Datenordner nur fuer diesen Test."""
    wurzel = tmp_path / "daten"
    monkeypatch.setattr(pfade, "DATEN", wurzel)
    monkeypatch.setattr(pfade, "DB_PATH", wurzel / "bindung.db")
    monkeypatch.setattr(pfade, "VAPID_PATH", wurzel / "vapid.json")
    monkeypatch.setattr(pfade, "SICHERUNG_DIR", wurzel / "sicherung")
    konten.vergessen()
    return wurzel


@pytest.fixture
def con(daten):
    """Eine Verbindung zur leeren Datenbank dieses Tests."""
    from bindung import db

    verbindung = db.verbinden()
    yield verbindung
    verbindung.close()


@pytest.fixture
def nutzer(con) -> str:
    """Ein erfundener Nutzer; gibt seinen Namen zurueck."""
    konten.anlegen(con, "Beispiel", PASSWORT)
    return "Beispiel"


@pytest.fixture
def client(nutzer):
    """Ein Testclient ohne Anmeldung (es gibt einen Nutzer, also gilt "eigene Passwoerter")."""
    from fastapi.testclient import TestClient

    from bindung.web.server import bauen

    with TestClient(bauen(), follow_redirects=False) as c:
        yield c


def bremse_loesen(app) -> None:
    """Die Wartezeit nach falschen Passwoertern zuruecksetzen (sie lebt im Speicher von zugang)."""
    app.state.zugang._throttle._entries.clear()


@pytest.fixture
def angemeldet(client, nutzer):
    """Ein Testclient mit gueltiger Sitzung."""
    antwort = client.post("/anmeldung", data={"name": nutzer, "password": PASSWORT})
    assert antwort.status_code == 303
    return client
