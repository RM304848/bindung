"""Gehen (access.md, Punkt 7): Export je Person, Loeschen nur auf ausdruecklichen Wunsch."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from bindung import cli, export, kontakte, konten, personen

from .conftest import PASSWORT


@pytest.fixture
def zwei(con):
    a = konten.anlegen(con, "Anna", PASSWORT)
    b = konten.anlegen(con, "Ben", PASSWORT)
    pa = personen.anlegen(con, a, "Annas Freundin")
    pb = personen.anlegen(con, b, "Bens Freund")
    kontakte.eintragen(con, b, pb, datum="2026-01-05", art="anruf", notiz="Bens Notiz")
    return a, b, pa, pb


def test_export_enthaelt_nur_die_eigenen_daten(con, zwei):
    a, b, *_ = zwei
    ben = json.dumps(export.fuer_nutzer(con, b), ensure_ascii=False)
    assert "Bens Freund" in ben and "Bens Notiz" in ben
    assert "Annas Freundin" not in ben
    anna = json.dumps(export.fuer_nutzer(con, a), ensure_ascii=False)
    assert "Bens" not in anna


def test_export_enthaelt_weder_hashes_noch_schluessel(con, zwei):
    _, b, *_ = zwei
    text = json.dumps(export.fuer_nutzer(con, b))
    for verboten in ("hash", "kalender_token", "schluessel", "endpoint", "scrypt", "argon2"):
        assert verboten not in text


def test_export_hat_alle_tabellen_mit_nutzerdaten(con):
    tabellen = {z[0] for z in con.execute(
        "SELECT m.name FROM sqlite_master m, pragma_table_info(m.name) p "
        "WHERE m.type = 'table' AND p.name = 'nutzer_id'")}
    nid = konten.anlegen(con, "Anna", PASSWORT)
    ergebnis = export.fuer_nutzer(con, nid)
    assert tabellen - export.AUSGENOMMEN <= set(ergebnis["tabellen"])


def test_konto_loeschen_entfernt_nur_dieses_konto_samt_daten(con, zwei):
    a, b, pa, pb = zwei
    konten.entfernen(con, b)
    assert personen.laden(con, b, pb) is None
    assert personen.laden(con, a, pa) is not None
    assert [u.name for u in konten.zugang().users.list()] == ["Anna"]


def test_der_letzte_verwalter_kann_nicht_entfernt_werden(con, zwei):
    a, *_ = zwei                                   # Anna: erste, also Verwalterin
    with pytest.raises(konten.KontoFehler, match="Verwalter"):
        konten.entfernen(con, a)


def test_cli_entfernen_verlangt_eine_exportdatei_und_den_namen(con, zwei, tmp_path):
    r = CliRunner().invoke(cli.app, ["nutzer", "entfernen", "Ben"], input="Ben\n")
    assert r.exit_code != 0 and "Export" in r.output
    ziel = tmp_path / "ben.json"
    r = CliRunner().invoke(cli.app, ["nutzer", "exportieren", "Ben", "--nach", str(ziel)])
    assert r.exit_code == 0 and "Bens Freund" in ziel.read_text()
    r = CliRunner().invoke(cli.app, ["nutzer", "entfernen", "Ben", "--export", str(ziel)],
                           input="falscher name\n")
    assert r.exit_code != 0
    assert any(u.name == "Ben" for u in konten.zugang().users.list())
    r = CliRunner().invoke(cli.app, ["nutzer", "entfernen", "Ben", "--export", str(ziel)],
                           input="Ben\n")
    assert r.exit_code == 0, r.output
    assert [u.name for u in konten.zugang().users.list()] == ["Anna"]


def test_die_alte_anmeldung_ist_weg():
    import importlib.util

    assert importlib.util.find_spec("bindung.auth") is None


def test_in_der_datenbank_steht_kein_passwort_mehr(con):
    spalten = {z["name"] for z in con.execute("PRAGMA table_info(nutzer)")}
    assert "passwort_hash" not in spalten
