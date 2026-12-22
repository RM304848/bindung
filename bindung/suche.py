"""Suche in den Touchpoint-Notizen: woertliche Treffer, dahinter die nach Bedeutung naechsten.

Das Modell `intfloat/multilingual-e5-small` (ONNX) liegt nur im Image (siehe Dockerfile) und
rechnet dort; nichts verlaesst den Rechner. Ohne `BINDUNG_MODELL` (Tests, Mac-App) bleibt es
beim woertlichen Treffer.
"""

from __future__ import annotations

import os
import threading
from functools import cache
from pathlib import Path

#: So viele Personen nennt die Suche hoechstens aus den Notizen.
TREFFER = 5

_sperre = threading.Lock()
_vektoren: dict[str, object] = {}


@cache
def _laden(ordner: Path):
    """Tokenizer und Sitzung; die Pakete werden erst hier gebraucht."""
    import onnxruntime
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(ordner / "tokenizer.json"))
    tokenizer.enable_truncation(512)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
    optionen = onnxruntime.SessionOptions()
    optionen.intra_op_num_threads = 2
    optionen.enable_cpu_mem_arena = False  # sonst haelt die Sitzung die Spitze fest
    sitzung = onnxruntime.InferenceSession(str(ordner / "model.onnx"), optionen,
                                           providers=["CPUExecutionProvider"])
    return tokenizer, sitzung


def _einbetter():
    """Die Funktion Texte -> normierte Vektoren, oder `None`, wenn das Modell fehlt."""
    ordner = Path(os.environ.get("BINDUNG_MODELL") or "/nicht-vorhanden")
    if not (ordner / "model.onnx").is_file():
        return None
    with _sperre:
        tokenizer, sitzung = _laden(ordner)

    def einbetten(texte: list[str]):
        import numpy as np

        kodiert = tokenizer.encode_batch(texte)
        maske = np.array([k.attention_mask for k in kodiert], dtype=np.int64)
        eingaben = {"input_ids": np.array([k.ids for k in kodiert], dtype=np.int64),
                    "attention_mask": maske, "token_type_ids": np.zeros_like(maske)}
        namen = {e.name for e in sitzung.get_inputs()}
        je_wort = sitzung.run(None, {n: w for n, w in eingaben.items() if n in namen})[0]
        summe = (je_wort * maske[..., None]).sum(axis=1)  # Mittel ueber die echten Woerter
        return summe / np.linalg.norm(summe, axis=1, keepdims=True)

    return einbetten


def _nach_naehe(notizen: list[tuple[int, str]], frage: str) -> list[tuple[int, str]]:
    """Die Notizen, die zur Frage naechste zuerst; leer ohne Modell."""
    einbetten = _einbetter()
    if einbetten is None:
        return []
    passagen = [f"passage: {notiz}" for _nummer, notiz in notizen]
    neu = [p for p in dict.fromkeys(passagen) if p not in _vektoren]
    for anfang in range(0, len(neu), 16):  # in Stuecken: haelt den Speicher klein
        stueck = neu[anfang:anfang + 16]
        _vektoren.update(zip(stueck, einbetten(stueck), strict=True))
    vektor = einbetten([f"query: {frage}"])[0]
    rang = sorted(zip(notizen, passagen, strict=True),
                  key=lambda paar: -float(_vektoren[paar[1]] @ vektor))
    return [notiz for notiz, _passage in rang]


def eintraege(notizen: list[tuple[int, str]], frage: str) -> list[int]:
    """Die Nummern der passenden Notizen einer Person: alle woertlichen in der gegebenen
    Reihenfolge, dahinter die bis zu `TREFFER` naechsten nach Bedeutung.
    """
    getippt = " ".join(frage.split())
    if not getippt or not notizen:
        return []
    gefunden = [n for n, notiz in notizen if getippt.casefold() in notiz.casefold()]
    weitere = [n for n, _notiz in _nach_naehe(notizen, getippt) if n not in gefunden]
    return gefunden + weitere[:TREFFER]


def treffer(notizen: list[tuple[int, str]], frage: str,
            *, bedeutung: bool) -> list[tuple[int, str]]:
    """Je Person die eine passende Notiz, beste zuerst, hoechstens `TREFFER`.

    `notizen`: (Person, Notiz), juengste zuerst. Woertliche Treffer kommen vorn; nach Bedeutung
    wird nur mit `bedeutung=True` aufgefuellt.
    """
    # Ans Modell geht die Frage wie getippt: klein geschrieben versteht es Substantive schlechter.
    getippt = " ".join(frage.split())
    gesucht = getippt.casefold()
    if not gesucht or not notizen:
        return []
    gefunden: dict[int, str] = {}
    for person, notiz in notizen:
        for zeile in notiz.splitlines():
            if gesucht in zeile.casefold():
                gefunden.setdefault(person, zeile.strip())
                break
    if bedeutung and len(gefunden) < TREFFER:
        for person, notiz in _nach_naehe(notizen, getippt):
            gefunden.setdefault(person, notiz.strip().split("\n")[0])
    return list(gefunden.items())[:TREFFER]
