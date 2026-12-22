"""Die Suche in den Notizen: woertlich immer, nach Bedeutung nur mit Modell."""

from __future__ import annotations

from bindung import suche

NOTIZEN = [(1, "Kaffee getrunken.\nHat eine neue Wohnung in Aussicht."),
           (2, "Laeuft jetzt Marathon."), (1, "Alte Notiz ueber den Marathon.")]


class _Vektor(tuple):
    def __matmul__(self, anderer):
        return sum(a * b for a, b in zip(self, anderer, strict=True))


def _falsches_modell(texte):
    return [_Vektor((1, 0) if "Marathon" in t or "sport" in t else (0, 1)) for t in texte]


def test_woertlich_ohne_modell(monkeypatch):
    monkeypatch.delenv("BINDUNG_MODELL", raising=False)
    assert suche.treffer(NOTIZEN, "wohnung", bedeutung=True) == [
        (1, "Hat eine neue Wohnung in Aussicht.")]
    assert suche.treffer(NOTIZEN, "  ", bedeutung=True) == []


def test_bedeutung_fuellt_auf_und_nennt_jede_person_einmal(monkeypatch):
    monkeypatch.setattr(suche, "_einbetter", lambda: _falsches_modell)
    monkeypatch.setattr(suche, "_vektoren", {})
    assert [p for p, _ in suche.treffer(NOTIZEN, "sport", bedeutung=True)] == [2, 1]
    assert suche.treffer(NOTIZEN, "sport", bedeutung=False) == []


def test_liste_nennt_personen_aus_den_notizen(angemeldet, con):
    from bindung import kontakte, personen

    nutzer_id = con.execute("SELECT id FROM nutzer").fetchone()["id"]
    anna = personen.anlegen(con, nutzer_id, "Anna Beispiel")
    kontakte.eintragen(con, nutzer_id, anna, datum="2026-10-01", art="anruf",
                       notiz="Zieht bald um.")
    antwort = angemeldet.get("/liste/suche", params={"suche": "zieht"},
                             headers={"HX-Request": "true"})
    assert "Aus den Notizen" in antwort.text and "Zieht bald um." in antwort.text
    ohne = angemeldet.get("/liste/suche", params={"suche": "anna"},
                          headers={"HX-Request": "true"})
    assert "Aus den Notizen" not in ohne.text


def test_eintraege_woertlich_vor_bedeutung(monkeypatch):
    monkeypatch.setattr(suche, "_einbetter", lambda: _falsches_modell)
    monkeypatch.setattr(suche, "_vektoren", {})
    notizen = [(10, "Laeuft Marathon."), (11, "Kaffee."), (12, "Treibt mehr sport.")]
    assert suche.eintraege(notizen, "sport")[0] == 12
    assert set(suche.eintraege(notizen, "sport")) == {10, 11, 12}
    assert suche.eintraege(notizen, " ") == []


def test_personenseite_sucht_ab_zehn_touchpoints(angemeldet, con):
    from bindung import kontakte, personen

    nutzer_id = con.execute("SELECT id FROM nutzer").fetchone()["id"]
    anna = personen.anlegen(con, nutzer_id, "Anna Beispiel")
    kopf = {"HX-Request": "true"}
    for tag in range(1, 10):
        kontakte.eintragen(con, nutzer_id, anna, datum=f"2026-10-{tag:02}", art="anruf",
                           notiz=f"Notiz {tag}")
    assert "verlauf-suche" not in angemeldet.get(f"/personen/{anna}", headers=kopf).text
    kontakte.eintragen(con, nutzer_id, anna, datum="2026-10-10", art="anruf", notiz="Zieht um.")
    assert "verlauf-suche" in angemeldet.get(f"/personen/{anna}", headers=kopf).text
    gefunden = angemeldet.get(f"/personen/{anna}/verlauf", params={"suche": "zieht"},
                              headers=kopf).text
    assert "Zieht um." in gefunden and "Notiz 1" not in gefunden
    nichts = angemeldet.get(f"/personen/{anna}/verlauf", params={"suche": "xyz"}, headers=kopf).text
    assert "Nichts gefunden" in nichts
    assert angemeldet.get("/personen/9999/verlauf", headers=kopf).status_code == 404
