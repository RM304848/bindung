"""Von der eigenen Anmeldung zu zugang: bestehende Nutzer, Passwoerter und Daten bleiben."""

from __future__ import annotations

import hashlib
import sqlite3

import pytest
from fastapi.testclient import TestClient

from bindung import db, pfade

from .conftest import bremse_loesen


def _scrypt(passwort: str) -> str:
    salz = b"0123456789abcdef"
    roh = hashlib.scrypt(passwort.encode(), salt=salz, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${2**14}$8$1${salz.hex()}${roh.hex()}"


@pytest.fixture
def altbestand(daten):
    """Eine Datenbank, wie sie vor diesem Release war: Version 2, zwei Nutzer, Daten, Sitzung."""
    daten.mkdir(parents=True)
    con = sqlite3.connect(pfade.DB_PATH)
    con.executescript((db.SCHEMA).read_text(encoding="utf-8"))
    con.executescript(db.MIGRATIONEN[0])
    con.execute("INSERT INTO schema_version (version) VALUES (2)")
    con.executescript(
        "CREATE TABLE sitzung (id INTEGER PRIMARY KEY, nutzer_id INTEGER NOT NULL REFERENCES "
        "nutzer (id) ON DELETE CASCADE, token_hash TEXT NOT NULL UNIQUE, erstellt_am TEXT, "
        "laeuft_ab_am TEXT NOT NULL);")
    for nummer, name in ((1, "Anna"), (2, "Ben")):
        con.execute("INSERT INTO nutzer (id, name, passwort_hash, kalender_token) "
                    "VALUES (?, ?, ?, ?)",
                    (nummer, name, _scrypt(f"passwort-{name}"), f"tok{name}"))
        con.execute("INSERT INTO person (nutzer_id, name) VALUES (?, ?)",
                    (nummer, f"Person von {name}"))
    con.execute("INSERT INTO sitzung (nutzer_id, token_hash, laeuft_ab_am) "
                "VALUES (1, 'abc', '2999-01-01T00:00:00Z')")
    con.commit()
    con.close()
    return daten


def test_nutzer_bekommen_eine_zugang_id_und_die_daten_bleiben(altbestand):
    con = db.verbinden()
    zeilen = con.execute("SELECT id, name, zugang_id, kalender_token FROM nutzer ORDER BY id"
                         ).fetchall()
    assert [z["name"] for z in zeilen] == ["Anna", "Ben"]
    assert all(len(z["zugang_id"]) == 36 for z in zeilen)
    assert zeilen[0]["zugang_id"] != zeilen[1]["zugang_id"]
    assert [z["kalender_token"] for z in zeilen] == ["tokAnna", "tokBen"]
    assert [(p["nutzer_id"], p["name"]) for p in con.execute("SELECT * FROM person ORDER BY id")
            ] == [(1, "Person von Anna"), (2, "Person von Ben")]


def test_zugang_kennt_dieselben_menschen_mit_rollen(altbestand):
    from bindung import konten

    db.verbinden().close()
    z = konten.zugang()
    nutzer = {u.name: u for u in z.users.list()}
    assert set(nutzer) == {"Anna", "Ben"}
    assert nutzer["Anna"].roles == {"user", "admin"}      # die aelteste: auch Verwalterin
    assert nutzer["Ben"].roles == {"user"}
    assert z.mode == "local"                              # kein Startbildschirm fuer Bestand


def test_altes_passwort_gilt_weiter_und_wird_argon2(altbestand):
    from bindung.web.server import bauen

    db.verbinden().close()
    with TestClient(bauen(), follow_redirects=False) as c:
        falsch = c.post("/anmeldung", data={"name": "Anna", "password": "falsches-passwort"})
        assert falsch.status_code == 401
        bremse_loesen(c.app)
        ok = c.post("/anmeldung", data={"name": "Anna", "password": "passwort-Anna"})
        assert ok.status_code == 303
        assert c.get("/").status_code == 200
    con = sqlite3.connect(pfade.DB_PATH)
    (hash_,) = con.execute("SELECT password_hash FROM zugang_user WHERE name = 'Anna'").fetchone()
    assert hash_.startswith("$argon2")


def test_alte_sitzungen_enden_und_alte_hashes_sind_weg(altbestand):
    con = db.verbinden()
    spalten = [s["name"] for s in con.execute("PRAGMA table_info(nutzer)")]
    assert "passwort_hash" not in spalten
    assert con.execute("SELECT name FROM sqlite_master WHERE name = 'sitzung'").fetchone() is None


def test_vorher_liegt_eine_sicherung_mit_den_alten_hashes(altbestand):
    db.verbinden().close()
    dateien = list(pfade.SICHERUNG_DIR.glob("bindung-vor-zugang-*.db"))
    assert len(dateien) == 1
    alt = sqlite3.connect(dateien[0])
    assert alt.execute("SELECT COUNT(*) FROM nutzer").fetchone()[0] == 2
    assert alt.execute("SELECT passwort_hash FROM nutzer WHERE id = 1").fetchone()[0
           ].startswith("scrypt$")


def test_zweiter_start_aendert_nichts(altbestand):
    db.verbinden().close()
    con = db.verbinden()
    vorher = con.execute("SELECT id, zugang_id FROM nutzer ORDER BY id").fetchall()
    con.close()
    con = db.verbinden()
    assert con.execute("SELECT id, zugang_id FROM nutzer ORDER BY id").fetchall() == vorher
    assert len(list(pfade.SICHERUNG_DIR.glob("bindung-vor-zugang-*.db"))) == 1


def test_frische_datenbank_hat_keine_nutzer_und_keinen_modus(daten):
    from bindung import konten

    con = db.verbinden()
    assert con.execute("SELECT COUNT(*) FROM nutzer").fetchone()[0] == 0
    assert konten.zugang().mode is None
    assert not pfade.SICHERUNG_DIR.exists()


def test_scheitert_die_uebernahme_bleibt_alles_wie_es_war(altbestand, monkeypatch):
    """Ein Fehler mitten drin: keine halbe Datenbank, die alten Hashes bleiben."""
    from bindung import konten

    def kaputt(con):
        raise RuntimeError("Stromausfall")

    monkeypatch.setattr(konten, "uebernehmen", kaputt)
    with pytest.raises(RuntimeError):
        db.verbinden()
    roh = sqlite3.connect(pfade.DB_PATH)
    assert roh.execute("SELECT passwort_hash FROM nutzer WHERE id = 1").fetchone()[0
           ].startswith("scrypt$")
    assert roh.execute("SELECT version FROM schema_version").fetchone()[0] == 2
