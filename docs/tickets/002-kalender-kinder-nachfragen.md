# 002: Im Kalendereintrag nach Kindern, Nichten und Neffen fragen

Status: **umgesetzt, wartet auf Review**

## Idee
Sind bei einer Person Kinder, Nichten oder Neffen eingetragen, erinnert der Eintrag
"Melden bei ..." daran, nach ihnen zu fragen.

## Fertig, wenn
- Die Beschreibung des Ereignisses eine Zeile enthaelt wie
  `Frag nach: Mia (Kind), Ben (Neffe)`, nach "Zuletzt besprochen" und vor "Zur Person".
- Beruecksichtigt werden Angehoerige mit Rolle `kind` sowie Rolle `sonstiges`, deren
  `rolle_text` Nichte oder Neffe ist (auch niece, nephew; Gross/Klein egal).
- Partner, Eltern, Geschwister und anderes Sonstiges erscheinen nicht.
- Ohne passende Angehoerige bleibt der Eintrag wie bisher.
- Nur Angehoerige des eigenen Nutzers (`nutzer_id`).
- Tests dafuer, `PLAN.md` Abschnitt 9 nachgezogen, alle Tests gruen.

## Keine KI
Feste Regel. Hinweis: Die Namen stehen damit im Kalender-Abo, also auch im
Kalenderdienst des Telefons.
