"""Simule le PC et le cloud : deux copies du même dépôt de données, synchronisées par git."""

import subprocess
from pathlib import Path

import pytest

from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import ErreurSynchro, envoyer, recuperer

ICI = Path(__file__).parent


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def deux_postes(tmp_path):
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for poste in ("pc", "cloud"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste))
    return tmp_path


def nom_de(base, titre_debut):
    cx = ouvrir(base)
    r = cx.execute("SELECT texte FROM nom WHERE texte LIKE ?", (titre_debut + "%",)).fetchone()
    return r[0] if r else None


def test_pc_vers_cloud_et_retour(deux_postes):
    t = deux_postes
    base_pc, base_cloud = t / "pc.db", t / "cloud.db"
    # sur le PC : import puis envoi
    importer(ouvrir(base_pc), Export(ICI / "echantillon"))
    assert envoyer(t / "pc", base_pc, "Import initial")
    # dans le cloud : récupération
    assert recuperer(t / "cloud", base_cloud)
    assert nom_de(base_cloud, "Guerre civile russe") == "Guerre civile russe"
    # dans le cloud : une modification, puis envoi
    cx = ouvrir(base_cloud)
    cx.execute("UPDATE nom SET texte='Guerre civile russe (1917-1922)' WHERE texte='Guerre civile russe'")
    cx.close()
    assert envoyer(t / "cloud", base_cloud, "Précision du titre", auteur="Claude")
    # sur le PC : récupération de la modification
    assert recuperer(t / "pc", base_pc)
    assert nom_de(base_pc, "Guerre civile russe") == "Guerre civile russe (1917-1922)"
    # rien de neuf : pas de reconstruction, pas d'envoi
    assert not recuperer(t / "pc", base_pc)
    assert not envoyer(t / "pc", base_pc, "rien")


def test_envoi_refuse_si_l_autre_cote_a_change(deux_postes):
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    for poste, titre in (("cloud", "A"), ("pc", "B")):
        cx = ouvrir(t / f"{poste}.db")
        cx.execute("UPDATE nom SET texte=? WHERE texte='Anarchisme'", (titre,))
        cx.close()
    envoyer(t / "cloud", t / "cloud.db", "cloud d'abord")
    with pytest.raises(ErreurSynchro, match="refusé"):
        envoyer(t / "pc", t / "pc.db", "pc ensuite")


def _modifier(base, ancien, nouveau):
    cx = ouvrir(base)
    cx.execute("UPDATE nom SET texte=? WHERE texte=?", (nouveau, ancien))
    cx.close()


def test_changements_sur_des_fiches_differentes_se_rejoignent(deux_postes):
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    _modifier(t / "cloud.db", "Anarchisme", "Anarchisme (cloud)")
    _modifier(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)")
    envoyer(t / "cloud", t / "cloud.db", "cloud")
    with pytest.raises(ErreurSynchro, match="refusé"):
        envoyer(t / "pc", t / "pc.db", "pc")
    recuperer(t / "pc", t / "pc.db")
    assert envoyer(t / "pc", t / "pc.db", "pc, après récupération")  # envoie ce qui attendait
    recuperer(t / "cloud", t / "cloud.db")
    for base in ("pc.db", "cloud.db"):
        assert nom_de(t / base, "Anarchisme") == "Anarchisme (cloud)"
        assert nom_de(t / base, "Nestor Makhno") == "Nestor Makhno (pc)"


def test_meme_fiche_des_deux_cotes_signale_un_conflit_sans_rien_perdre(deux_postes):
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    _modifier(t / "cloud.db", "Anarchisme", "Anarchisme A")
    _modifier(t / "pc.db", "Anarchisme", "Anarchisme B")
    envoyer(t / "cloud", t / "cloud.db", "cloud")
    with pytest.raises(ErreurSynchro, match="refusé"):
        envoyer(t / "pc", t / "pc.db", "pc")
    with pytest.raises(ErreurSynchro, match="Conflit"):
        recuperer(t / "pc", t / "pc.db")
    assert nom_de(t / "pc.db", "Anarchisme") == "Anarchisme B"
