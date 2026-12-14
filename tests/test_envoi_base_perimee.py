"""Plusieurs fils dans le cloud : une base périmée ne doit jamais écraser le travail des autres.

Incident du 14/12 : un fil dont l'envoi avait été refusé a mis le dossier des données sur la dernière version
(``git checkout -B main origin/main``) puis lancé ``recuperer`` : toutes les fiches ont été réécrites à partir
de sa base périmée, ce qui défaisait les changements envoyés entre-temps par d'autres fils."""

import subprocess
from pathlib import Path

import pytest

from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from omnipotent.edition import Edition
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import ErreurSynchro, envoyer, non_envoyes, recuperer

ICI = Path(__file__).parent


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def fils(tmp_path):
    """Trois clones du dépôt partagé : le PC (import initial), et deux fils dans le cloud, « a » et « b »."""
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for poste in ("pc", "a", "b", "temoin"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste))
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")
    for poste in ("a", "b"):
        recuperer(tmp_path / poste, tmp_path / f"{poste}.db")
    return tmp_path


def _editer(base, ancien, nouveau, auteur="Claude"):
    cx = ouvrir(base)
    Edition(cx, auteur).modifier(ancien, nom=nouveau)
    cx.close()


def _nom(base, debut):
    cx = ouvrir(base)
    r = cx.execute("SELECT texte FROM nom WHERE texte LIKE ?", (debut + "%",)).fetchone()
    cx.close()
    return r[0] if r else None


def _sur_la_derniere_version(dossier):
    """Ce qu'a fait le fil du 14/12 après le refus de son envoi (sans conversion des fins de ligne, comme
    omnipotent : sous Windows, git les convertirait par défaut et les fichiers paraîtraient modifiés)."""
    git("fetch", "-q", "origin", "main", cwd=dossier)
    git("-c", "core.autocrlf=false", "checkout", "-q", "-B", "main", "origin/main", cwd=dossier)


def _ce_que_voit_un_autre(t):
    recuperer(t / "temoin", t / "temoin.db")
    return _nom(t / "temoin.db", "Redopulil"), _nom(t / "temoin.db", "Talike Panipo")


def test_recuperer_apres_checkout_origin_ne_defait_pas_le_travail_des_autres(fils):
    t = fils
    _editer(t / "b.db", "Redopulil", "Redopulil (fil b)")
    assert envoyer(t / "b", t / "b.db", "fil b")
    _editer(t / "a.db", "Talike Panipo", "Talike Panipo (fil a)")
    with pytest.raises(ErreurSynchro, match="refusé"):
        envoyer(t / "a", t / "a.db", "fil a")
    _sur_la_derniere_version(t / "a")
    recuperer(t / "a", t / "a.db")
    assert envoyer(t / "a", t / "a.db", "fil a, après récupération")
    assert _ce_que_voit_un_autre(t) == ("Redopulil (fil b)", "Talike Panipo (fil a)")
    # le fil a a bien rattrapé le travail du fil b dans sa base
    assert _nom(t / "a.db", "Redopulil") == "Redopulil (fil b)"
    # et le dernier envoi ne touche que la fiche du fil a
    assert git("show", "--stat", "--format=", "HEAD", cwd=t / "a").count("objets/") == 1


def test_envoyer_depuis_une_base_perimee_n_envoie_que_ses_propres_fiches(fils):
    t = fils
    _editer(t / "b.db", "Redopulil", "Redopulil (fil b)")
    assert envoyer(t / "b", t / "b.db", "fil b")
    _editer(t / "a.db", "Talike Panipo", "Talike Panipo (fil a)")
    _sur_la_derniere_version(t / "a")
    bilan = {}
    assert envoyer(t / "a", t / "a.db", "fil a, sans récupérer", bilan=bilan)
    assert _ce_que_voit_un_autre(t) == ("Redopulil (fil b)", "Talike Panipo (fil a)")
    assert bilan["fiches"] == 1 and bilan["attendues"] == 1
    # la base du fil a n'est pas crue à jour : la récupération suivante rattrape le fil b
    recuperer(t / "a", t / "a.db")
    assert _nom(t / "a.db", "Redopulil") == "Redopulil (fil b)"
    assert _nom(t / "a.db", "Talike Panipo") == "Talike Panipo (fil a)"


def test_meme_fiche_changee_par_un_autre_conflit_sans_rien_ecraser(fils):
    t = fils
    _editer(t / "b.db", "Redopulil", "Redopulil (fil b)")
    assert envoyer(t / "b", t / "b.db", "fil b")
    _editer(t / "a.db", "Redopulil", "Redopulil (fil a)")
    _sur_la_derniere_version(t / "a")
    with pytest.raises(ErreurSynchro, match="Conflit"):
        envoyer(t / "a", t / "a.db", "fil a")
    with pytest.raises(ErreurSynchro, match="Conflit"):
        recuperer(t / "a", t / "a.db")
    assert _ce_que_voit_un_autre(t)[0] == "Redopulil (fil b)"  # rien d'écrasé
    assert _nom(t / "a.db", "Redopulil") == "Redopulil (fil a)"  # rien de perdu
    assert non_envoyes(t / "a.db") == 1
    assert git("status", "--porcelain", cwd=t / "a") == ""  # dossier remis propre
    assert git("symbolic-ref", "--short", "HEAD", cwd=t / "a").strip() == "main"


def test_base_d_origine_inconnue_refusee_si_elle_reecrit_d_autres_fiches(fils):
    """Si la version d'où vient la base est inconnue, tout est réécrit : le contrôle avant envoi refuse les
    fiches que la base n'a pas changées (sauf si c'est voulu : --remplacer-tout)."""
    t = fils
    _editer(t / "b.db", "Redopulil", "Redopulil (fil b)")
    assert envoyer(t / "b", t / "b.db", "fil b")
    _editer(t / "a.db", "Talike Panipo", "Talike Panipo (fil a)")
    repere = t / "a.db.version"
    repere.write_text("0" * 40 + "\n" + repere.read_text().split()[1] + "\n")
    _sur_la_derniere_version(t / "a")
    with pytest.raises(ErreurSynchro, match=r"Refusé : cet envoi réécrirait 1 fiche .*Redopulil"):
        envoyer(t / "a", t / "a.db", "fil a")
    assert git("status", "--porcelain", cwd=t / "a") == ""
    assert _ce_que_voit_un_autre(t)[0] == "Redopulil (fil b)"
    assert non_envoyes(t / "a.db") == 1  # rien de perdu
    assert envoyer(t / "a", t / "a.db", "fil a, voulu", tout_remplacer=True)
    assert _ce_que_voit_un_autre(t) == ("Redopulil", "Talike Panipo (fil a)")


def test_compte_rendu_apres_envoi_en_ligne_de_commande(fils, capsys):
    t = fils
    _editer(t / "a.db", "Talike Panipo", "Talike Panipo (fil a)")
    assert main(["--donnees", str(t / "a"), "--base", str(t / "a.db"), "envoyer", "fil a", "--auteur", "Claude"]) == 0
    sortie = capsys.readouterr().out
    assert "1 fiche envoyée (1 changée dans la base) : Talike Panipo (fil a)" in sortie
    assert "bien reçue par le dépôt partagé" in sortie
