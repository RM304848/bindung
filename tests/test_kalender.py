"""Der Kalender: `.ics`-Text nach RFC 5545 (PLAN.md, Abschnitt 9).

Die Uhr steht auf Mittwoch, 11. November 2026 (Berlin: 13:00).
"""

from __future__ import annotations

import datetime as dt

import pytest

from bindung import angehoerige, kalender, kontakte, konten, personen, stichtage

from .conftest import PASSWORT

HEUTE = dt.date(2026, 11, 11)
JETZT = dt.datetime(2026, 11, 11, 12, 0, tzinfo=dt.UTC)


@pytest.fixture(autouse=True)
def uhr(monkeypatch):
    monkeypatch.setattr(personen, "_jetzt", lambda: JETZT)
    monkeypatch.setattr(kalender, "_jetzt", lambda: JETZT)


@pytest.fixture
def nid(con, nutzer) -> int:
    return con.execute("SELECT id FROM nutzer WHERE name = ?", (nutzer,)).fetchone()["id"]


@pytest.fixture
def anna(con, nid) -> int:
    return personen.anlegen(con, nid, "Anna Beispiel")


@pytest.fixture
def ben(con, nid) -> int:
    return personen.anlegen(con, nid, "Ben Muster")


def kontakt_vor(con, nid, pid, tage: int, notiz: str | None = None) -> None:
    kontakte.eintragen(con, nid, pid, datum=HEUTE - dt.timedelta(days=tage), art="anruf",
                       notiz=notiz)


# ------------------------------------------------------------- ein kleiner Leser

def entfalten(text: str) -> list[str]:
    """Die logischen Zeilen: Folgezeilen (Leerzeichen am Anfang) wieder angehaengt."""
    assert text.endswith("\r\n")
    zeilen: list[str] = []
    for zeile in text[:-2].split("\r\n"):
        if zeile.startswith(" "):
            zeilen[-1] += zeile[1:]
        else:
            zeilen.append(zeile)
    return zeilen


def entmaskieren(wert: str) -> str:
    aus, i = [], 0
    while i < len(wert):
        if wert[i] == "\\" and i + 1 < len(wert):
            aus.append("\n" if wert[i + 1] in "nN" else wert[i + 1])
            i += 2
        else:
            aus.append(wert[i])
            i += 1
    return "".join(aus)


def lesen(text: str) -> list[dict]:
    """Die VEVENTs als Woerterbuecher: Name -> Wert (mit Parametern im Namen), `VALARM` -> Liste."""
    zeilen = entfalten(text)
    assert zeilen[0] == "BEGIN:VCALENDAR" and zeilen[-1] == "END:VCALENDAR"
    ereignisse: list[dict] = []
    aktuell: dict | None = None
    alarm: dict | None = None
    for zeile in zeilen[1:-1]:
        if zeile == "BEGIN:VEVENT":
            assert aktuell is None
            aktuell = {"VALARM": []}
        elif zeile == "END:VEVENT":
            ereignisse.append(aktuell)
            aktuell = None
        elif zeile == "BEGIN:VALARM":
            alarm = {}
        elif zeile == "END:VALARM":
            aktuell["VALARM"].append(alarm)
            alarm = None
        elif aktuell is not None:
            name, wert = zeile.split(":", 1)
            (alarm if alarm is not None else aktuell)[name] = wert
    assert aktuell is None and alarm is None
    return ereignisse


def nach_uid(text: str) -> dict[str, dict]:
    ereignisse = lesen(text)
    uids = [e["UID"] for e in ereignisse]
    assert len(uids) == len(set(uids)), "doppelte UID"
    return {e["UID"]: e for e in ereignisse}


def summe(e: dict) -> str:
    return entmaskieren(e["SUMMARY"])


# ------------------------------------------------------------ Bausteine

def test_escape_comma_semicolon_backslash_and_newline():
    assert kalender.maskieren("a, b; c\\d\ne\r\nf") == "a\\, b\\; c\\\\d\\ne\\nf"


def test_escape_round_trips():
    text = "Zeile eins, zwei; drei\\vier\nfünf"
    assert entmaskieren(kalender.maskieren(text)) == text


def test_control_characters_are_dropped():
    assert kalender.maskieren("a\x00b\x07c\x7f") == "abc"


def test_short_lines_are_not_folded():
    zeile = "SUMMARY:" + "x" * 67
    assert len(zeile) == 75
    assert kalender.falten(zeile) == zeile


def test_long_lines_fold_at_75_octets():
    zeile = "DESCRIPTION:" + "abcdefghij" * 20
    gefaltet = kalender.falten(zeile)
    teile = gefaltet.split("\r\n")
    assert len(teile) > 1
    assert len(teile[0].encode()) == 75
    assert all(t.startswith(" ") and len(t.encode()) <= 75 for t in teile[1:])
    assert "".join([teile[0]] + [t[1:] for t in teile[1:]]) == zeile


def test_folding_never_splits_a_multibyte_character():
    zeile = "SUMMARY:" + "äöü€😀" * 30
    gefaltet = kalender.falten(zeile)
    for teil in gefaltet.split("\r\n"):
        assert len(teil.encode()) <= 75
        teil.encode().decode("utf-8")  # kein halbes Zeichen
    ohne = gefaltet.replace("\r\n ", "")
    assert ohne == zeile


def test_a_whole_calendar_ends_every_line_with_crlf_and_folds():
    lang = "x" * 300
    text = kalender.kalender([kalender.ereignis("a@bindung", HEUTE, lang, JETZT)])
    assert text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")
    assert all(len(z.encode()) <= 75 for z in text.split("\r\n"))
    assert summe(lesen(text)[0]) == lang


def test_header_names_the_calendar_and_asks_for_hourly_refresh():
    zeilen = entfalten(kalender.kalender([]))
    assert zeilen[:3] == ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Bindung//Kalender//DE"]
    assert "X-WR-CALNAME:Bindung" in zeilen
    assert "REFRESH-INTERVAL;VALUE=DURATION:PT1H" in zeilen
    assert "X-PUBLISHED-TTL:PT1H" in zeilen
    assert "METHOD:PUBLISH" in zeilen


def test_dtstamp_and_last_modified_are_utc():
    e = lesen(kalender.kalender([kalender.ereignis("a@bindung", HEUTE, "x", JETZT)]))[0]
    assert e["DTSTAMP"] == e["LAST-MODIFIED"] == "20261111T120000Z"


def test_a_non_utc_stamp_is_converted():
    berlin = dt.datetime(2026, 11, 11, 13, 0, tzinfo=dt.timezone(dt.timedelta(hours=1)))
    assert kalender.zeitstempel(berlin) == "20261111T120000Z"


def test_all_day_event_ends_the_next_day():
    e = lesen(kalender.kalender([kalender.ereignis("a@bindung", dt.date(2026, 12, 31), "x",
                                                  JETZT)]))[0]
    assert e["DTSTART;VALUE=DATE"] == "20261231"
    assert e["DTEND;VALUE=DATE"] == "20270101"
    assert e["TRANSP"] == "TRANSPARENT"


# ------------------------------------------------------------ Stichtage

def test_empty_calendar_is_valid(con, nid):
    assert lesen(kalender.kalender_text(con, nid)) == []


def test_birthday_without_year_starts_at_the_next_occurrence_and_repeats_yearly(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--03-24")
    e = nach_uid(kalender.kalender_text(con, nid))[f"stichtag-{1}@bindung"]
    assert e["DTSTART;VALUE=DATE"] == "20270324"
    assert e["RRULE"] == "FREQ=YEARLY"
    assert summe(e) == "Geburtstag Anna Beispiel"
    assert "DESCRIPTION" not in e


def test_birthday_today_starts_today(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--11-11")
    e = nach_uid(kalender.kalender_text(con, nid))["stichtag-1@bindung"]
    assert e["DTSTART;VALUE=DATE"] == "20261111"


def test_known_year_is_the_start_and_is_named_as_a_fact(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="1986-03-24")
    e = nach_uid(kalender.kalender_text(con, nid))["stichtag-1@bindung"]
    assert e["DTSTART;VALUE=DATE"] == "19860324"
    assert e["RRULE"] == "FREQ=YEARLY"
    assert entmaskieren(e["DESCRIPTION"]) == "Geburtsjahr 1986"
    # Kein Alter: die Beschreibung gilt fuer die ganze Reihe.
    assert "wird" not in e["DESCRIPTION"]


def test_named_day_reads_person_colon_name(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="Firmenjubiläum", art="jahrestag",
                      datum="2012-05-01")
    e = nach_uid(kalender.kalender_text(con, nid))["stichtag-1@bindung"]
    assert summe(e) == "Anna Beispiel: Firmenjubiläum"
    assert entmaskieren(e["DESCRIPTION"]) == "Seit 2012"


def test_default_label_of_an_anniversary_keeps_the_person_in_front(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="jahrestag", datum="--06-01")
    e = nach_uid(kalender.kalender_text(con, nid))["stichtag-1@bindung"]
    assert summe(e) == "Anna Beispiel: Jahrestag"


def test_family_birthday_names_the_parent(con, nid, anna):
    angehoerige.anlegen(con, nid, anna, name="Mia Beispiel", rolle="kind",
                        geburtstag="2018-08-09")
    e = nach_uid(kalender.kalender_text(con, nid))["stichtag-1@bindung"]
    assert summe(e) == "Geburtstag Mia Beispiel (Anna Beispiel)"
    assert e["DTSTART;VALUE=DATE"] == "20180809"


def test_leap_day_without_year_starts_on_a_real_29_february(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--02-29")
    e = nach_uid(kalender.kalender_text(con, nid))["stichtag-1@bindung"]
    assert e["DTSTART;VALUE=DATE"] == "20280229"  # 2027 ist kein Schaltjahr
    assert e["RRULE"] == "FREQ=YEARLY"


def test_leap_day_start_skips_the_century_year_without_a_leap_day():
    assert kalender.erster_tag("--02-29", dt.date(2097, 1, 1)) == dt.date(2104, 2, 29)
    assert kalender.erster_tag("--02-29", dt.date(2028, 2, 29)) == dt.date(2028, 2, 29)
    assert kalender.erster_tag("--02-29", dt.date(2028, 3, 1)) == dt.date(2032, 2, 29)


def test_leap_day_with_year_starts_on_that_day(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="2000-02-29")
    e = nach_uid(kalender.kalender_text(con, nid))["stichtag-1@bindung"]
    assert e["DTSTART;VALUE=DATE"] == "20000229"
    assert e["DTEND;VALUE=DATE"] == "20000301"


def test_stichtag_uid_is_stable_across_runs_and_edits(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--03-24")
    vorher = set(nach_uid(kalender.kalender_text(con, nid)))
    stichtage.aendern(con, nid, 1, datum="--04-01")
    assert set(nach_uid(kalender.kalender_text(con, nid))) == vorher == {"stichtag-1@bindung"}


def test_archived_person_has_no_events(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--03-24")
    kontakt_vor(con, nid, anna, 70)
    assert len(lesen(kalender.kalender_text(con, nid))) == 2
    personen.archivieren(con, nid, anna)
    assert lesen(kalender.kalender_text(con, nid)) == []


def test_text_of_stichtag_is_escaped(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="Hochzeit, Standesamt; Berlin", art="jahrestag",
                      datum="--06-01")
    zeile = next(z for z in entfalten(kalender.kalender_text(con, nid))
                 if z.startswith("SUMMARY:"))
    assert zeile == "SUMMARY:Anna Beispiel: Hochzeit\\, Standesamt\\; Berlin"


# ------------------------------------------------------------ Melden bei

def test_person_without_contact_is_not_in_the_calendar(con, nid, anna):
    assert lesen(kalender.kalender_text(con, nid)) == []


def test_due_in_the_future_gets_an_event_on_the_due_day(con, nid, anna):
    kontakt_vor(con, nid, anna, 10)  # Intervall 56: faellig am 2026-12-27
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert summe(e) == "Melden bei Anna Beispiel"
    assert e["DTSTART;VALUE=DATE"] == "20261227"
    assert "RRULE" not in e


def test_overdue_person_gets_the_event_on_the_next_sunday(con, nid, anna):
    kontakt_vor(con, nid, anna, 70)  # faellig seit 14 Tagen, aber noch nicht erkaltet
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    # heute ist Mittwoch, der 11.11.2026; die Durchsicht ist Sonntag, der 15.
    assert e["DTSTART;VALUE=DATE"] == "20261115"
    assert e["DTEND;VALUE=DATE"] == "20261116"


def test_cold_person_gets_the_event_on_the_next_sunday(con, nid, anna):
    kontakt_vor(con, nid, anna, 300)
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert e["DTSTART;VALUE=DATE"] == "20261115"


@pytest.mark.parametrize("heute, erwartet", [
    (dt.date(2026, 11, 15), dt.date(2026, 11, 15)),  # Sonntag bleibt Sonntag
    (dt.date(2026, 11, 14), dt.date(2026, 11, 15)),  # Samstag -> morgen
    (dt.date(2026, 11, 16), dt.date(2026, 11, 22)),  # Montag -> in sechs Tagen
])
def test_the_review_day_is_the_next_sunday_including_today(heute, erwartet):
    assert kalender.naechste_durchsicht(heute) == erwartet
    assert kalender.melden_tag(heute - dt.timedelta(days=1), heute) == erwartet


def test_a_due_day_in_the_future_or_today_is_kept():
    heute = dt.date(2026, 11, 11)
    assert kalender.melden_tag(heute, heute) == heute
    assert kalender.melden_tag(dt.date(2026, 12, 1), heute) == dt.date(2026, 12, 1)


def test_next_date_decides_the_day(con, nid, anna):
    kontakt_vor(con, nid, anna, 10)
    personen.aendern(con, nid, anna, naechster_termin="2026-11-20")
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert e["DTSTART;VALUE=DATE"] == "20261120"


def test_latest_note_first_line_is_the_description(con, nid, anna):
    kontakt_vor(con, nid, anna, 30, notiz="Alte Notiz")
    kontakt_vor(con, nid, anna, 10, notiz="\nUmzug nach Köln, Stelle gewechselt\nZweite Zeile")
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert entmaskieren(e["DESCRIPTION"]) == (
        "Zuletzt besprochen: Umzug nach Köln, Stelle gewechselt")
    assert "Zweite" not in e["DESCRIPTION"]


def test_no_note_no_description(con, nid, anna):
    kontakt_vor(con, nid, anna, 10)
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert "DESCRIPTION" not in e


def test_rough_contact_has_no_note_and_still_counts(con, nid, anna):
    con.execute("INSERT INTO kontakt (nutzer_id, person_id, datum, art) VALUES (?, ?, ?, ?)",
                (nid, anna, (HEUTE - dt.timedelta(days=15)).isoformat(), "schaetzung"))
    con.commit()
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert "DESCRIPTION" not in e


def test_reach_out_event_carries_an_alarm_at_nine_in_the_morning(con, nid, anna):
    kontakt_vor(con, nid, anna, 10)
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert e["VALARM"] == [{"ACTION": "DISPLAY", "DESCRIPTION": "Melden bei Anna Beispiel",
                            "TRIGGER": "PT9H"}]


def test_stichtag_has_no_alarm(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--03-24")
    assert nach_uid(kalender.kalender_text(con, nid))["stichtag-1@bindung"]["VALARM"] == []


def test_melden_uid_is_stable_when_the_day_moves(con, nid, anna):
    kontakt_vor(con, nid, anna, 10)
    vorher = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    kontakt_vor(con, nid, anna, 0)
    nachher = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert vorher["DTSTART;VALUE=DATE"] == "20261227"
    assert nachher["DTSTART;VALUE=DATE"] == "20270106"


def test_the_time_zone_decides_what_today_is(con, nid, anna, monkeypatch):
    monkeypatch.setattr(personen, "_jetzt",
                        lambda: dt.datetime(2026, 11, 11, 23, 30, tzinfo=dt.UTC))
    con.execute("UPDATE nutzer SET zeitzone = 'Europe/Berlin' WHERE id = ?", (nid,))
    con.commit()
    # Intervall 56: faellig am 11.11. In UTC ist noch der 11.: faellig heute.
    # In Berlin ist es schon der 12.: ueberfaellig, also der naechste Sonntag.
    kontakte.eintragen(con, nid, anna, datum=dt.date(2026, 9, 16), art="anruf")
    e = nach_uid(kalender.kalender_text(con, nid))[f"melden-{anna}@bindung"]
    assert e["DTSTART;VALUE=DATE"] == "20261115"


# ------------------------------------------------------------ Trennung der Nutzer

def test_only_the_own_people_come_along(con, nid, anna):
    fremd = konten.anlegen(con, "Anderer", PASSWORT)
    bea = personen.anlegen(con, fremd, "Bea Fremd")
    stichtage.anlegen(con, fremd, bea, bezeichnung="", art="geburtstag", datum="--03-24")
    kontakt_vor(con, fremd, bea, 70)
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--04-01")
    eigen = kalender.kalender_text(con, nid)
    assert "Bea" not in eigen and "Anna Beispiel" in eigen
    assert "Anna" not in kalender.kalender_text(con, fremd)


# ------------------------------------------------------------ Kalenderadresse

def test_token_belongs_to_exactly_one_user(con, nid):
    token = con.execute("SELECT kalender_token FROM nutzer WHERE id = ?", (nid,)).fetchone()[0]
    assert kalender.nutzer_zu_token(con, token) == nid
    assert kalender.nutzer_zu_token(con, token[:-1]) is None
    assert kalender.nutzer_zu_token(con, token + "x") is None
    assert kalender.nutzer_zu_token(con, "") is None


def test_renewing_the_token_kills_the_old_one(con, nid):
    alt = con.execute("SELECT kalender_token FROM nutzer WHERE id = ?", (nid,)).fetchone()[0]
    neu = kalender.token_erneuern(con, nid)
    assert neu != alt and len(neu) >= 43  # 32 Byte, base64
    assert kalender.nutzer_zu_token(con, alt) is None
    assert kalender.nutzer_zu_token(con, neu) == nid


def test_path_of_the_address():
    assert kalender.pfad("abc") == "/kalender/abc.ics"


# ------------------------------------------------------------ Link zur Person

WURZEL = "https://bindung.example.test/bindung"


def test_every_entry_links_to_its_person_page(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--03-24")
    kontakt_vor(con, nid, anna, 70, notiz="Reise nach Lissabon")
    eintraege = nach_uid(kalender.kalender_text(con, nid, wurzel=WURZEL))
    adresse = f"{WURZEL}/personen/{anna}"
    for uid in ("stichtag-1@bindung", f"melden-{anna}@bindung"):
        e = eintraege[uid]
        assert e["URL"] == adresse
        assert "Zur Person: " + adresse in entmaskieren(e["DESCRIPTION"]).split("\n")


def test_note_and_link_share_the_description_on_separate_lines(con, nid, anna):
    kontakt_vor(con, nid, anna, 70, notiz="Reise nach Lissabon")
    e = nach_uid(kalender.kalender_text(con, nid, wurzel=WURZEL))[f"melden-{anna}@bindung"]
    assert entmaskieren(e["DESCRIPTION"]).split("\n") == [
        "Zuletzt besprochen: Reise nach Lissabon", f"Zur Person: {WURZEL}/personen/{anna}"]


def test_without_a_root_there_is_no_link(con, nid, anna):
    stichtage.anlegen(con, nid, anna, bezeichnung="", art="geburtstag", datum="--03-24")
    kontakt_vor(con, nid, anna, 70)
    for e in nach_uid(kalender.kalender_text(con, nid)).values():
        assert "URL" not in e and "DESCRIPTION" not in e


def test_the_link_carries_no_secret(con, nid, anna):
    kontakt_vor(con, nid, anna, 70)
    token = con.execute("SELECT kalender_token FROM nutzer WHERE id = ?", (nid,)).fetchone()[0]
    text = kalender.kalender_text(con, nid, wurzel=WURZEL)
    assert token not in text
    assert "kalender" not in nach_uid(text)[f"melden-{anna}@bindung"]["URL"]


@pytest.mark.parametrize("wurzel", [
    None, "", "bindung.example.test", "http:/bindung.example.test",
    "https://bindung.example.test/bind ung", "https://nutzer:geheim@bindung.example.test",
    "https://bindung.example.test/?x=1", "https://bindung.example.test/a\nURL:x",
])
def test_an_unusable_root_leaves_the_link_out(wurzel):
    assert kalender.personen_adresse(wurzel, 7) is None


def test_a_usable_root_gives_the_person_page():
    assert kalender.personen_adresse("http://127.0.0.1:8785", 7) == \
        "http://127.0.0.1:8785/personen/7"


def test_a_long_link_is_folded_and_reads_back_whole(con, nid, anna):
    kontakt_vor(con, nid, anna, 70)
    lang = "https://" + "a" * 60 + ".example.test/bindung"
    text = kalender.kalender_text(con, nid, wurzel=lang)
    assert all(len(zeile.encode()) <= 75 for zeile in text.split("\r\n"))
    assert nach_uid(text)[f"melden-{anna}@bindung"]["URL"] == f"{lang}/personen/{anna}"


# ------------------------------------------------- Melden bei: nach Kindern fragen

def melden(con, nid, pid, wurzel=None) -> dict:
    return nach_uid(kalender.kalender_text(con, nid, wurzel=wurzel))[f"melden-{pid}@bindung"]


def zeilen_der_beschreibung(e: dict) -> list[str]:
    return entmaskieren(e["DESCRIPTION"]).split("\n")


def test_kids_and_nieces_and_nephews_are_asked_after_in_entry_order(con, nid, anna):
    kontakt_vor(con, nid, anna, 10, notiz="Umzug")
    angehoerige.anlegen(con, nid, anna, name="Mia", rolle="kind")
    angehoerige.anlegen(con, nid, anna, name="Ben", rolle="sonstiges", rolle_text="Neffe")
    angehoerige.anlegen(con, nid, anna, name="Lea", rolle="sonstiges", rolle_text="Nichte")
    e = melden(con, nid, anna)
    assert zeilen_der_beschreibung(e) == [
        "Zuletzt besprochen: Umzug", "Frag nach: Mia (Kind), Ben (Neffe), Lea (Nichte)"]


def test_the_ask_line_sits_between_last_talk_and_the_person_link(con, nid, anna):
    kontakt_vor(con, nid, anna, 10, notiz="Umzug")
    angehoerige.anlegen(con, nid, anna, name="Mia", rolle="kind")
    e = melden(con, nid, anna, wurzel="https://bindung.example/app")
    assert zeilen_der_beschreibung(e) == [
        "Zuletzt besprochen: Umzug", "Frag nach: Mia (Kind)",
        "Zur Person: https://bindung.example/app/personen/" + str(anna)]


def test_the_ask_line_works_without_a_note(con, nid, anna):
    kontakt_vor(con, nid, anna, 10)
    angehoerige.anlegen(con, nid, anna, name="Mia", rolle="kind")
    e = melden(con, nid, anna)
    assert zeilen_der_beschreibung(e) == ["Frag nach: Mia (Kind)"]


@pytest.mark.parametrize("text, wort", [
    ("NICHTE", "Nichte"), ("nichte", "Nichte"), ("  Neffe ", "Neffe"),
    ("niece", "Nichte"), ("Nephew", "Neffe"),
])
def test_niece_and_nephew_words_in_any_case(con, nid, anna, text, wort):
    kontakt_vor(con, nid, anna, 10)
    angehoerige.anlegen(con, nid, anna, name="Lea", rolle="sonstiges", rolle_text=text)
    assert zeilen_der_beschreibung(melden(con, nid, anna)) == [f"Frag nach: Lea ({wort})"]


@pytest.mark.parametrize("rolle, rolle_text", [
    ("partner", None), ("elternteil", None), ("geschwister", None),
    ("sonstiges", "Patentante"), ("sonstiges", "Onkel"), ("sonstiges", None),
    ("sonstiges", "Tochter der Nichte"),
])
def test_other_relatives_are_not_asked_after(con, nid, anna, rolle, rolle_text):
    kontakt_vor(con, nid, anna, 10)
    angehoerige.anlegen(con, nid, anna, name="Ute", rolle=rolle, rolle_text=rolle_text)
    assert "DESCRIPTION" not in melden(con, nid, anna)


def test_without_matching_relatives_the_entry_stays_as_before(con, nid, anna):
    kontakt_vor(con, nid, anna, 10, notiz="Umzug")
    angehoerige.anlegen(con, nid, anna, name="Ute", rolle="geschwister")
    assert zeilen_der_beschreibung(melden(con, nid, anna)) == ["Zuletzt besprochen: Umzug"]


def test_only_the_relatives_of_the_person_are_asked_after(con, nid, anna):
    ben = personen.anlegen(con, nid, "Ben Muster")
    kontakt_vor(con, nid, anna, 10)
    kontakt_vor(con, nid, ben, 10)
    angehoerige.anlegen(con, nid, ben, name="Mia", rolle="kind")
    assert "DESCRIPTION" not in melden(con, nid, anna)
    assert zeilen_der_beschreibung(melden(con, nid, ben)) == ["Frag nach: Mia (Kind)"]


def test_relatives_of_another_user_are_not_asked_after(con, nid, anna):
    kontakt_vor(con, nid, anna, 10)
    fremd = konten.anlegen(con, "Anderer", PASSWORT)
    # Zeilen des Fremden, die auf Annas Person zeigen (kein Pruefpfad fuer die Verknuepfung)
    for rolle, text in (("kind", None), ("sonstiges", "Neffe")):
        con.execute("INSERT INTO angehoeriger (nutzer_id, person_id, name, rolle, rolle_text) "
                    "VALUES (?, ?, ?, ?, ?)", (fremd, anna, "Lea Fremd", rolle, text))
    assert "DESCRIPTION" not in melden(con, nid, anna)
    assert "Lea" not in kalender.kalender_text(con, nid)


def test_a_linked_nephew_is_asked_after_on_the_side_that_names_him(con, nid, anna, ben):
    kontakt_vor(con, nid, anna, 10)
    kontakt_vor(con, nid, ben, 10)
    angehoerige.anlegen(con, nid, anna, name="Ben Muster", rolle="sonstiges",
                        rolle_text="Neffe", verknuepfte_person_id=ben)
    assert zeilen_der_beschreibung(melden(con, nid, anna)) == ["Frag nach: Ben Muster (Neffe)"]
    assert "DESCRIPTION" not in melden(con, nid, ben)


def test_a_linked_mirror_renamed_to_nichte_counts_on_the_other_side(con, nid, anna, ben):
    kontakt_vor(con, nid, anna, 10)
    kontakt_vor(con, nid, ben, 10)
    neffe = angehoerige.anlegen(con, nid, anna, name="Ben Muster", rolle="sonstiges",
                                rolle_text="Neffe", verknuepfte_person_id=ben)
    spiegel = angehoerige.laden(con, nid, neffe)["gegenstueck_id"]
    angehoerige.aendern(con, nid, spiegel, rolle_text="Nichte")
    assert zeilen_der_beschreibung(melden(con, nid, ben)) == [
        "Frag nach: Anna Beispiel (Nichte)"]


def test_a_linked_kid_is_asked_after_only_by_the_parent(con, nid, anna, ben):
    kontakt_vor(con, nid, anna, 10)
    kontakt_vor(con, nid, ben, 10)
    angehoerige.anlegen(con, nid, anna, name="Mia", rolle="kind", verknuepfte_person_id=ben)
    assert zeilen_der_beschreibung(melden(con, nid, anna)) == ["Frag nach: Mia (Kind)"]
    assert "DESCRIPTION" not in melden(con, nid, ben)
