"""Raccourci Windows avec le logo (testé seulement sous Windows, dans la CI)."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import raccourci
from omnipotent.raccourci import RACINE, ErreurRaccourci, creer_raccourcis, icone_versionnee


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
    assert cible.lower().endswith("omnipotent.bat") and "icones-raccourci" in icone.lower()
    assert Path(icone.split(",")[0]) == icone_versionnee()


def test_icone_au_nom_qui_change_avec_le_logo(tmp_path):
    """Windows garde l'icône d'un chemin en mémoire : un nouveau logo doit donc avoir un nouveau nom."""
    (tmp_path / "omnipotent.ico").write_bytes(b"\x00\x00\x01\x00ancien")
    ancienne = icone_versionnee(tmp_path)
    assert ancienne.parent == tmp_path / "icones-raccourci" and ancienne.read_bytes().endswith(b"ancien")
    assert icone_versionnee(tmp_path) == ancienne  # même logo : même nom
    (tmp_path / "omnipotent.ico").write_bytes(b"\x00\x00\x01\x00nouveau")
    nouvelle = icone_versionnee(tmp_path)
    assert nouvelle != ancienne and nouvelle.read_bytes().endswith(b"nouveau")
    assert sorted(p.name for p in nouvelle.parent.iterdir()) == [nouvelle.name]  # l'ancienne copie est retirée


def test_copies_de_l_icone_ignorees_par_git():
    assert "icones-raccourci/" in (RACINE / ".gitignore").read_text(encoding="utf-8").split()


def test_windows_relit_ses_icones(monkeypatch):
    appels = []
    monkeypatch.setattr(raccourci.sys, "platform", "win32")
    monkeypatch.setattr(raccourci, "lancer", lambda args, **o: appels.append(args))
    raccourci.rafraichir_icones()
    assert appels == [["ie4uinit.exe", "-show"]]
