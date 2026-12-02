"""Bindung steht in der Shell von gefuehl: jede Hauptseite, in Dunkel und Hell (PLAN.md, 7)."""

from __future__ import annotations

import re

import pytest

from bindung import personen


@pytest.fixture
def nid(con, nutzer) -> int:
    return con.execute("SELECT id FROM nutzer WHERE name = ?", (nutzer,)).fetchone()["id"]


HAUPTSEITEN = [("/", "personen"), ("/?karte=woche", "woche"), ("/?neu=1", "neu"),
               ("/einstellungen", "einstellungen")]
ABSCHNITTE = ["Personen", "Diese Woche", "Neu", "Einstellungen"]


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


def test_the_manifest_has_shortcuts_for_the_main_pages(client):
    kurzwege = client.get("/manifest.webmanifest").json()["shortcuts"]
    assert [k["url"] for k in kurzwege] == [url for url, _ in HAUPTSEITEN]
    assert [k["name"] for k in kurzwege] == ABSCHNITTE


def test_launch_pad_button_follows_the_login_kind(angemeldet):
    # Ohne Pocket ID ("Standalone"): kein Knopf zum Launch pad.
    assert "gf-start" not in angemeldet.get("/").text
