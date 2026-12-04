"""Bindung steht in der Shell von gefuehl: jede Hauptseite, in Dunkel und Hell (PLAN.md, 7)."""

from __future__ import annotations

import re

import pytest

from bindung import personen


@pytest.fixture
def nid(con, nutzer) -> int:
    return con.execute("SELECT id FROM nutzer WHERE name = ?", (nutzer,)).fetchone()["id"]


HAUPTSEITEN = [("/", "personen"), ("/?karte=woche", "woche"), ("/?touchpoint=1", "touchpoint"),
               ("/?neu=1", "kontakt")]
ABSCHNITTE = ["Personen", "Diese Woche", "Touchpoint", "+ Kontakt"]


@pytest.mark.parametrize("modus", ["dunkel", "hell"])
@pytest.mark.parametrize(("adresse", "aktiv"), HAUPTSEITEN)
def test_each_main_page_renders_inside_the_shell_in_both_modes(angemeldet, adresse, aktiv, modus):
    angemeldet.cookies.set("gefuehl", f"modus={modus}&sprache=de")
    antwort = angemeldet.get(adresse)
    assert antwort.status_code == 200
    html = antwort.text
    assert f'data-modus="{modus}"' in html
    for baustein in ('class="gf-huelle"', 'class="gf-kopf"', 'class="gf-leiste"',
                     'class="gf-seitenleiste"', 'class="gf-konto"'):
        assert baustein in html, baustein
    tabs = re.findall(r'class="gf-tab"[^>]*>.*?<span>(.*?)</span>', html, flags=re.S)
    assert tabs == ABSCHNITTE
    assert html.count('aria-current="page"') >= 2   # der Tab und der Eintrag der Seitenleiste


@pytest.mark.parametrize("modus", ["dunkel", "hell"])
def test_the_person_page_renders_inside_the_shell_too(angemeldet, con, nid, modus):
    anna = personen.anlegen(con, nid, "Anna Beispiel")
    angemeldet.cookies.set("gefuehl", f"modus={modus}&sprache=de")
    html = angemeldet.get(f"/?person={anna}").text
    assert f'data-modus="{modus}"' in html and 'class="gf-leiste"' in html
    assert "Anna Beispiel" in html


def test_dunkel_is_the_default_and_the_account_menu_has_the_choice(angemeldet):
    html = angemeldet.get("/").text
    assert 'data-modus="dunkel"' in html
    for modus in ("dunkel", "hell", "system"):
        assert f'name="modus" value="{modus}"' in html
    assert "Abmelden" in html


def test_the_page_links_gefuehl_and_its_own_stylesheet_and_no_old_one(angemeldet):
    html = angemeldet.get("/").text
    assert re.search(r'href="/gefuehl/static/gefuehl\.css\?v=[0-9a-f]{8}"', html)
    assert "/statisch/bindung.css?v=" in html and "stil.css" not in html
    assert angemeldet.get("/gefuehl/static/gefuehl.css").status_code == 200


def test_settings_are_in_the_account_menu_not_in_the_navigation(angemeldet):
    for adresse in ("/", "/einstellungen"):
        html = angemeldet.get(adresse).text
        assert re.search(r'<a class="gf-konto-punkt" href="/einstellungen"', html), adresse
        assert 'class="gf-tab" href="/einstellungen"' not in html
        assert 'class="gf-nav-link" href="/einstellungen"' not in html


def test_plus_kontakt_carries_the_person_symbol(angemeldet):
    html = angemeldet.get("/").text
    for klasse in ("gf-tab", "gf-nav-link"):
        eintrag = re.search(rf'class="{klasse}" href="/\?neu=1".*?</a>', html, flags=re.S).group(0)
        assert 'href="#i-konto"' in eintrag and "+ Kontakt" in eintrag


def test_the_quick_touchpoint_picks_a_person_and_opens_the_sheet(angemeldet, con, nid):
    anna = personen.anlegen(con, nid, "Anna Beispiel")
    weg = personen.anlegen(con, nid, "Bernd Archiv")
    personen.archivieren(con, nid, weg)
    html = angemeldet.get("/?touchpoint=1").text
    assert 'data-ansicht="person"' in html and "Mit wem?" in html
    wahl = html[html.index('id="touchpoint-personen"'):html.index("</main>")]
    assert f'hx-get="/personen/{anna}/kontakt/neu"' in wahl
    assert "Bernd Archiv" not in wahl
    blatt = angemeldet.get(f"/personen/{anna}/kontakt/neu", headers={"HX-Request": "true"})
    assert 'id="kontaktblatt"' in blatt.text


def test_the_quick_touchpoint_search(angemeldet, con, nid):
    personen.anlegen(con, nid, "Anna Beispiel")
    personen.anlegen(con, nid, "Clara Probe")
    kopf = {"HX-Request": "true"}
    html = angemeldet.get("/touchpoint/personen?suche=cla", headers=kopf).text
    assert "Clara Probe" in html and "Anna Beispiel" not in html
    leer = angemeldet.get("/touchpoint/personen?suche=Dora", headers=kopf).text
    assert "Niemand gefunden" in leer and 'hx-get="/personen/neu?name=Dora"' in leer
    ohne = angemeldet.get("/touchpoint/personen", follow_redirects=False)
    assert ohne.status_code == 303


def test_the_manifest_has_shortcuts_for_the_main_pages(client):
    kurzwege = client.get("/manifest.webmanifest").json()["shortcuts"]
    assert [k["url"] for k in kurzwege] == [url for url, _ in HAUPTSEITEN]
    assert [k["name"] for k in kurzwege] == ABSCHNITTE


def test_launch_pad_button_follows_the_login_kind(angemeldet):
    # Ohne Pocket ID ("Standalone"): kein Knopf zum Launch pad.
    assert "gf-start" not in angemeldet.get("/").text


def test_die_knoepfe_zum_anlegen_stehen_unter_der_liste(angemeldet, con, nid):
    personen.anlegen(con, nid, "Anna Beispiel")
    html = angemeldet.get("/").text
    liste = html.index('id="listenkoerper"')
    assert liste < html.index('hx-get="/personen/neu"') < html.index('hx-get="/personen/mehrere"')


def test_adding_a_person_asks_for_the_name_first(angemeldet):
    html = angemeldet.get("/?neu=1").text
    mehr = html.index('<details class="mehr">')
    assert html.index('id="neu-name"') < mehr < html.index('id="neu-firma"')
    assert html.index("</details>", mehr) < html.index(">Anlegen<")


def test_the_tab_title_names_the_open_person(angemeldet, con, nid):
    anna = personen.anlegen(con, nid, "Anna Beispiel")
    assert "<title>Anna Beispiel · Bindung</title>" in angemeldet.get(f"/?person={anna}").text
