"""Raccourci Windows avec le logo (testé seulement sous Windows, dans la CI)."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent.raccourci import RACINE, ErreurRaccourci, creer_raccourcis


def test_icone_livree():
    ico = (RACINE / "omnipotent.ico").read_bytes()
    assert ico[:4] == b"\x00\x00\x01\x00"  # en-tête d'un fichier .ico


@pytest.mark.skipif(sys.platform == "win32", reason="hors Windows seulement")
def test_refuse_hors_windows(tmp_path):
    with pytest.raises(ErreurRaccourci):
        creer_raccourcis([tmp_path], bureau=False)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows seulement")
def test_raccourci_cree(tmp_path):
    crees = creer_raccourcis([tmp_path], bureau=False)
    lnk = tmp_path / "omnipotent.lnk"
    assert [Path(c) for c in crees] == [lnk] and lnk.exists()
    lu = subprocess.run(["powershell", "-NoProfile", "-Command",
                         (f"$l=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
                          "$l.TargetPath; $l.IconLocation")], capture_output=True, text=True, check=True)
    cible, icone = lu.stdout.splitlines()[:2]
    assert cible.lower().endswith("omnipotent.bat") and "omnipotent.ico" in icone.lower()
