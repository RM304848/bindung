"""Die eine Zugriffsfunktion: verweigert ist die Vorgabe (docs: homeserver/docs/access.md)."""

from __future__ import annotations

import pytest
from zugang import Identity

from bindung import kontakte, konten, personen, zugriff

from .conftest import PASSWORT


def _ich(rollen, user_id="u-1"):
    return Identity(user_id, "x", None, frozenset(f"app-bindung-{r}" for r in rollen),
                    frozenset(rollen))


def test_eigene_daten_nur_fuer_den_eigenen_nutzer_mit_rolle_user():
    assert zugriff.darf(_ich({"user"}), "eigene_daten", besitzer="u-1")
    assert not zugriff.darf(_ich({"user"}), "eigene_daten", besitzer="u-2")


def test_ohne_rolle_user_gibt_es_keine_daten_auch_nicht_die_eigenen():
    assert not zugriff.darf(_ich(set()), "eigene_daten", besitzer="u-1")
    assert not zugriff.darf(_ich({"admin"}), "eigene_daten", besitzer="u-1")


def test_der_verwalter_liest_fremde_daten_nicht():
    assert not zugriff.darf(_ich({"user", "admin"}), "eigene_daten", besitzer="u-2")


def test_verwalten_braucht_die_rolle_admin():
    assert zugriff.darf(_ich({"admin"}), "verwalten")
    assert not zugriff.darf(_ich({"user"}), "verwalten")


def test_unbekannte_aktion_und_fehlender_besitzer_werden_verweigert():
    assert not zugriff.darf(_ich({"user", "admin"}), "alles_erlaubt")
    assert not zugriff.darf(_ich({"user", "admin"}), "eigene_daten", besitzer=None)
    assert not zugriff.darf(None, "verwalten")


def test_nutzer_fuer_liefert_nur_die_eigene_zeile(con):
    a = konten.anlegen(con, "Anna", PASSWORT)
    b = konten.anlegen(con, "Ben", PASSWORT)
    z = konten.zugang()
    idn = {u.name: u for u in z.users.list()}
    ident_ben = Identity(idn["Ben"].id, "Ben", None, frozenset(), frozenset({"user"}))
    zeile = zugriff.nutzer_fuer(con, ident_ben)
    assert zeile["id"] == b != a
    assert zugriff.nutzer_fuer(con, _ich({"admin"}, idn["Ben"].id)) is None


# ---- ueber die Seiten: A sieht B nie, auch der Verwalter nicht

@pytest.fixture
def zwei(con):
    """Anna (Verwalterin, weil die erste) und Ben, beide mit einer Person samt Notiz."""
    a = konten.anlegen(con, "Anna", PASSWORT)
    b = konten.anlegen(con, "Ben", PASSWORT)
    pa = personen.anlegen(con, a, name="Annas Freundin")
    pb = personen.anlegen(con, b, name="Bens Freund")
    kontakte.eintragen(con, b, pb, datum="2026-01-05", art="anruf", notiz="Bens geheime Notiz")
    return a, b, pa, pb


def _client(name):
    from fastapi.testclient import TestClient

    from bindung.web.server import bauen

    c = TestClient(bauen(), follow_redirects=False)
    assert c.post("/anmeldung", data={"name": name, "password": PASSWORT}).status_code == 303
    return c


@pytest.mark.parametrize("wer", ["Anna", "Ben"])
def test_fremde_person_ist_fuer_beide_unsichtbar(zwei, wer):
    _a, _b, pa, pb = zwei
    fremd, eigen = (pb, pa) if wer == "Anna" else (pa, pb)
    c = _client(wer)
    assert c.get(f"/personen/{fremd}").status_code == 404
    assert c.post(f"/personen/{fremd}/archivieren").status_code == 404
    assert c.get(f"/personen/{eigen}").status_code in (200, 303)   # 303: zeigt die Startseite
    assert "geheime Notiz" not in c.get("/?suche=geheime").text or wer == "Ben"
    export = c.get("/einstellungen/export").text
    assert ("geheime Notiz" in export) == (wer == "Ben")
    assert ("Annas Freundin" in export) == (wer == "Anna")


def test_normaler_nutzer_darf_die_anmeldeart_nicht_aendern(zwei):
    c = _client("Ben")
    assert c.post("/einstellungen/zugang/modus", data={"modus": "none"}).status_code == 403


def test_jede_tabelle_hat_einen_besitzer(con):
    """Ersatz fuer Row-Level-Security: SQLite hat keine. Wer eine Tabelle anlegt, muss sagen,
    wem ihre Zeilen gehoeren (`nutzer_id`), sonst scheitert dieser Test."""
    ohne = {z[0] for z in con.execute(
        "SELECT m.name FROM sqlite_master m WHERE m.type = 'table' "
        "AND m.name NOT LIKE 'sqlite_%' AND NOT EXISTS "
        "(SELECT 1 FROM pragma_table_info(m.name) p WHERE p.name = 'nutzer_id')")}
    erlaubt = {"schema_version",      # kein Nutzerbezug
               "nutzer"}              # die Zeile ist selbst der Besitzer
    erlaubt |= {n for n in ohne if n.startswith("zugang_")}    # gehoert zugang
    assert ohne <= erlaubt, f"Tabellen ohne Besitzer: {ohne - erlaubt}"
