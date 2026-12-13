"""Garde-fou : un envoi qui toucherait trop de fiches s'arrête (rien envoyé, rien perdu)."""

import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import ErreurSynchro, envoyer, recuperer, synchroniser

ICI = Path(__file__).parent


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def cloud(tmp_path):
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for poste in ("pc", "cloud"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste))
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")
    recuperer(tmp_path / "cloud", tmp_path / "cloud.db")
    return tmp_path


def _modifier_plusieurs(base, n):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    ids = [r[0] for r in cx.execute("SELECT objet_id FROM nom WHERE sorte='principal' ORDER BY objet_id LIMIT ?", (n,))]
    for o in ids:
        e.modifier(o, ajout_note="Paragraphe de test.")
    cx.close()


def test_envoi_massif_refuse_sans_rien_perdre(cloud):
    t = cloud
    avant = git("rev-parse", "HEAD", cwd=t / "cloud")
    _modifier_plusieurs(t / "cloud.db", 4)
    with pytest.raises(ErreurSynchro, match="4 fiches"):
        envoyer(t / "cloud", t / "cloud.db", "trop", auteur="Claude", maximum=3)
    assert git("rev-parse", "HEAD", cwd=t / "cloud") == avant  # rien d'enregistré ni d'envoyé
    assert git("status", "--porcelain", cwd=t / "cloud") == ""  # dossier des données propre
    # les changements sont toujours dans la base : un envoi accepté les emporte
    assert envoyer(t / "cloud", t / "cloud.db", "voulu", auteur="Claude", maximum=10)
    assert int(git("rev-list", "--count", f"{avant.strip()}..HEAD", cwd=t / "cloud")) == 1


def test_synchroniser_aussi(cloud):
    t = cloud
    _modifier_plusieurs(t / "cloud.db", 4)
    with pytest.raises(ErreurSynchro, match="--massif"):
        synchroniser(t / "cloud", t / "cloud.db", "Claude", "trop", maximum=3)
    assert git("status", "--porcelain", cwd=t / "cloud") == ""
    assert synchroniser(t / "cloud", t / "cloud.db", "Claude", "voulu")["envoye"]  # sans limite (interface)


def test_ligne_de_commande_limite_par_defaut(cloud, monkeypatch, capsys):
    t = cloud
    monkeypatch.setattr("omnipotent.__main__.ENVOI_MASSIF", 3)
    _modifier_plusieurs(t / "cloud.db", 4)
    args = ["--donnees", str(t / "cloud"), "--base", str(t / "cloud.db")]
    assert main([*args, "envoyer", "trop", "--auteur", "Claude"]) == 1
    assert "--massif" in capsys.readouterr().err
    assert main([*args, "envoyer", "voulu", "--auteur", "Claude", "--massif"]) == 0
