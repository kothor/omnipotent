"""Annuler un envoi (un lot déjà partagé) depuis le cloud, sans le PC ni ses copies de sauvegarde.

Avant : seul « git revert » le permettait ; il refusait tout dès qu'une fiche du lot avait été retouchée
depuis par un autre envoi, et il effaçait la trace du lot dans l'historique des fiches."""

import subprocess
from pathlib import Path

import pytest

from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from omnipotent.edition import Edition
from omnipotent.edition.changements import historique
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import envoyer, non_envoyes, recuperer

ICI = Path(__file__).parent


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def postes(tmp_path):
    """Le dépôt partagé, le PC (import initial) et un fil dans le cloud."""
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for poste in ("pc", "cloud"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste))
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")
    recuperer(tmp_path / "cloud", tmp_path / "cloud.db")
    return tmp_path


def _lot(t, message, faire, poste="cloud"):
    """Un lot fait et envoyé depuis un poste ; renvoie la version de l'envoi."""
    cx = ouvrir(t / f"{poste}.db")
    faire(Edition(cx, "Claude"))
    cx.close()
    assert envoyer(t / poste, t / f"{poste}.db", message, "Claude")
    return git("rev-parse", "HEAD", cwd=t / poste)


def _note(base, nom):
    cx = ouvrir(base)
    r = cx.execute("SELECT n.markdown FROM note n JOIN nom x ON x.objet_id = n.objet_id WHERE x.texte = ?",
                   (nom,)).fetchone()
    cx.close()
    return r[0] if r else ""


def _etat(base, nom):
    cx = ouvrir(base)
    r = cx.execute("SELECT o.etat_redaction, o.supprime_le FROM objet o JOIN nom x ON x.objet_id = o.id "
                   "WHERE x.texte = ?", (nom,)).fetchone()
    cx.close()
    return r


def _annuler(t, version, *options):
    return main(["--donnees", str(t / "cloud"), "--base", str(t / "cloud.db"), "--poste", "cloud",
                 "restaurer-copie", "--annuler-envoi", version, "--journal", "-", *options])


def test_un_lot_envoye_s_annule_et_l_annulation_se_partage(postes, capsys):
    t = postes
    v = _lot(t, "Lot raté", lambda e: (e.modifier("Talike Panipo", ajout_note="LOT RATÉ"),
                                       e.modifier("Redopulil", etat="à relire")))
    assert "LOT RATÉ" in _note(t / "cloud.db", "Talike Panipo")
    assert _annuler(t, v[:10]) == 0  # aperçu : rien n'est écrit
    assert "2 fiche(s) remise(s)" in capsys.readouterr().out
    assert "LOT RATÉ" in _note(t / "cloud.db", "Talike Panipo")
    assert _annuler(t, v[:10], "--appliquer") == 0
    assert "LOT RATÉ" not in _note(t / "cloud.db", "Talike Panipo")
    assert _etat(t / "cloud.db", "Redopulil")[0] != "à relire"
    assert git("status", "--porcelain", cwd=t / "cloud") == ""  # le dossier des données n'est pas touché
    assert non_envoyes(t / "cloud.db") == 2
    assert envoyer(t / "cloud", t / "cloud.db", "Annule le lot raté", "Claude")
    recuperer(t / "pc", t / "pc.db")  # le PC, à son retour, reçoit l'annulation
    assert "LOT RATÉ" not in _note(t / "pc.db", "Talike Panipo")
    assert _etat(t / "pc.db", "Redopulil")[0] != "à relire"


def test_l_historique_garde_le_lot_et_dit_qu_il_a_ete_annule(postes):
    t = postes
    v = _lot(t, "Lot raté", lambda e: e.modifier("Talike Panipo", ajout_note="LOT RATÉ"))
    assert _annuler(t, v, "--appliquer") == 0
    cx = ouvrir(t / "cloud.db")
    o = cx.execute("SELECT objet_id FROM nom WHERE texte='Talike Panipo'").fetchone()[0]
    lignes = [h["resume"] for h in historique(cx, o)]
    cx.close()
    assert lignes[0].startswith(f"annulation de l'envoi « Lot raté » ({v[:10]}) : note modifiée")
    assert lignes[1] == "note modifiée"  # la ligne du lot lui-même est gardée


def test_un_lot_plus_recent_sur_la_meme_fiche_ne_bloque_pas_tout(postes, capsys):
    t = postes
    v = _lot(t, "Lot raté", lambda e: (e.modifier("Talike Panipo", ajout_note="LOT RATÉ"),
                                       e.modifier("Redopulil", ajout_note="LOT RATÉ")))
    # un autre lot retouche ensuite une fiche du lot raté : une autre partie (l'état), et la même (la note)
    _lot(t, "Lot suivant", lambda e: (e.modifier("Talike Panipo", etat="à relire"),
                                      e.modifier("Redopulil", ajout_note="SUITE")))
    assert _annuler(t, v, "--appliquer") == 0
    sortie = capsys.readouterr().out
    assert "1 fiche(s) remise(s)" in sortie and "Sautés" in sortie and "Redopulil" in sortie
    # Talike : la note du lot raté est retirée, l'état du lot suivant est gardé
    assert "LOT RATÉ" not in _note(t / "cloud.db", "Talike Panipo")
    assert _etat(t / "cloud.db", "Talike Panipo")[0] == "à relire"
    # Redopulil : sa note a été rechangée depuis, la fiche est sautée (rien n'est écrasé)
    assert _note(t / "cloud.db", "Redopulil").endswith("LOT RATÉ\n\nSUITE")


def test_annuler_deux_fois_ne_fait_rien_de_plus(postes, capsys):
    t = postes
    v = _lot(t, "Lot raté", lambda e: e.modifier("Talike Panipo", ajout_note="LOT RATÉ"))
    assert _annuler(t, v, "--appliquer") == 0
    assert envoyer(t / "cloud", t / "cloud.db", "Annule le lot raté", "Claude")
    capsys.readouterr()
    assert _annuler(t, v, "--appliquer") == 0
    sortie = capsys.readouterr().out
    assert "0 fiche(s) remise(s)" in sortie and "1 déjà comme avant" in sortie and "Sautés" not in sortie


def test_une_fiche_creee_par_le_lot_va_a_la_corbeille(postes):
    t = postes
    v = _lot(t, "Lot raté", lambda e: e.creer("Personnage", "Personnage du lot raté"))
    assert _annuler(t, v, "--appliquer") == 0
    assert _etat(t / "cloud.db", "Personnage du lot raté")[1] is not None


def test_annulation_refusee_si_la_base_a_des_changements_pas_envoyes(postes):
    t = postes
    v = _lot(t, "Lot raté", lambda e: e.modifier("Talike Panipo", ajout_note="LOT RATÉ"))
    cx = ouvrir(t / "cloud.db")
    Edition(cx, "Claude").modifier("Redopulil", ajout_note="pas encore envoyé")
    cx.close()
    assert _annuler(t, v, "--appliquer") == 1
    assert "LOT RATÉ" in _note(t / "cloud.db", "Talike Panipo")


def test_envoi_inconnu(postes, capsys):
    assert _annuler(postes, "0123456789") == 1
    assert "introuvable" in capsys.readouterr().err


def test_fusion_element_par_element():
    from omnipotent.annulation import Conflit, fusionner_fiche
    avant = {"objet": {"id": "x", "etat_redaction": "validée"}, "nom": [{"texte": "A"}]}
    apres = {"objet": {"id": "x", "etat_redaction": "à relire"}, "nom": [{"texte": "A"}, {"texte": "B"}]}
    maintenant = {"objet": {"id": "x", "etat_redaction": "à relire"},
                  "nom": [{"texte": "A"}, {"texte": "B"}, {"texte": "C"}], "historique": [{"le": "1"}]}
    assert fusionner_fiche(avant, apres, maintenant) == {
        "objet": {"id": "x", "etat_redaction": "validée"}, "nom": [{"texte": "A"}, {"texte": "C"}],
        "historique": [{"le": "1"}]}
    with pytest.raises(Conflit):
        fusionner_fiche(avant, apres, {**maintenant, "objet": {"id": "x", "etat_redaction": "brouillon"}})
