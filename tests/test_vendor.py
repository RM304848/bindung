"""Die gebauten Pakete in vendor/ (zugang, gefuehl) sind genau das, was installiert wird."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import gefuehl
import melden
import pytest
import zugang

VENDOR = Path(__file__).resolve().parent.parent / "vendor"
PAKETE = {"zugang": zugang.__version__, "gefuehl": gefuehl.__version__,
          "melden": melden.__version__}


def test_die_pruefsumme_stimmt_mit_den_paketen_ueberein():
    for zeile in (VENDOR / "SHA256SUMS").read_text().splitlines():
        summe, name = zeile.split()
        assert hashlib.sha256((VENDOR / name).read_bytes()).hexdigest() == summe, name


@pytest.mark.parametrize("paket", sorted(PAKETE))
def test_genau_eine_version_liegt_dort_und_es_ist_die_installierte(paket):
    wheels = sorted(VENDOR.glob(f"{paket}-*.whl"))
    assert len(wheels) == 1
    assert re.match(rf"{paket}-(.+?)-py3", wheels[0].name).group(1) == PAKETE[paket]
    assert f'"{paket}=={PAKETE[paket]}"' in (VENDOR.parent / "pyproject.toml").read_text()
