"""Der Basispfad hinter dem oeffentlichen Host, z. B. `/bindung` (`BINDUNG_BASE_PATH`).

Ist Bindung unter `https://<tailnet>.ts.net/bindung/` erreichbar, entfernt der Proxy den
Pfad: die Routen bleiben unter `/`. Alles, was Bindung nach draussen gibt (Links, Weiter-
leitungen, Kalenderadresse, Push-Nachricht), braucht den Pfad davor. Eine Installation hat
einen Basispfad, deshalb liest ihn dieses Modul aus der Umgebung und nicht aus der Anfrage.
"""

from __future__ import annotations

import os

from zugang.config import base_path


def basis() -> str:
    """Der Basispfad, `""` wenn Bindung unter `/` laeuft."""
    return base_path(os.environ.get("BINDUNG_BASE_PATH", ""))


def zu(pfad: str) -> str:
    """Ein Pfad von Bindung, wie der Browser ihn braucht. Andere Adressen bleiben, wie sie sind."""
    if pfad.startswith("/") and not pfad.startswith("//"):
        return basis() + pfad
    return pfad
