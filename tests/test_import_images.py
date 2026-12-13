"""Import des images de l'export Notion (captures de cartes) : jointes aux fiches, rangées avec les données."""

import shutil
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import fichiers
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
PAGE = "Lopigoveg dokinigit 2aa20a9fc3ca803997b8d3c769b3c2fe"


@pytest.fixture
def export(tmp_path):
    """L'échantillon, avec deux captures sous une page de faction, comme Notion les exporte."""
    racine = tmp_path / "export"
    shutil.copytree(ICI / "echantillon", racine)
    factions = racine / "Worldbuilding" / "Factions"
    dossier = factions / "Lopigoveg dokinigit"
    dossier.mkdir()
    (dossier / "Capture_dcran_2024-09-21_210012.png").write_bytes(PNG)
    (dossier / "Capture_dcran_2024-09-21_210210.png").write_bytes(PNG + b"2")
    (dossier / "notes.txt").write_bytes(b"pas une image")
    page = factions / f"{PAGE}.md"
    page.write_text(page.read_text(encoding="utf-8").rstrip("\n") + "\n\n- Carte 1\n    \n"
                    "    ![Capture d’écran 2024-09-21 210012.png](Lopigoveg%20dokinigit/Capture_dcran_2024-09-21_210012.png)\n"
                    "    \n- Carte 2\n    \n"
                    "    ![Capture d’écran 2024-09-21 210210.png](Lopigoveg%20dokinigit/Capture_dcran_2024-09-21_210210.png)\n"
                    "    \n\n![texte](Lopigoveg%20dokinigit/notes.txt)\n\n![absente](Lopigoveg%20dokinigit/absente.png)\n",
                    encoding="utf-8")
    return racine


def _fiche(cx):
    return ed.fiche(cx, ed.resoudre(cx, "Lopigoveg dokinigit"))


def test_images_jointes_et_retirees_de_la_note(export, tmp_path):
    cx = ouvrir(":memory:")
    rapport = importer(cx, Export(export), dossier_fichiers=tmp_path / "fichiers")
    f = _fiche(cx)
    assert [x["legende"] for x in f["fichiers"]] == ["Capture d’écran 2024-09-21 210012",
                                                     "Capture d’écran 2024-09-21 210210"]
    assert all(x["image"] for x in f["fichiers"])
    assert (tmp_path / "fichiers" / f["fichiers"][0]["chemin"]).read_bytes() == PNG
    assert "Capture" not in f["note"] and "- Carte 1\n\n- Carte 2" in f["note"]
    # ce qui n'est pas une image de l'export reste tel quel dans la note
    assert "notes.txt" in f["note"] and "absente.png" in f["note"]
    assert rapport.images == 2
    # réimport : pas de doublon
    importer(cx, Export(export), dossier_fichiers=tmp_path / "fichiers")
    assert len(_fiche(cx)["fichiers"]) == 2
    assert len(list((tmp_path / "fichiers").rglob("*.png"))) == 2


def test_sans_dossier_de_fichiers_rien_ne_change(export):
    cx = ouvrir(":memory:")
    importer(cx, Export(export))
    f = _fiche(cx)
    assert f["fichiers"] == [] and "Capture_dcran_2024-09-21_210012.png" in f["note"]


def test_ligne_de_commande_range_les_images_avec_les_donnees(export, tmp_path):
    import subprocess
    import sys
    (tmp_path / "donnees").mkdir()
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(tmp_path / "b.db"), "--donnees",
                        str(tmp_path / "donnees"), "importer", str(export), "--rapport", str(tmp_path / "r.md")],
                       capture_output=True, text=True, cwd=ICI.parent, check=False)
    assert r.returncode == 0, r.stderr
    assert "images : 2" in r.stdout
    assert len(list((tmp_path / "donnees" / fichiers.DOSSIER).rglob("*.png"))) == 2
